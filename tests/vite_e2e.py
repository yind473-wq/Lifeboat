"""Build and run only the repository's own reading-list fixture in a temporary tree."""

import argparse
import json
import mimetypes
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def cli(*args, success=True):
    run = subprocess.run(
        [sys.executable, "-m", "tools", *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    report = json.loads(run.stdout)
    assert run.returncode == (0 if success else 1), report
    return report


def exercise_browser(project, chunk):
    # Serve the restored bytes, never the working directory or a user archive.
    with zipfile.ZipFile(project) as z:
        assets = {"/" + n[5:]: z.read(n) for n in z.namelist() if n.startswith("dist/")}
    attempted = threading.Event()
    missing = threading.Event()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            key = "/index.html" if self.path == "/" else self.path
            if key == chunk:
                attempted.set()
            if key not in assets:
                self.send_error(404)
                if key == chunk:
                    missing.set()
                return
            self.send_response(200)
            self.send_header(
                "Content-Type", mimetypes.guess_type(key)[0] or "application/octet-stream"
            )
            self.send_header("Content-Length", str(len(assets[key])))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(assets[key])

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as http, sync_playwright() as pw:
        worker = threading.Thread(target=http.serve_forever, daemon=True)
        worker.start()
        origin = f"http://127.0.0.1:{http.server_port}/"
        try:
            browser = pw.chromium.launch()
            for broken in (False, True):
                if broken:
                    del assets[chunk]
                page = browser.new_page(service_workers="block")
                page.route(
                    "**/*",
                    lambda route: (
                        route.continue_() if route.request.url.startswith(origin) else route.abort()
                    ),
                )
                page.goto(origin)
                expect(page.locator("h1")).to_have_text("Reading list")
                assert not attempted.is_set(), "should be a lazy dependency"
                page.locator("button").click()
                assert attempted.wait(5)
                if broken:
                    assert missing.wait(5)
                    expect(page.locator("li")).to_have_count(0)
                else:
                    expect(page.locator("li")).to_have_count(3)
                page.close()
                attempted.clear()
            browser.close()
        finally:
            http.shutdown()
            worker.join()


def exercise(directory, vite):
    site = directory / "site"
    shutil.copytree(ROOT / "examples" / "vite-site", site)

    def run(*args):
        return subprocess.run(
            args, cwd=site, capture_output=True, text=True, timeout=45, check=True
        ).stdout

    def git(*args):
        return run("git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid", *args)

    run(vite, "build", "--manifest")
    git("init", "-q")
    git("add", "-f", ".")
    git("commit", "-qm", "complete site")
    manifest = site / "dist/.vite/manifest.json"
    chunk = json.loads(manifest.read_bytes())["catalog.js"]["file"]
    contract = directory / "site.contract.json"
    exported = cli("contract", "--vite", manifest, "--prefix", "dist", "--output", contract)
    drill = cli("drill", "--repo", site, "--contract", contract, "--fail-on-omissions")
    project, snapshot = directory / "project.zip", directory / "project.lifeboat"
    cli("snapshot", "--repo", site, "--output", snapshot, "--expect", drill["inventory_id"])
    cli("restore", snapshot, "--expect", drill["inventory_id"], "--output", project)
    # Drop only a compiled, on-demand dependency in the disposable Git fixture.
    git("rm", "--", "dist/" + chunk)
    git("commit", "-qm", "missing catalog")
    unguarded = cli("drill", "--repo", site)
    guarded = cli("drill", "--repo", site, "--contract", contract, "--details", success=False)
    witness = guarded["contract"]["witnesses"][0]["chain"]
    assert guarded["status"] == "incomplete" and witness[-1] == "dist/" + chunk
    assert witness[0] == "dist/index.html"
    exercise_browser(project, "/" + chunk)
    return {
        "vite": run(vite, "--version").strip(),
        "contract": exported["contract_id"],
        "required": drill["contract"]["required_files"],
        "roundtrip": drill["status"],
        "without_lazy_chunk": {
            "ordinary_roundtrip": unguarded["status"],
            "contract": guarded["status"],
            "chain": witness,
        },
        "chromium": {
            "complete": {"heading": True, "items_after_click": 3},
            "missing": {"heading": True, "items_after_click": 0, "chunk_http_status": 404},
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vite", type=Path, required=True, help="trusted Vite executable")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="lifeboat-vite-") as folder:
        print(
            json.dumps(exercise(Path(folder), os.fspath(args.vite.resolve(strict=True))), indent=2)
        )
