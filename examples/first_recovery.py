"""Run with the installed wheel: python -I examples/first_recovery.py [--keep NEW_DIR].

All files come from the adjacent four-file reading-list fixture. Nothing in
the archives is executed, and each result is checked against original bytes.
"""

import argparse
import hashlib
import json
import tempfile
import zipfile
from pathlib import Path

import lifeboat_recovery as lifeboat

SITE = Path(__file__).resolve().with_name("vite-site")


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def write_json(path, data):
    with path.open("xb") as f:
        f.write(json.dumps(data, indent=2, ensure_ascii=False).encode() + b"\n")


def sample_bundle(path, files):
    """A minimal independent v1 writer for the four known-safe example filenames."""
    items = [
        {"path": name, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()}
        for name, body in sorted(files.items())
    ]
    manifest = {
        "schema": "lifeboat.bundle.v1",
        "name": "Reading list",
        "sensitiveFilesIncluded": False,
        "files": items,
        "omitted": [],
    }
    with zipfile.ZipFile(path, "x", allowZip64=False) as z:
        z.writestr(zipfile.ZipInfo("lifeboat.json"), json.dumps(manifest).encode())
        for name, body in sorted(files.items()):
            z.writestr(zipfile.ZipInfo("project/" + name), body)


def exercise(root: Path) -> dict:
    inputs, results = root / "inputs", root / "results"
    inputs.mkdir(mode=0o700)
    results.mkdir(mode=0o700)
    files = {
        name: (SITE / name).read_bytes()
        for name in ("index.html", "books.js", "layout.css", "catalog.js")
    }
    inv = inputs / "inventory.json"
    with tempfile.TemporaryDirectory() as temp:
        original = Path(temp) / "original.lifeboat"
        sample_bundle(original, files)
        known = lifeboat.inventory_bundle(original, output=inv)
        require(known["status"] == "recorded", known)
        pin = known["inventory_id"]
    # The original archive is now gone. Keep this pin separate in real use.
    recent, older = inputs / "recent.lifeboat", inputs / "older.lifeboat"
    sample_bundle(
        recent,
        {
            "index.html": files["index.html"],
            "books.js": files["books.js"],
            "catalog.js": b"export const books=[];",
        },
    )
    sample_bundle(
        older,
        {
            "index.html": files["index.html"],
            "catalog.js": files["catalog.js"],
            "legacy/theme.css": files["layout.css"],
        },
    )
    damaged = inputs / "damaged.zip"
    with zipfile.ZipFile(damaged, "x") as z:
        for name, raw in sorted(files.items()):
            z.writestr(zipfile.ZipInfo(name), raw)
    # Change exactly one payload in a new, disposable local fixture.
    content = bytearray(damaged.read_bytes())
    content[content.index(files["index.html"])] ^= 1
    damaged.write_bytes(content)
    contract = inputs / "contract.json"
    write_json(
        contract,
        {
            "schema": "lifeboat.contract.v1",
            "entrypoints": ["index.html"],
            "edges": [
                ["index.html", "books.js"],
                ["books.js", "layout.css"],
                ["books.js", "catalog.js"],
            ],
        },
    )
    inputs_list = [recent, older]
    first = lifeboat.rescue(inv, [recent], expect=pin)
    require(first["status"] == "incomplete" and first["available_files"] == 2, first)
    write_json(results / "one-source.json", first)
    output = results / "recovered.lifeboat"
    receipt = results / "receipt.json"
    report = lifeboat.rescue(inv, inputs_list, expect=pin, output=output)
    require(report["status"] == "recovered" and report["counts"]["remapped"] == 1, report)
    write_json(receipt, report)
    replay = lifeboat.replay_recovery(receipt, inv, inputs_list, expect=pin, result=output)
    require(replay["status"] == "passed", replay)
    write_json(results / "replay.json", replay)
    project = results / "restored-project.zip"
    restored = lifeboat.restore_bundle(output, output=project, expect=pin)
    require(restored["status"] == "restored", restored)
    with zipfile.ZipFile(project) as z:
        require({p: z.read(p) for p in z.namelist()} == files, "unexpected content after restore")
    salvage = lifeboat.salvage(inv, [damaged], expect=pin)
    require(salvage["status"] == "incomplete" and salvage["entries"]["unreadable"] == 1, salvage)
    salvaged = results / "salvaged.lifeboat"
    fixed = lifeboat.salvage(inv, [damaged, older], expect=pin, output=salvaged)
    require(fixed["status"] == "recovered" and salvaged.read_bytes() == output.read_bytes(), fixed)
    write_json(results / "salvage.json", fixed)
    reserve = results / "reserve.lifeboat"
    saved = lifeboat.reserve(inv, inputs_list, expect=pin, output=reserve)
    require(saved["status"] == "saved", saved)
    write_json(results / "reserve.json", saved)
    copies = [*inputs_list, reserve]
    for lost in copies:
        survivors = [f for f in copies if f != lost]
        dry = lifeboat.rescue(inv, survivors, expect=pin)
        require(dry["status"] == "ready", dry)
    scope = lifeboat.triage(inv, inputs_list, expect=pin, contract=contract)
    require(scope["status"] == "ready", scope)
    vector = {
        "inventory_id": pin,
        "contract_id": scope["contract_id"],
        "plan_id": report["plan_id"],
        "recent_only": first["available_files"],
        "combined": report["available_files"],
        "restored_bytes_equal": True,
        "salvage_output_equal": True,
        "replay": replay["status"],
        "reserve_loss_plans": saved["loss_plans_verified"],
        "execution": "not-run",
    }
    write_json(results / "evidence.json", vector)
    with (root / "START-HERE.txt").open("xb") as guide:
        guide.write(
            (
                "Lifeboat · 阅读清单恢复练习 / Reading list lab\n\n"
                "在离线网页中选择「多包恢复」，再选择 inputs/inventory.json。\n"
                "先加 recent.lifeboat，检查应显示 2 / 4。再加 older.lifeboat，应显示 4 / 4。\n"
                "核对下方编号，再下载恢复包。到「检查与备份」打开它，恢复成普通 ZIP。\n"
                "另一条练习路径：清空选择，使用原清单和编号，开启抢救模式。\n"
                "单选 damaged.zip 应找回 3 个文件，加入 older.lifeboat 后可找回 4 个。\n\n"
                "Open Multi-backup recovery (多包恢复). Select inputs/inventory.json and recent.lifeboat.\n"
                "Add older.lifeboat to go from 2/4 to 4/4. Paste the ID below to allow a verified download.\n"
                "For salvage, reset, select the same inventory and ID, enable 抢救模式 and choose damaged.zip.\n"
                "The intentionally damaged example yields 3/4. Add older.lifeboat to reach 4/4.\n\n"
                "练习编号 / Practice inventory ID\n" + pin + "\n\n"
                "真实项目请将编号另存于可信位置。演示文件未加密。未运行导入的项目。\n"
                "Keep real pins independently. The samples are unencrypted. No project code ran.\n"
            ).encode()
        )
    return vector


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--keep", type=Path, help="create one new private directory for samples and evidence"
    )
    args = p.parse_args()
    if args.keep:
        args.keep.mkdir(mode=0o700)
        result = exercise(args.keep)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            result = exercise(Path(tmp))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
