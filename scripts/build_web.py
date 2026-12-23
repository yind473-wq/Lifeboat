"""Assemble the one-file offline client. No npm, server or bundler required."""

import argparse
import base64
import hashlib
import json
import os
import stat
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
CORE = ("bundle", "analysis", "compare", "rescue", "reserve", "compact")
UI = ("project", "workspace", "sharing", "compact_controls")


def csp_hash(content):
    digest = hashlib.sha256(content.encode()).digest()
    return "sha256-" + base64.b64encode(digest).decode("ascii")


def javascript(modules):
    return "\n".join((WEB / (name + ".js")).read_text(encoding="utf-8") for name in modules)


def build():
    page = (WEB / "page.html").read_text(encoding="utf-8")
    style = "\n" + (WEB / "style.css").read_text(encoding="utf-8")
    rules = json.loads((ROOT / "tools" / "retention.json").read_bytes())
    script = (
        "\n"
        + javascript(("archive",))
        + "\nconst RETENTION = "
        + json.dumps(rules, ensure_ascii=True)
        + ";\n"
        + javascript(CORE)
        + "\n// Bind browser controls\n"
        + javascript(UI)
    )
    if "</script" in script.lower() or "</style" in style.lower():
        raise ValueError("unsafe closing tag in inline sources")
    values = {
        "STYLE_HASH": csp_hash(style),
        "SCRIPT_HASH": csp_hash(script),
        "ART": (WEB / "art.svg").read_text(encoding="utf-8"),
        "STYLE": style,
        "SCRIPT": script,
    }
    for name, content in values.items():
        token = "{{" + name + "}}"
        if page.count(token) != 1:
            raise ValueError(f"expected one {name} token")
        page = page.replace(token, content)
    return page.encode()


def publish_page(output: Path, data: bytes) -> None:
    """Keep the previous generated page intact if a rebuild is interrupted."""
    if output.is_symlink():
        raise ValueError("refusing to build into a symlink")
    mode = stat.S_IMODE(output.stat().st_mode) & 0o666 if output.exists() else 0o644
    with tempfile.TemporaryDirectory(prefix=".build-page-", dir=output.parent) as temp:
        staged = Path(temp) / "index.html"
        staged.write_bytes(data)
        staged.chmod(mode)
        if staged.read_bytes() != data:
            raise OSError("incomplete page write")
        os.replace(staged, output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="fail on stale index.html")
    args = parser.parse_args()
    output = ROOT / "index.html"
    data = build()
    if args.check:
        if not output.exists() or output.read_bytes() != data:
            raise SystemExit("index.html is stale. Run python scripts/build_web.py")
    else:
        publish_page(output, data)
    print(f"Verified offline client ({len(data):,} bytes)")


if __name__ == "__main__":
    main()
