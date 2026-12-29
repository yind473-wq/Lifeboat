"""Measure backgrounds underneath text that overlays SVG art or borders.

Offline test for the default theme. Capture a second render with text fill
hidden and sample each text rectangle without counting anti-aliased letters.
This complements axe. It doesn't simulate all font settings or vision needs.
"""

import base64
import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
LABELS = ".intro p, .intro h1, .intro .eyebrow, #openGuide, .private, .steps li b"
BOXES = r"""nodes=>nodes.flatMap(node=>{
  const boxes=[];
  for (const t of node.childNodes) {
    if (t.nodeType!==3 || !t.textContent.trim()) continue;
    const range=new Range();
    range.selectNodeContents(t);
    for(const r of range.getClientRects()){
        if(!r.width || !r.height) continue;
        boxes.push([Math.ceil(r.left),Math.ceil(r.top),Math.floor(r.width),Math.floor(r.height)]);
    }
  }
  return boxes.length ? [{name:node.id || node.className || node.innerText.slice(0,8),
    color:getComputedStyle(node).color.match(/\d+/g).map(Number),boxes}] : [];
})"""
SAMPLE = """async ({pixels,labels})=>{
  const data=Uint8Array.from(atob(pixels),c=>c.charCodeAt(0));
  const source=await createImageBitmap(new Blob([data],{type:"image/png"}));
  const ctx=new OffscreenCanvas(source.width,source.height).getContext("2d",{willReadFrequently:true});
  ctx.drawImage(source,0,0);
  function channel(v){
    v/=255;
    return v<=.04045?v/12.92:Math.pow((v+.055)/1.055,2.4)
  }
  const lum=(r,g,b)=>.2126*channel(r)+.7152*channel(g)+.0722*channel(b);
  return labels.map(label=>{
    let min=Infinity;
    const fg=lum(...label.color);
    for (const rect of label.boxes) {
      const buf=ctx.getImageData(...rect).data;
      for (let i=0;i<buf.length;i+=4) {
        const bg=lum(buf[i],buf[i+1],buf[i+2]);
        min=Math.min(min,(Math.max(fg,bg)+.05)/(Math.min(fg,bg)+.05))
      }
    }
    return {label:label.name, ratio:Math.floor(min*100)/100}
  });
}"""


def measure(browser):
    results = []
    reader = browser.new_page(offline=True)
    for width in (320, 360, 390, 430, 520, 521, 640, 720, 740, 741, 900, 1024, 1280, 1600):
        page = browser.new_page(viewport={"width": width, "height": 960}, offline=True)
        page.goto((ROOT / "index.html").as_uri())
        page.evaluate("document.fonts.ready")
        labels = page.locator(LABELS).evaluate_all(BOXES)
        assert len(labels) >= 7
        # The test style never ships with the app. Only text disappears.
        hidden = page.locator(LABELS).evaluate_all("""nodes=>{
          nodes.forEach(node=>node.style.webkitTextFillColor="transparent");
          return nodes.every(n=>getComputedStyle(n).webkitTextFillColor==="rgba(0, 0, 0, 0)");
        }""")
        assert hidden
        pixels = page.screenshot(full_page=True)
        readings = reader.evaluate(
            SAMPLE, {"labels": labels, "pixels": base64.b64encode(pixels).decode()}
        )
        results.append(
            {"width": width, "minimum": min(r["ratio"] for r in readings), "readings": readings}
        )
        page.close()
    reader.close()
    return results


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        results = measure(browser)
        print(
            json.dumps(
                {"chromium": browser.version, "measurements": results}, ensure_ascii=False, indent=2
            )
        )
        browser.close()
    if min(row["minimum"] for row in results) < 4.5:
        raise SystemExit("Review rendered text contrast")
