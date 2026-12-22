"""Run selected axe-core WCAG rules against the real offline client.

Provide a trusted local copy of axe.min.js. No package is loaded by the page
itself. A clean run is only an automated check, not human accessibility testing.
"""

import argparse
import json
import tempfile
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SCAN = """async () => {
    const rules = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"]
    const info = await axe.run(document, {runOnly: rules})
    return {
      version: info.testEngine.version, passed_rules: info.passes.length,
      review: info.incomplete.map(v => ({rule: v.id, targets: v.nodes.map(n => n.target.join(" "))})),
      violations: info.violations.map(v => ({rule: v.id, impact: v.impact,
        nodes: v.nodes.map(n => [n.target.join(" "), n.failureSummary])}))
    }
}"""
STATES = [
    ("landing", []),
    ("loaded", ["#demo"]),
    ("selected-files", ["#shareMode", "#shareRows input:first-child >> nth=0"]),
    ("compact-preview", []),
    ("salvage", ['nav a[href="#rescue"]', "#salvageMode"]),
    ("incomplete", ["#rescueDemo"]),
    ("covered", ["#addExample"]),
    ("comparison", ['nav a[href="#compare"]']),
    ("guide", ["#openGuide"]),
]


def audit(browser, script):
    rows = []
    for width in (390, 1280):
        page = browser.new_page(viewport={"width": width, "height": 900}, offline=True)
        page.goto((ROOT / "index.html").as_uri())
        page.evaluate(script)
        for state, selectors in STATES:
            for selector in selectors:
                page.locator(selector).click()
            if state == "compact-preview":
                with tempfile.TemporaryDirectory() as work:
                    source = Path(work) / "project.lifeboat"
                    with page.expect_download() as download:
                        page.locator("#bundle").click()
                    download.value.save_as(source)
                    page.locator("#zip").set_input_files(source)
                    page.locator("#compactPanel summary").click()
                    page.locator("#compactMeasure").click()
                    expect(page.locator("#compactChoice")).to_be_visible()
                    page.locator("#compactPin").fill("f" * 64)
                    expect(page.locator("#compactFeedback")).to_contain_text("编号不符")
            if state == "incomplete":
                expect(page.locator("#addExample")).to_be_visible()
            if state == "covered":
                expect(page.locator("#reserveDownload")).to_be_enabled()
            if state == "guide":
                expect(page.locator("#closeGuide")).to_be_focused()
            assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
            rows.append({"width": width, "state": state, **page.evaluate(SCAN)})
        page.keyboard.press("Escape")
        expect(page.locator("#openGuide")).to_be_focused()
        page.close()
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--axe", required=True, type=Path)
    args = parser.parse_args()
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        checks = audit(chromium, args.axe.read_text(encoding="utf-8"))
        print(json.dumps({"chromium": chromium.version, "checks": checks}, indent=2))
        chromium.close()
    if any(row["violations"] for row in checks):
        raise SystemExit("Review the automated accessibility findings above.")
