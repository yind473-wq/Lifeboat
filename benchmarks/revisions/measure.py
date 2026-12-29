"""Compare ordinary retained bytes against two real revisions without running project code."""

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import tempfile
import zipfile
import zlib
from collections import Counter
from pathlib import Path

import lifeboat_recovery as lb

CASES = Path(__file__).with_name("cases.json")
NAMES = ("target", "near", "far")


def check(condition, cause):
    if not condition:
        raise ValueError(cause)


def git_bytes(folder, *args, input_bytes=None):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_ALLOW_PROTOCOL="",
        GIT_NO_LAZY_FETCH="1",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_TERMINAL_PROMPT="0",
        GIT_OPTIONAL_LOCKS="0",
    )
    return subprocess.check_output(
        ["git", "-c", "core.fsmonitor=false", *args],
        cwd=folder,
        env=env,
        timeout=45,
        input=input_bytes,
    )


def oracle(folder, oid, inventory):
    """Independent byte table from Git. Do not use the SDK parser or archive filters."""
    check(
        git_bytes(folder, "rev-parse", "--verify", "HEAD^{commit}").strip().decode() == oid,
        "checkout mismatch",
    )
    rows = {}
    for item in git_bytes(folder, "ls-tree", "-r", "-z", oid).split(b"\0"):
        if not item:
            continue
        descriptor, filename = item.split(b"\t", 1)
        mode, kind, key = descriptor.split()
        rows[filename.decode()] = (mode, kind, key)
    doc = json.loads(inventory.read_bytes())
    excluded = {row["path"] for row in doc["omitted"]}
    kept = {row["path"]: row for row in doc["files"]}
    check(
        not excluded & kept.keys() and set(rows) == (kept.keys() | excluded),
        "tree partition",
    )
    keys = []
    for path in kept:
        mode, kind, key = rows[path]
        check(mode in (b"100644", b"100755") and kind == b"blob", "not an ordinary file")
        keys.append(key)
    buf = io.BytesIO(git_bytes(folder, "cat-file", "--batch", input_bytes=b"\n".join(keys) + b"\n"))
    result = {}
    for (path, expected), key in zip(kept.items(), keys, strict=True):
        gitkey, kind, n = buf.readline().split()
        check(gitkey == key and kind == b"blob" and int(n) == expected["bytes"], "size")
        data = buf.read(int(n))
        check(len(data) == int(n) and buf.read(1) == b"\n", "Git read")
        check(hashlib.sha256(data).hexdigest() == expected["sha256"], "file differs")
        result[path] = data
    check(not buf.read(1), "unexpected bytes")
    return result, len(rows)


def read_zip(file, *, bundle=False):
    with zipfile.ZipFile(file) as archive:
        check(archive.testzip() is None, "ZIP readback")
        names = archive.namelist()
        check(len(names) == len(set(names)), "duplicate name")
        if bundle:
            check("lifeboat.json" in names, "missing manifest")
            names.remove("lifeboat.json")
            check(all(p.startswith("project/") for p in names), "unexpected member")
            return {p.removeprefix("project/"): archive.read(p) for p in names}
        return {p: archive.read(p) for p in names}


def compact(bundle, pin):
    """Require measured sizes and unchanged manifests from the installed implementation."""
    result = bundle.with_suffix(".compact.lifeboat")
    preview = lb.compact_bundle(bundle, expect=pin)
    check(preview["status"] == "ready", "expected measurable compression in this cohort")
    saved = lb.compact_bundle(bundle, expect=pin, output=result)
    check(saved == {**preview, "status": "saved", "readback": "passed"}, "preview/readback")
    check(saved["candidate_bytes"] == result.stat().st_size, "size prediction")
    check(lb.inventory_bundle(result).get("inventory_id") == pin, "compacted identity")
    with zipfile.ZipFile(bundle) as a, zipfile.ZipFile(result) as b:
        check(set(a.namelist()) == set(b.namelist()), "compacted paths")
        for name in a.namelist():
            check(a.read(name) == b.read(name), "compacted member changed")
    return result


def capture(folder, oid, tmp, label):
    inv, bundle = tmp / (label + ".json"), tmp / (label + ".lifeboat")
    report = lb.inventory_repository(folder, output=inv)
    check(report["status"] == "recorded" and report["commit"] == oid, "inventory")
    pin = report["inventory_id"]
    stored = lb.snapshot_repository(folder, output=bundle, expect=pin)
    check(stored["status"] == "saved", "capture")
    data, tracked = oracle(folder, oid, inv)
    check(read_zip(bundle, bundle=True) == data, "stored snapshot differs from Git")
    check(report["files"] + report["omitted"] == tracked, "tracked file count mismatch")
    strict = lb.drill_repository(folder, against=bundle, fail_on_omissions=True)
    check(
        strict["status"] == ("incomplete" if report["omitted"] else "passed"),
        "omission gate",
    )
    check(strict["project_zip_readback"] == "passed", "retained file round trip")
    reduced = compact(bundle, pin)
    summary = {
        "commit": oid,
        "inventory_id": pin,
        "tracked": tracked,
        "retained": len(data),
        "bytes": sum(map(len, data.values())),
        "omitted": report["omitted"],
        "reasons": report["exclusions"],
        "executable_bits_not_preserved": report["executable_modes_not_preserved"],
        "inventory_bytes": inv.stat().st_size,
        "full_stored_bytes": bundle.stat().st_size,
        "full_compact_bytes": reduced.stat().st_size,
        "strict_gate": strict["status"],
        "retained_equal_to_git": True,
    }
    return summary, data, inv, bundle


