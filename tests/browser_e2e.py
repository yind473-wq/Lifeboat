"""Exercise the real web UI, downloads and local-only processing in Playwright."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from zip_fixtures import extra_decoded_bytes

ROOT = Path(__file__).resolve().parents[1]


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path not in ("/", "/index.html"):
            self.send_error(404)
            return
        data = (ROOT / "index.html").read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *_):
        pass


def fixture(path, changed=False):
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr(
            "index.html",
            '<img src="assets/icon.png"><img src="https://example.invalid/remote.png">',
        )
        z.writestr("README.md", "# Updated" if changed else "# Original")
        z.writestr("中文/说明.txt", "测试")
        z.writestr(".env", "API_KEY=" + "synthetic-fixture-only")
        if not changed:
            z.writestr("assets/icon.png", bytes([0, 255, 127, 3]))


def download(page, selector, path, expected):
    with page.expect_download(timeout=30000) as info:
        page.locator(selector).click()
    result = info.value
    assert result.suggested_filename == expected, result.suggested_filename
    result.save_as(path)


def verify(path):
    p = subprocess.run(
        [sys.executable, str(ROOT / "tools/verify.py"), str(path)],
        check=True,
        capture_output=True,
        text=True,
    )
    r = json.loads(p.stdout)
    assert r["integrity"]["status"] == "passed"
    assert r["execution"]["status"] == "not-run"


def expect_counts(preview, kept, omitted):
    expect(preview).to_contain_text(f"保留 {kept} 个文件")
    expect(preview).to_contain_text(f"排除 {omitted} 个文件")


def check_minimal_zip(page, work):
    """A private backup option and previous notes must not enter the allowlist export."""
    files = {f"docs/{i:02}.txt": f"public {i}".encode() for i in range(24)}
    files["中文/说明.md"] = "中文笔记".encode()
    files["<b>plain.txt"] = b"shows as text"
    files["marker\u202etrue.txt"] = b"requires visible controls"
    files[".env"] = b"private environment"
    files["records/payroll.txt"] = b"unselected personal records"
    files["other.zip"] = b"private archive"
    source = work / "private-company-name.zip"
    with zipfile.ZipFile(source, "x") as z:
        for name, body in files.items():
            z.writestr(name, body)
    page.locator("#zip").set_input_files(str(source))
    expect(page.locator("#status")).to_contain_text("静态检查完成")
    page.locator("#ctx-goal").fill("private task name")
    page.locator("#includeSecrets").check()
    page.locator("#shareMode").check()
    expect(page.locator("#fullTransfer")).to_be_hidden()
    expect(page.locator("#shareZip")).to_be_disabled()
    expect(page.locator("#selectedCount")).to_contain_text("已选 0 个文件，可选 28 个")
    expect(page.locator("#shareRows label")).to_have_count(20)
    expect(page.locator("#shareRows")).to_contain_text("<b>plain.txt")
    expect(page.locator("#shareRows b")).to_have_count(0)
    page.locator("#shareRows label").filter(has_text="docs/01.txt").click()
    page.locator("#shareNext").click()
    expect(page.locator("#sharePage")).to_contain_text("2 / 2")
    expect(page.locator("#shareRows")).to_contain_text("[U+202E]")
    page.locator("#shareRows label").filter(has_text="中文").click()
    page.locator("#sharePrev").click()
    expect(page.locator("#shareRows input:checked")).to_have_count(1)
    for text in (".env", "other.zip", "absent"):
        page.locator("#shareQuery").fill(text)
        expect(page.locator("#shareRows input")).to_have_count(0)
    expect(page.locator("#selectedCount")).to_contain_text("2 个已选文件在本页以外")
    page.locator("#selectedOnly").check()
    expect(page.locator("#shareRows input")).to_have_count(2)
    expect(page.locator("#shareRows")).not_to_contain_text("payroll")
    selected = work / "only-two.zip"
    download(page, "#shareZip", selected, "shared-files.zip")
    expect(page.locator("#shareStatus")).to_contain_text("已复核 2 个文件")
    names = ["docs/01.txt", "中文/说明.md"]
    with zipfile.ZipFile(selected) as z:
        assert z.namelist() == names
        assert z.comment == b""
        for name in names:
            assert z.read(name) == files[name]
    for item in (b".env", b"other.zip", b"private", b"payroll", b"records", b"docs/02.txt"):
        assert item not in selected.read_bytes()
    page.locator("#shareRows input").first.focus()
    page.keyboard.press("Space")
    expect(page.locator("#shareRows input")).to_have_count(1)
    page.locator("#shareClear").click()
    expect(page.locator("#shareZip")).to_be_disabled()
    page.locator("#shareRows input").first.check()
    page.locator("#shareMode").uncheck()
    expect(page.locator("#ctx-goal")).to_have_value("private task name")
    page.locator("#shareMode").check()
    expect(page.locator("#shareZip")).to_be_disabled()
    page.locator("#shareRows input").first.check()
    page.locator("#demo").click()
    expect(page.locator("#shareMode")).not_to_be_checked()
    expect(page.locator("#sharePanel")).to_be_hidden()
    expect(page.locator("#shareRows input")).to_have_count(0)
    expect(page.locator("#shareZip")).to_be_disabled()
    expect(page.locator("#ctx-goal")).to_have_value("")


def check_empty_backup(page, work):
    source = work / "excluded.zip"
    generated = "node_modules/<b>skip.js"  # Render markup-like names as text.
    with zipfile.ZipFile(source, "w") as z:
        z.writestr(".env", "TOKEN=synthetic-private-value")
        z.writestr(generated, "ignored")
    page.locator("#zip").set_input_files(str(source))
    expect(page.locator("#project")).to_contain_text(source.name)
    preview = page.locator("#packPreview")
    details = page.locator("#packOmissions")
    include = page.locator("#includeSecrets")
    expect(details).to_be_visible()
    details.locator("summary").click()
    expect(details.locator("pre")).to_be_visible()
    expect(details.locator("pre")).to_contain_text("疑似敏感文件")
    expect(details.locator("pre")).to_contain_text("生成目录")
    expect(details.locator("b")).to_have_count(0)
    expect(details).not_to_contain_text("synthetic-private-value")
    for private in (False, True, False):
        include.set_checked(private)
        expect_counts(preview, 1 if private else 0, 1 if private else 2)
        expect_counts(page.locator("#transferPreview"), 0, 2)
        expect(page.locator("#transfer")).to_be_disabled()
        expect(details).to_contain_text(generated)
        if private:
            expect(details).not_to_contain_text(".env")
            expect(page.locator("#bundle")).to_be_enabled()
            expect(page.locator("#restore")).to_be_enabled()
            page.once("dialog", lambda dialog: dialog.accept())
            restored = work / "private.zip"
            download(page, "#restore", restored, "restored-project.zip")
            with zipfile.ZipFile(restored) as z:
                assert z.namelist() == [".env"]
                assert z.read(".env") == b"TOKEN=synthetic-private-value"
        else:
            expect(details).to_contain_text(".env")
            expect(page.locator("#bundle")).to_be_disabled()
            expect(page.locator("#restore")).to_be_disabled()


def cli(*args):
    run = subprocess.run(
        [sys.executable, "-m", "tools", *map(str, args)],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return json.loads(run.stdout)


def make_bundle(path, content, private=False, *, omitted=()):
    rows = [
        {"path": name, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        for name, raw in content.items()
    ]
    meta = {
        "schema": "lifeboat.bundle.v1",
        "sensitiveFilesIncluded": private,
        "files": rows,
        "omitted": omitted,
    }
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("lifeboat.json", json.dumps(meta))
        for name, raw in content.items():
            archive.writestr("project/" + name, raw)


def check_recovery(page, work):
    page.locator('nav a[href="#rescue"]').click()
    for name in ("#reference", "#donors"):
        assert not page.locator(name).get_attribute("accept")
    page.locator("#rescueDemo").click()
    expect(page.locator("#coverageTitle")).to_contain_text("2 / 4")
    expect(page.locator("#rescueDownload")).to_be_hidden()
    page.locator("#addExample").click()
    expect(page.locator("#coverageTitle")).to_contain_text("4 / 4")
    expect(page.locator("#mapping")).to_contain_text("legacy.css")
    example = work / "example.lifeboat"
    download(page, "#rescueDownload", example, "recovered.lifeboat")
    assert cli("inventory", example)["inventory_id"] == page.locator("#expected").input_value()
    page.locator("#resetRescue").click()
    expect(page.locator("#coverage")).to_be_hidden()
    files = {"dist/app.js": b"unchanged", "图/<b>name.md": b"notes", "data.dat": b"\0\xff"}
    known = work / "known.lifeboat"
    a, b = work / "one.lifeboat", work / "two.lifeboat"
    make_bundle(known, files)
    make_bundle(a, {"dist/app.js": b"unchanged", "data.dat": b"wrong"})
    make_bundle(b, {"图/<b>name.md": b"notes", "other": b"\0\xff"})
    inventory = work / "expected.json"
    pin = cli("inventory", known, "--output", inventory)["inventory_id"]
    page.locator("#reference").set_input_files(inventory)
    page.locator("#donors").set_input_files(a)
    page.locator("#rescueRun").click()
    expect(page.locator("#coverageTitle")).to_contain_text("1 / 3")
    page.locator("#donors").set_input_files(b)
    expect(page.locator("#coverage")).to_be_hidden()
    expect(page.locator("#rescueExport")).to_be_disabled()
    page.locator("#rescueRun").click()
    expect(page.locator("#coverageTitle")).to_contain_text("3 / 3")
    expect(page.locator("#mapping b")).to_have_count(0)
    expect(page.locator("#mapping")).to_contain_text("<b>name.md")
    expect(page.locator("#rescueDownload")).to_be_disabled()
    expect(page.locator("#reserveCard")).to_be_visible()
    page.locator("#expected").fill("f" * 64)
    expect(page.locator("#reserveDownload")).to_be_disabled()
    expect(page.locator("#rescueDownload")).to_be_disabled()
    expect(page.locator("#recoveryAction")).to_contain_text("不匹配")
    page.locator("#expected").fill(pin)
    for i in range(2):
        out = work / f"rescue-{i}.lifeboat"
        download(page, "#rescueDownload", out, "recovered.lifeboat")
        assert cli("inventory", out)["inventory_id"] == pin
    evidence = work / "evidence.json"
    download(page, "#rescueExport", evidence, "lifeboat-rescue.json")
    summary = cli("rescue", inventory, b, a, "--expect", pin, "--output", work / "cli.lifeboat")
    assert json.loads(evidence.read_bytes()) == summary
    replay = cli("replay", inventory, a, b, "--expect", pin, "--receipt", evidence, "--result", out)
    assert replay["plan"] == replay["result"] == "matched"
    assert b"name.md" not in evidence.read_bytes()
    page.once("dialog", lambda dialog: dialog.accept())
    extra = work / "reserve.lifeboat"
    download(page, "#reserveDownload", extra, extra.name)
    expect(page.locator("#reserveStatus")).to_contain_text("3 种情况下")
    spec = cli("reserve", inventory, a, b, "--expect", pin)
    assert cli("inventory", extra)["inventory_id"] == spec["reserve_inventory_id"]
    expect(page.locator("#reserveId")).to_have_text(spec["reserve_inventory_id"])
    expect(page.locator("#reserveInfo")).to_contain_text(f"{out.stat().st_size:,} 字节")
    expect(page.locator("#reserveInfo")).to_contain_text(f"{extra.stat().st_size:,} 字节")
    repaired = cli(
        "rescue", inventory, extra, b, "--expect", pin, "--output", work / "repeated.lifeboat"
    )
    assert repaired["readback"] == "passed"
    page.locator("#donors").set_input_files(extra)
    expect(page.locator("#reserveId")).to_have_text("")
    page.locator("#rescueRun").click()
    expect(page.locator("#lossSummary")).to_contain_text("仍能恢复全部文件")
    expect(page.locator("#reserveCard")).to_be_hidden()
    page.locator("#donorList button").first.click()
    expect(page.locator("#coverage")).to_be_hidden()
    page.locator("#donors").set_input_files(inventory)
    page.locator("#rescueRun").click()
    expect(page.locator("#rescueStatus")).to_contain_text("检查未通过")
    expect(page.locator("#rescueExport")).to_be_disabled()
    page.locator('nav a[href="#backup"]').click()
    page.locator("#zip").set_input_files(out)
    expect(page.locator("#status")).to_contain_text("救生包验证与静态检查完成")
    expect(page.locator("#inventoryId")).to_have_text(pin)
    saved = work / "back.json"
    download(page, "#inventory", saved, "inventory.json")
    assert json.loads(saved.read_bytes()) == json.loads(inventory.read_bytes())
    project = work / "restored-exact.zip"
    download(page, "#restore", project, "restored-project.zip")
    with zipfile.ZipFile(project) as archive:
        assert {p: archive.read(p) for p in archive.namelist()} == files
    assert page.evaluate("document.documentElement.scrollWidth<=window.innerWidth")
    page.locator("#openGuide").click()
    expect(page.locator("#guide")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.locator("#guide")).to_be_hidden()

    check_salvage(page, work, inventory, pin, known, project)


def check_salvage(page, work, inventory, pin, known, project):
    """Ordinary ZIPs and individual CRC failures require an explicit trust boundary."""
    page.locator('nav a[href="#rescue"]').click()
    page.locator("#resetRescue").click()
    page.locator("#reference").set_input_files(inventory)
    page.locator("#donors").set_input_files(project)
    run = page.locator("#rescueRun")
    status = page.locator("#rescueStatus")
    run.click()
    expect(status).to_contain_text("抢救模式")
    page.locator("#salvageMode").check()
    run.click()
    expect(status).to_contain_text("必须先输入")
    page.locator("#expected").fill(pin)
    run.click()
    expect(page.locator("#coverageTitle")).to_contain_text("3 / 3")
    expect(page.locator("#salvageSummary")).to_contain_text("完整性未经确认")
    expect(page.locator("#reserveCard")).to_be_hidden()
    page.locator("#expected").fill("b" * 64)
    expect(page.locator("#coverage")).to_be_hidden()
    expect(page.locator("#rescueExport")).to_be_disabled()
    run.click()
    expect(status).to_contain_text("不一致")
    page.locator("#donorList button").first.click()
    broken = work / "corrupt.lifeboat"
    with zipfile.ZipFile(known) as source, zipfile.ZipFile(broken, "w") as archive:
        for path in source.namelist():
            archive.writestr(path, source.read(path))
    data = bytearray(broken.read_bytes())
    data[data.index(b"unchanged")] ^= 1
    broken.write_bytes(data)
    page.locator("#donors").set_input_files(broken)
    page.locator("#expected").fill(pin)
    page.locator("#salvageMode").uncheck()
    run.click()
    expect(status).to_contain_text("CRC")
    page.locator("#salvageMode").check()
    run.click()
    expect(page.locator("#coverageTitle")).to_contain_text("2 / 3")
    expect(page.locator("#salvageSummary")).to_contain_text("无法读取 1 项")
    expect(page.locator("#rescueDownload")).to_be_hidden()
    extra = work / "other.zip"
    with zipfile.ZipFile(extra, "w", zipfile.ZIP_DEFLATED) as source:
        source.writestr("older/", b"")
        source.writestr("older/moved.js", b"unchanged")
        source.writestr("wrong", b"01")
        source.writestr("junk", b"extra-data")
    page.locator("#donors").set_input_files(extra)
    run.click()
    expect(page.locator("#coverageTitle")).to_contain_text("3 / 3")
    out = work / "fixed.lifeboat"
    receipt = work / "salvage.json"
    download(page, "#rescueDownload", out, "recovered.lifeboat")
    download(page, "#rescueExport", receipt, "lifeboat-rescue.json")
    summary = cli(
        "salvage",
        inventory,
        extra,
        broken,
        "--expect",
        pin,
        "--output",
        work / "fixed-cli.lifeboat",
    )
    assert summary["entries"] == {
        "matched": 3,
        "skipped_length": 1,
        "unreadable": 1,
        "wrong_content": 1,
    }
    assert summary == json.loads(receipt.read_bytes())
    replay = cli(
        "replay", inventory, broken, extra, "--expect", pin, "--receipt", receipt, "--result", out
    )
    assert replay["plan"] == replay["result"] == "matched"
    unsafe = work / "unsafe.zip"
    with zipfile.ZipFile(unsafe, "w") as archive:
        archive.writestr("../bad", b"unchanged")
    page.locator("#donors").set_input_files(unsafe)
    run.click()
    expect(status).to_contain_text("检查未通过")
    expect(page.locator("#rescueExport")).to_be_disabled()
    page.locator("#resetRescue").click()
    expect(page.locator("#salvageMode")).not_to_be_checked()


def check_compact(page, work, source):
    """Share no mutable state between the last verified project and the new copy."""
    pin = cli("inventory", source)["inventory_id"]
    page.locator("#compactPanel summary").click()
    page.locator("#compactMeasure").click()
    expect(page.locator("#compactStatus")).to_contain_text("逐项复核通过")
    field = page.locator("#compactPin")
    submit = page.locator("#compactDownload")
    expect(submit).to_be_disabled()
    field.fill("f" * 64)
    expect(submit).to_be_disabled()
    expect(page.locator("#compactFeedback")).to_contain_text("编号不符")
    field.fill(pin)
    expect(submit).to_be_enabled()
    page.locator("#compactClear").click()
    expect(field).to_have_value("")
    expect(submit).to_be_hidden()
    page.locator("#compactMeasure").click()
    expect(page.locator("#compactChoice")).to_be_visible()
    field.fill(pin)
    page.once("dialog", lambda dialog: dialog.dismiss())
    submit.click()
    expect(submit).to_be_enabled()
    copy = work / "compact.lifeboat"
    page.once("dialog", lambda dialog: dialog.accept())
    download(page, "#compactDownload", copy, copy.name)
    expect(submit).to_be_hidden()
    assert copy.stat().st_size < source.stat().st_size
    assert cli("inventory", copy)["inventory_id"] == pin
    python_copy = work / "python.lifeboat"
    result = cli("compact", source, "--expect", pin, "--output", python_copy)
    assert result["status"] == "saved"
    with zipfile.ZipFile(source) as original:
        for file in (copy, python_copy):
            with zipfile.ZipFile(file) as reduced:
                assert set(reduced.namelist()) == set(original.namelist())
                for name in original.namelist():
                    assert reduced.read(name) == original.read(name)
    page.locator("#zip").set_input_files(copy)
    expect(page.locator("#inventoryId")).to_have_text(pin)
    page.locator("#compactPanel summary").click()
    page.locator("#compactMeasure").click()
    expect(page.locator("#compactStatus")).to_contain_text("没有变小")
    expect(submit).to_be_hidden()
    page.locator("#zip").set_input_files(python_copy)
    expect(page.locator("#inventoryId")).to_have_text(pin)
    expect(page.locator("#compactChoice")).to_be_hidden()
    expect(page.locator("#compactStatus")).to_have_text("")


def check_demo(page, work):
    expect(page.locator("#status")).to_contain_text("等待导入")
    page.locator("#demo").click()
    expect(page.locator("#status")).to_contain_text("示例项目检查完成")
    expect(page.locator("#issues")).to_contain_text("assets/missing.png")
    expect(page.locator("#issues")).to_contain_text("demo.preview.chatgpt.site")
    demo = work / "project.lifeboat"
    download(page, "#bundle", demo, demo.name)
    verify(demo)
    expect(page.locator("#inventoryId")).to_have_text(cli("inventory", demo)["inventory_id"])
    page.locator("#zip").set_input_files(str(demo))
    expect(page.locator("#verifyResult")).to_contain_text("4 个归档文件 SHA-256 一致")
    # An intact archive cannot supply assets missing from the original.
    expect(page.locator("#issues")).to_contain_text("assets/missing.png")
    check_compact(page, work, demo)
    restored_demo = work / "restored-project.zip"
    download(page, "#restore", restored_demo, restored_demo.name)
    with zipfile.ZipFile(restored_demo) as z:
        assert sorted(z.namelist()) == ["README.md", "index.html", "package.json", "src/main.ts"]
        assert b"assets/missing.png" in z.read("index.html")
    return restored_demo


def check_transfer_import(page, transfer, original):
    # Check the actual download before restoring a copy with the suggested extension.
    result = subprocess.run(
        [sys.executable, "-I", str(ROOT / "scripts/check_transfer.py"), str(transfer)],
        check=True,
        capture_output=True,
        text=True,
        timeout=30,
    )
    report = json.loads(result.stdout)
    assert all(report[key] == "passed" for key in ("archive", "binding", "integrity"))
    assert (report["files"], report["omitted"]) == (4, 1)
    assert "Add .zip" in report["next_step"]
    copy = transfer.with_name(transfer.name + ".zip")
    copy.write_bytes(transfer.read_bytes())
    page.locator("#zip").set_input_files(str(copy))
    expect(page.locator("#status")).to_contain_text("迁移包校验完成")
    expect(page.locator("#compactPanel")).to_be_hidden()
    expect(page.locator("#verifyResult")).to_contain_text("4 个归档文件 SHA-256 一致")
    expect(page.locator("#ctx-goal")).to_have_value("")
    restored = transfer.with_name("restored-transfer.zip")
    download(page, "#restore", restored, "restored-project.zip")
    with zipfile.ZipFile(original) as source, zipfile.ZipFile(restored) as result:
        retained = [name for name in source.namelist() if name != ".env"]
        assert sorted(result.namelist()) == sorted(retained)
        for name in retained:
            assert result.read(name) == source.read(name)

    # Keep the inner bundle and ZIP checksums valid, but break the sidecar binding.
    bad = transfer.with_name("mismatched-transfer.zip")
    with zipfile.ZipFile(transfer) as source, zipfile.ZipFile(bad, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == "handoff.json":
                record = json.loads(data)
                assert record["context"]["goal"] == "Continue the synthetic fixture"
                record["bundle"]["sha256"] = "0" * 64
                data = json.dumps(record).encode("utf-8")
            target.writestr(name, data)
    page.locator("#zip").set_input_files(str(bad))
    expect(page.locator("#status")).to_contain_text("导入失败")
    expect(page.locator("#result")).to_be_hidden()


def check_renamed_bundle(page, work, bundle):
    # A browser may append .zip to the downloaded bundle. The original
    # inventory and exact paths must survive, including binary and UTF-8 files.
    renamed = work / "download.lifeboat.zip"
    renamed.write_bytes(bundle.read_bytes())
    page.locator("#zip").set_input_files(str(renamed))
    expect(page.locator("#status")).to_contain_text("救生包验证与静态检查完成")
    expect(page.locator("#verifyResult")).to_contain_text("原清单记录 1 个排除项")
    expect(page.locator("#inventoryId")).to_have_text(cli("inventory", bundle)["inventory_id"])
    expect(page.locator("#compactPanel")).to_be_visible()
    restored = work / "restored-renamed.zip"
    download(page, "#restore", restored, "restored-project.zip")
    with zipfile.ZipFile(bundle) as source, zipfile.ZipFile(restored) as result:
        paths = [row["path"] for row in json.loads(source.read("lifeboat.json"))["files"]]
        assert sorted(result.namelist()) == sorted(paths)
        for path in paths:
            assert result.read(path) == source.read("project/" + path)

    # A valid ZIP CRC cannot replace verification against the original manifest.
    damaged = work / "damaged.zip"
    with (
        zipfile.ZipFile(bundle) as source,
        zipfile.ZipFile(damaged, "w", zipfile.ZIP_DEFLATED) as z,
    ):
        for name in source.namelist():
            data = source.read(name)
            if name == "project/assets/icon.png":
                data = bytes([1]) + data[1:]
            z.writestr(name, data)
    page.locator("#zip").set_input_files(str(damaged))
    expect(page.locator("#status")).to_contain_text("SHA-256 或长度校验失败")
    expect(page.locator("#result")).to_be_hidden()


def check_manifest_only(page, work, transfer):
    bundle = work / "manifest-only.lifeboat"
    omitted = [{"path": "private-omission.txt", "bytes": 5, "reason": "excluded"}]
    make_bundle(bundle, {}, omitted=omitted)
    data = bundle.read_bytes()
    wrapped = work / "manifest-only.zip"
    with zipfile.ZipFile(transfer) as source, zipfile.ZipFile(wrapped, "w") as archive:
        record = json.loads(source.read("handoff.json"))
        record["bundle"].update(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())
        archive.writestr("project.lifeboat", data)
        archive.writestr("handoff.json", json.dumps(record))
        archive.writestr("HANDOFF.md", "Empty backup")

    renamed = work / "no-files.zip"
    renamed.write_bytes(data)
    for source, kind in ((bundle, "救生包"), (wrapped, "迁移包"), (renamed, "救生包")):
        page.locator("#zip").set_input_files(str(source))
        expect(page.locator("#status")).to_contain_text(kind + "校验完成，但没有可恢复的项目文件")
        expect(page.locator("#verifyResult")).to_have_class("warn")
        expect(page.locator("#verifyResult")).to_contain_text("1 个排除项")
        expect(page.locator("#exactInfo")).to_contain_text("其他备份")
        expect(page.locator("#record")).to_be_hidden()
        expect(page.locator("#restore")).to_be_disabled()
        expect(page.locator("#bundle")).to_be_disabled()
        expect(page.locator("#transfer")).to_be_disabled()

    one = work / "one-file.lifeboat"
    make_bundle(one, {"empty.txt": b""})
    page.locator("#zip").set_input_files(str(one))
    expect(page.locator("#status")).to_contain_text("救生包验证与静态检查完成")
    expect(page.locator("#verifyResult")).to_have_class("positive")
    expect(page.locator("#restore")).to_be_enabled()
    restored = work / "restored-one-file.zip"
    download(page, "#restore", restored, "restored-project.zip")
    with zipfile.ZipFile(restored) as archive:
        assert archive.namelist() == ["empty.txt"]
        assert archive.read("empty.txt") == b""


def check_offline_download(browser, html, work, settings):
    # Keep the standalone HTML separate from the source checkout and fixtures.
    work.mkdir()
    app = work / "index.html"
    app.write_bytes(html.read_bytes())
    # WebKit's offline emulation also blocks local file reads. Reject and
    # record HTTP(S) requests on both engines, plus emulate offline in Chromium.
    offline = browser.browser_type.name == "chromium"
    context = browser.new_context(offline=offline, service_workers="block", **settings)
    network, errors = [], []

    def block_request(route):
        network.append(route.request.url)
        route.abort()

    context.route("http://**/*", block_request)
    context.route("https://**/*", block_request)
    page = context.new_page()
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    try:
        page.goto(app.as_uri())
        check_demo(page, work)
        check_recovery(page, work)
        assert not network, network
        assert not errors, errors
    finally:
        context.close()


def test(browser_type, origin, work, mobile):
    browser = browser_type.launch()
    settings = {"accept_downloads": True}
    if mobile:
        settings.update(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    check_offline_download(browser, ROOT / "index.html", work / "离线 demo", settings)
    context = browser.new_context(**settings)
    external, errors = [], []

    def route(r):
        if r.request.url.startswith(origin + "/"):
            r.continue_()
        else:
            external.append(r.request.url)
            r.abort()

    context.route("**/*", route)
    page = context.new_page()
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(origin + "/")
    restored_demo = check_demo(page, work)

    # Folder selection must keep the archive itself, even with no sibling files.
    folder = work / "backups"
    folder.mkdir()
    (folder / "demo.zip").write_bytes(restored_demo.read_bytes())
    page.locator("#folder").set_input_files(str(folder))
    expect(page.locator("#project")).to_contain_text("backups ·")
    expect(page.locator("#issues")).to_contain_text("未检查嵌套归档")
    expect(page.locator("#transfer")).to_be_disabled()
    expect(page.locator("#transferOmissions")).to_contain_text("嵌套归档")
    backup = work / "folder.lifeboat"
    download(page, "#bundle", backup, "project.lifeboat")
    verify(backup)
    with zipfile.ZipFile(backup) as z:
        assert z.read("project/backups/demo.zip") == restored_demo.read_bytes()

    check_empty_backup(page, work)
    check_minimal_zip(page, work)

    old_zip, new_zip = work / "old.zip", work / "new.zip"
    old, new = work / "old.lifeboat", work / "new.lifeboat"
    fixture(old_zip)
    fixture(new_zip, True)

    page.locator("#zip").set_input_files(str(old_zip))
    expect(page.locator("#status")).to_contain_text("静态检查完成", timeout=30000)
    download(page, "#bundle", old, "project.lifeboat")
    verify(old)
    with zipfile.ZipFile(old) as z:
        assert "project/.env" not in z.namelist()
        assert "project/中文/说明.txt" in z.namelist()
        assert z.read("project/assets/icon.png") == bytes([0, 255, 127, 3])
    # A private backup opt-in must never change the shared handoff archive.
    page.locator("#includeSecrets").check()
    expect_counts(page.locator("#packPreview"), 5, 0)
    expect(page.locator("#packOmissions")).to_be_hidden()
    expect_counts(page.locator("#transferPreview"), 4, 1)
    page.locator("#ctx-goal").fill("Continue the synthetic fixture")
    transfer = work / "transfer.bin"
    download(page, "#transfer", transfer, "lifeboat-transfer.zip")
    with zipfile.ZipFile(transfer) as z:
        assert set(z.namelist()) == {"project.lifeboat", "handoff.json", "HANDOFF.md"}
        (work / "project.lifeboat").write_bytes(z.read("project.lifeboat"))
        (work / "handoff.json").write_bytes(z.read("handoff.json"))
    with zipfile.ZipFile(work / "project.lifeboat") as z:
        assert "project/.env" not in z.namelist()
        assert "project/index.html" in z.namelist()
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "tools/handoff.py"),
            str(work / "project.lifeboat"),
            str(work / "handoff.json"),
        ],
        check=True,
    )

    page.locator("#zip").set_input_files(str(old))
    expect(page.locator("#status")).to_contain_text("救生包验证与静态检查完成")
    expect(page.locator("#includeSecrets")).not_to_be_checked()
    expect_counts(page.locator("#packPreview"), 4, 0)
    expect(page.locator("#packOmissions")).to_be_hidden()
    restored = work / "restored.zip"
    download(page, "#restore", restored, "restored-project.zip")
    with zipfile.ZipFile(restored) as z:
        assert z.read("assets/icon.png") == bytes([0, 255, 127, 3])

    check_transfer_import(page, transfer, old_zip)
    check_renamed_bundle(page, work, old)
    check_manifest_only(page, work, transfer)

    page.locator("#zip").set_input_files(str(new_zip))
    expect(page.locator("#status")).to_contain_text("静态检查完成")
    download(page, "#bundle", new, "project.lifeboat")
    page.locator('nav a[href="#compare"]').click()
    # set_input_files bypasses the native picker. On iOS an extension filter
    # can grey out valid .lifeboat files before the page sees them.
    for selector, archive in (("#compareOld", old), ("#compareNew", new)):
        picker = page.locator(selector)
        assert not picker.get_attribute("accept"), selector
        picker.set_input_files(str(archive))
        expect(page.locator(selector + "Name")).to_have_text(archive.name)
    page.locator("#compareRun").click()
    expect(page.locator("#compareStatus")).to_contain_text("两个归档完整性已校验", timeout=30000)
    expect(page.locator("#compareStatus")).to_contain_text("修改 1 个")
    comparison = work / "comparison.json"
    download(page, "#compareExport", comparison, "lifeboat-comparison.json")
    r = json.loads(comparison.read_text(encoding="utf-8"))
    assert r["counts"]["modified"] == 1, r
    assert any(x["kind"] == "asset-absent" for x in r["risks"]), r
    assert r["execution"] == "not-run"

    # A restored ZIP contains the project files, not the Lifeboat manifest.
    # Replacing a valid selection must also invalidate the previous export.
    page.locator("#compareNew").set_input_files(str(restored))
    expect(page.locator("#compareExport")).to_be_disabled()
    page.locator("#compareRun").click()
    expect(page.locator("#compareStatus")).to_contain_text("project.lifeboat")
    expect(page.locator("#compareExport")).to_be_disabled()
    expect(page.locator("#compareResult")).to_be_hidden()

    page.locator('nav a[href="#backup"]').click()
    bad = work / "bad.lifeboat"
    with zipfile.ZipFile(old) as source, zipfile.ZipFile(bad, "w") as target:
        for info in source.infolist():
            data = source.read(info)
            if info.filename == "project/README.md":
                data = b"# Tampered"
            target.writestr(info.filename, data)
    page.locator("#zip").set_input_files(str(bad))
    expect(page.locator("#status")).to_contain_text("导入失败")
    expect(page.locator("#result")).to_be_hidden()
    inconsistent = work / "inconsistent.lifeboat"
    extra_decoded_bytes(inconsistent)
    page.locator("#zip").set_input_files(inconsistent)
    expect(page.locator("#status")).to_contain_text("导入失败")
    expect(page.locator("#result")).to_be_hidden()
    assert not errors, errors
    assert not external, external
    context.close()
    browser.close()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--engine", choices=["chromium", "webkit"], required=True)
    args = p.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with sync_playwright() as pw:
                test(
                    getattr(pw, args.engine),
                    f"http://127.0.0.1:{server.server_port}",
                    Path(tmp),
                    args.engine == "webkit",
                )
        finally:
            server.shutdown()
            server.server_close()
            thread.join()
    print(
        "PASS offline HTML demo, loopback UI, ZIP import/export, handoff, comparison, tamper rejection, no external requests:",
        args.engine,
    )


if __name__ == "__main__":
    main()