def compare(target, prev, tmp):
    meta, expected, inv, current = target
    _, older, _, old = prev
    pin = meta["inventory_id"]
    pool = set(older.values())
    available = {p for p, v in expected.items() if v in pool}
    exposed = set(expected.values()) - pool
    check(bool(exposed), "expected at least one absent content")
    out = tmp / "forbidden.lifeboat"
    before = lb.rescue(inv, [old], expect=pin, output=out, details=True)
    check(
        before["status"] == "incomplete" and not out.exists(),
        "partial written as complete",
    )
    found = {row["target"] for row in before["mapping"] if row["source"] is not None}
    check(found == available, "path availability mismatch")
    check(
        before["available_bytes"] == sum(len(expected[p]) for p in available),
        "byte coverage",
    )
    plan = lb.rescue(inv, [old, current], expect=pin)
    check(
        plan["status"] == "ready" and not plan["survives_any_one_source_loss"],
        "initial exposure",
    )
    spare = tmp / "reserve.lifeboat"
    saved = lb.reserve(inv, [current, old], expect=pin, output=spare)
    check(saved["status"] == "saved", "reserve")
    stash = read_zip(spare, bundle=True)
    check(len(stash) == len(exposed) and set(stash.values()) == exposed, "wrong reserve")
    check(saved["reserve_bytes"] == sum(map(len, exposed)), "wrong reserve bytes")
    check(saved["exposed_files"] == len(expected) - len(available), "wrong exposure count")
    reduced = compact(spare, saved["reserve_inventory_id"])
    sources = {"new": current, "old": old, "reserve": spare}
    repacked = {
        "new": current.with_suffix(".compact.lifeboat"),
        "old": old.with_suffix(".compact.lifeboat"),
        "reserve": reduced,
    }
    before_write = spare.read_bytes()
    refuse = lb.rescue(inv, [current, old], expect=pin, output=spare)
    check(
        refuse["status"] == "blocked" and spare.read_bytes() == before_write,
        "cannot replace existing reserve",
    )
    after = lb.rescue(inv, list(sources.values()), expect=pin)
    check(after["survives_any_one_source_loss"], "protection is not effective")
    trials = []
    for lost in sources:
        remaining = [p for name, p in sources.items() if name != lost]
        output = tmp / ("recovered-without-" + lost + ".lifeboat")
        ordinary = tmp / (lost + ".zip")
        record = tmp / (lost + ".json")
        r = lb.rescue(inv, remaining, expect=pin, output=output)
        check(
            r["status"] == "recovered",
            f"reconstruction {r.get('status')} {r.get('code')}",
        )
        record.write_text(json.dumps(r), encoding="utf-8")
        replay = lb.replay_recovery(record, inv, remaining[::-1], expect=pin, result=output)
        check(replay["status"] == "passed", "receipt replay")
        restore = lb.restore_bundle(output, expect=pin, output=ordinary)
        check(restore["status"] == "restored", "ordinary archive")
        check(read_zip(ordinary) == expected, "file mismatch")
        other = [p for name, p in repacked.items() if name != lost]
        compact_output = tmp / ("compact-without-" + lost + ".lifeboat")
        compact_result = lb.rescue(inv, other, expect=pin, output=compact_output)
        check(
            compact_result == r and compact_output.read_bytes() == output.read_bytes(),
            "deflate vs store",
        )
        trials.append(
            {
                "lost": lost,
                "files": len(expected),
                "bytes_equal": True,
                "replay": "passed",
                "compact_sources_same_output": True,
                "remapped": r["counts"]["remapped"],
                "plan_id": r["plan_id"],
            }
        )
    return {
        "reused_paths": len(available),
        "reused_bytes": before["available_bytes"],
        "remapped_from_previous": before["counts"]["remapped"],
        "unavailable_paths": len(expected) - len(available),
        "old_only_output_written": out.exists(),
        "survives_one_loss_before": plan["survives_any_one_source_loss"],
        "survives_one_loss_after": after["survives_any_one_source_loss"],
        "overwrite_refused": True,
        "reserve_compact_bytes": reduced.stat().st_size,
        "compact_fraction_pct": round(reduced.stat().st_size * 100 / meta["full_compact_bytes"], 3),
        "reserve_objects": len(stash),
        "reserve_payload_bytes": saved["reserve_bytes"],
        "reserve_stored_bytes": spare.stat().st_size,
        "fraction_of_full_pct": round(spare.stat().st_size * 100 / current.stat().st_size, 3),
        "single_loss_trials": trials,
    }


def run(inputs):
    all_rows = {}
    for repo, row in json.loads(CASES.read_bytes()).items():
        with tempfile.TemporaryDirectory(prefix="lifeboat-comparison-") as path:
            root = Path(path)
            facts = {}
            for name in NAMES:
                oid = row[name]["commit"]
                check(re.fullmatch("[a-f0-9]{40}", oid), "invalid revision")
                facts[name] = capture(inputs / oid, oid, root, name)
            measures = {}
            for label in ("near", "far"):
                folder = root / label
                folder.mkdir()
                measures[label] = compare(facts["target"], facts[label], folder)
            all_rows[repo] = {
                "language": row["language"],
                "revisions": {k: dict(tag=row[k]["tag"], **facts[k][0]) for k in facts},
                "measures": measures,
            }
    outcomes = Counter(r["strict_gate"] for d in all_rows.values() for r in d["revisions"].values())
    return {
        "lifeboat": lb.__version__,
        "imports": "Git blob bytes only",
        "compression_control": {
            "algorithm": "per-member STORE or DEFLATE",
            "level": "default",
            "zlib": zlib.ZLIB_RUNTIME_VERSION,
        },
        "execution": "not-run",
        "scope": "retained-files-only",
        "projects": all_rows,
        "strict_gates": dict(outcomes),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.inputs.resolve(strict=True)), indent=2, ensure_ascii=True))
