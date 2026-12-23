"""Seeded recovery trials. Judge results by raw byte equality in an independent reader.

Run from the source tree. Nothing in the test project is executed. Optional
--repo must name a trusted local checkout, small enough for the selected trial.
Use only public, benign inputs when publishing benchmark summaries.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import platform
import random
import statistics
import subprocess
import sys
import tempfile
import time
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools import (  # noqa: E402
    __version__,
    drill_repository,
    inventory_bundle,
    inventory_repository,
    rescue,
    reserve,
    restore_bundle,
    salvage,
    snapshot_repository,
    triage,
    verify_bundle,
)


def write(path, files, *, damage=None):
    """Independent v1 fixture writer. Damage changes stored data only, after closing."""
    records = [
        {"path": p, "bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}
        for p, raw in files.items()
    ]
    meta = {
        "schema": "lifeboat.bundle.v1",
        "sensitiveFilesIncluded": False,
        "files": records,
        "omitted": [],
    }
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("lifeboat.json", json.dumps(meta))
        for name, data in files.items():
            archive.writestr("project/" + name, data)
    if damage is not None:
        assert files[damage]
        with zipfile.ZipFile(path) as archive:
            entry = archive.getinfo("project/" + damage)
        offset = entry.header_offset + 30 + len(entry.filename.encode()) + len(entry.extra)
        with path.open("r+b") as output:
            output.seek(offset)
            byte = output.read(1)[0]
            output.seek(offset)
            output.write(bytes([byte ^ 1]))
    return path


def read(path):
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None
        assert len(z.namelist()) == len(set(z.namelist()))
        assert all(n == "lifeboat.json" or n.startswith("project/") for n in z.namelist())
        return {n[8:]: z.read(n) for n in z.namelist() if n.startswith("project/")}


def source(seed):
    rng = random.Random(seed)
    files = {f"src/{i}.ts": rng.randbytes(50 + i * 31) for i in range(20)}
    files["empty"] = b""
    files["duplicate"] = files["src/3.ts"]
    files["文件.txt"] = "内容".encode()
    files["asset.bin"] = rng.randbytes(8193)
    return files


def scenario(files, index, rng):
    paths = list(files)
    rng.shuffle(paths)
    n = 2 + index % 7
    pieces = [{} for _ in range(n)]
    mode = index % 6
    lost = rng.choice([p for p in paths if files[p] and list(files.values()).count(files[p]) == 1])
    for j, p in enumerate(paths):
        # Modes 1 and 3 remove all correct copies of exactly one distinct payload.
        if p == lost and mode in (1, 3):
            if mode == 3:
                pieces[j % n][p] = bytes([files[p][0] ^ 1]) + files[p][1:]
            continue
        name = f"moved/{j}" if (j % 3 == 0 and mode in (2, 3, 4)) else p
        pieces[j % n][name] = files[p]
        if mode == 4:
            pieces[(j + 1) % n]["also/" + p] = files[p]
    # Mode 5 removes the same two paths in all donors.
    if mode == 5:
        for donor in pieces:
            donor.pop("src/1.ts", None)
            donor.pop("src/2.ts", None)
    for i, donor in enumerate(pieces):
        donor[f"foreign/{i}"] = b"unrelated"
    return pieces


def compare_bytes(files, donors, report, counters):
    # Independent oracle over bytes, without Lifeboat hashes or source masks.
    values = [set(d.values()) for d in donors]
    expected = set(files.values())
    available = set.union(*values)
    by_path = {m["target"]: m for m in report["mapping"]}
    assert set(by_path) == set(files)
    for name, raw in files.items():
        absent = raw not in available
        flagged = by_path[name]["source"] is None
        counters[("tp" if flagged else "fn") if absent else ("fp" if flagged else "tn")] += 1
    recoverable = expected <= available
    # Distinct foreign rows make each donor a distinct file set for this test.
    robust = all(
        expected <= set().union(*(v for i, v in enumerate(values) if i != drop))
        for drop in range(len(values))
    )
    minimum = next(
        k
        for k in range(len(values) + 1)
        if any(
            expected & available <= set().union(*combo)
            for combo in itertools.combinations(values, k)
        )
    )
    assert report["minimum_sources_for_available"] == minimum
    assert report["survives_any_one_source_loss"] == robust
    return recoverable


def trials(root, seed, rounds):
    files = source(seed)
    inv = root / "trusted.json"
    reference = write(root / "original", files)
    pin = inventory_bundle(reference, output=inv)["inventory_id"]
    reference.unlink()
    rng = random.Random(seed)
    flags = Counter(tp=0, tn=0, fp=0, fn=0)
    summary = Counter(available=0, identical=0, incomplete=0, spurious_outputs=0)
    timings = []
    for i in range(rounds):
        pieces = scenario(files, i, rng)
        inputs = [write(root / str(j), contents) for j, contents in enumerate(pieces)]
        output = root / "result"
        start = time.perf_counter()
        report = rescue(inv, inputs, expect=pin, output=output, details=True)
        timings.append((time.perf_counter() - start) * 1000)
        recoverable = compare_bytes(files, pieces, report, flags)
        if recoverable:
            summary["available"] += 1
            assert report["status"] == "recovered"
            summary["identical"] += int(read(output) == files)
        else:
            summary["incomplete"] += 1
            summary["spurious_outputs"] += int(output.exists())
            assert report["status"] == "incomplete"
        output.unlink(missing_ok=True)
    return {
        "seed": seed,
        "rounds": rounds,
        "target_files": len(files),
        "donors": [2, 8],
        "missing_payload_detection": dict(flags),
        "restores": dict(summary),
        "oracle_cases_for_minimum_and_single_loss": rounds,
        "median_ms": round(statistics.median(timings), 3),
        "p95_ms": round(sorted(timings)[(95 * len(timings) - 1) // 100], 3),
    }


def corrupted(root, seed, rounds):
    files = source(seed)
    reference = write(root / "original", files)
    inv = root / "protected.json"
    pin = inventory_bundle(reference, output=inv)["inventory_id"]
    reference.unlink()
    rng = random.Random(seed)
    names = [f"src/{i}.ts" for i in range(20) if i != 3]
    counts = Counter(
        strict_blocked=0,
        complementary=0,
        identical=0,
        shared_losses=0,
        safely_incomplete=0,
        spurious_outputs=0,
    )
    out = root / "repair"
    for i in range(rounds):
        left, right = rng.sample(names, 2)
        same = i % 2 == 0
        inputs = [
            write(root / "left", files, damage=left),
            write(root / "right", files, damage=left if same else right),
        ]
        counts["strict_blocked"] += int(rescue(inv, inputs, expect=pin)["status"] == "blocked")
        result = salvage(inv, inputs, expect=pin, output=out)
        assert result["entries"]["unreadable"] == 2
        if same:
            counts["shared_losses"] += 1
            counts["safely_incomplete"] += int(result["status"] == "incomplete")
            counts["spurious_outputs"] += int(out.exists())
        else:
            counts["complementary"] += 1
            counts["identical"] += int(result["status"] == "recovered" and read(out) == files)
        out.unlink(missing_ok=True)
    return {"rounds": rounds, **counts}


def real(repo, root):
    reference = root / "git.json"
    snapshot = root / "git.lifeboat"
    record = inventory_repository(repo, output=reference)
    assert record["status"] == "recorded" and record["omitted"] == 0
    pin = record["inventory_id"]
    assert snapshot_repository(repo, output=snapshot, expect=pin)["status"] == "saved"
    expected = read(snapshot)
    # Compare to independent Git archive output. This fixture has no export filters.
    git_zip = root / "git.zip"
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "archive",
            "--format=zip",
            "--output",
            str(git_zip),
            record["commit"],
        ],
        check=True,
        timeout=30,
    )
    with zipfile.ZipFile(git_zip) as z:
        assert {n: z.read(n) for n in z.namelist() if not n.endswith("/")} == expected
    nonempty = [
        name for name, data in expected.items() if data and list(expected.values()).count(data) == 1
    ]
    assert len(nonempty) >= 2
    a, b = sorted(nonempty, key=lambda name: -len(expected[name]))[:2]
    valid_subset = write(root / "partial", {p: v for p, v in expected.items() if p != a})
    assert verify_bundle(valid_subset)["integrity"]["status"] == "passed"
    gap = drill_repository(repo, against=valid_subset)
    assert gap["status"] == "incomplete" and gap["comparison"]["missing"] == 1
    donors = [write(root / "previous", {"renamed.dat": expected[a]}), valid_subset]
    result = root / "reassembled"
    plan = rescue(reference, donors, expect=pin, output=result)
    assert read(result) == expected
    donors = [write(root / "crc-1", expected, damage=a), write(root / "crc-2", expected, damage=b)]
    fixed = root / "salvage"
    recovered = salvage(reference, donors, expect=pin, output=fixed)
    assert read(fixed) == expected
    return {
        "commit": record["commit"],
        "inventory_id": pin,
        "files": len(expected),
        "bytes": record["bytes"],
        "reference_bytes": reference.stat().st_size,
        "git_archive_equal": True,
        "valid_subset_gap": gap["comparison"],
        "merged_counts": plan["counts"],
        "merged_bytes_equal": True,
        "damaged_entries": recovered["entries"],
        "salvaged_bytes_equal": True,
    }


def resilience(repo, peer, root):
    """Capture two real revisions. Rebuild without each source, including the new reserve."""
    inventory, backup, previous, spare = [
        root / p for p in ("revision.json", "head", "peer", "reserve")
    ]
    target = inventory_repository(repo, output=inventory)
    pin = target["inventory_id"]
    for checkout, path in [(repo, backup), (peer, previous)]:
        saved = snapshot_repository(checkout, output=path)
        assert saved["status"] == "saved" and saved["omitted"] == 0
    files, older = read(backup), read(previous)
    copies = set(older.values())
    exposed = set(files.values()) - copies
    assert exposed and any(f in copies for f in files.values())
    original = rescue(inventory, [previous, backup], expect=pin)
    assert original["status"] == "ready" and not original["survives_any_one_source_loss"]
    saved = reserve(inventory, [backup, previous], expect=pin, output=spare)
    assert saved["status"] == "saved" and set(read(spare).values()) == exposed
    assert saved["reserve_bytes"] == sum(map(len, exposed))
    sources = [backup, previous, spare]
    protected = rescue(inventory, sources, expect=pin)
    assert protected["survives_any_one_source_loss"]
    trials = []
    for removed in sources:
        remaining = [s for s in sources if s != removed]
        output = root / "remade"
        r = rescue(inventory, remaining, expect=pin, output=output)
        assert r["status"] == "recovered" and read(output) == files
        trials.append(
            {"lost": removed.name, "identical": True, "remapped": r["counts"]["remapped"]}
        )
        output.unlink()
    return {
        "target": target["commit"],
        "peer": inventory_repository(peer)["commit"],
        "full_stored_archive_bytes": backup.stat().st_size,
        "reserve_stored_archive_bytes": spare.stat().st_size,
        "reserve_payload_bytes": saved["reserve_bytes"],
        "exposed_paths": saved["exposed_files"],
        "unique_exposed_contents": saved["reserve_objects"],
        "single_loss_before": original["survives_any_one_source_loss"],
        "single_loss_after": protected["survives_any_one_source_loss"],
        "rebuild_after_loss": trials,
    }


def component_trial(root, contract, entry):
    """Use only the other revision as a source. Verify bytes against the original independently."""
    original, peer = root / "revision.json", root / "peer"
    expected = read(root / "head")
    pin = json.loads(original.read_bytes())
    # These fixtures were just captured in this harness from the two trusted Git trees.
    saved_id = inventory_bundle(root / "head")["inventory_id"]
    assert len(pin["files"]) == len(expected)
    assessment = triage(original, [peer], contract=contract, expect=saved_id)
    assert assessment["project_status"] == "incomplete" and assessment["status"] == "incomplete"
    child = root / "child.json"
    selected = triage(
        original,
        [peer],
        contract=contract,
        expect=saved_id,
        expect_contract=assessment["contract_id"],
        entries=[entry],
        save_scope=child,
    )
    assert selected["project_status"] == "incomplete" and selected["status"] == "scope-saved"
    subset_id = selected["scope_inventory_id"]
    component = root / "component.lifeboat"
    recovered = rescue(child, [peer], expect=subset_id, output=component)
    assert recovered["status"] == "recovered"
    scratch = root / "component.zip"
    assert restore_bundle(component, output=scratch, expect=subset_id)["status"] == "restored"
    # Simple independent transitive closure, without Contract or its traversal implementation.
    spec = json.loads(Path(contract).read_bytes())
    paths = {entry}
    while True:
        expanded = paths | {b for a, b in spec["edges"] if a in paths}
        if expanded == paths:
            break
        paths = expanded
    with zipfile.ZipFile(scratch) as archive:
        assert set(archive.namelist()) == paths and all(
            archive.read(f) == expected[f] for f in paths
        )
    return {
        "project_status": assessment["project_status"],
        "parent_files": len(expected),
        "available_from_peer": assessment["project_available"],
        "requirements": assessment["assessment"],
        "scope_files": len(paths),
        "scope_bytes": sum(len(expected[f]) for f in paths),
        "scope_inventory_id": subset_id,
        "derivation_id": selected["derivation_id"],
        "independent_closure_bytes_equal": True,
        "execution": "not-run",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, default=53207)
    parser.add_argument("--rounds", type=int, default=168)
    parser.add_argument(
        "--repo",
        type=Path,
        help="optional small local fixture without exclusions or export filters",
    )
    parser.add_argument(
        "--peer", type=Path, help="optional second trusted checkout with some overlapping content"
    )
    parser.add_argument(
        "--contract", type=Path, help="optional trusted path requirements for two revisions"
    )
    parser.add_argument("--entry", help="declared entrypoint that the peer must be able to provide")
    args = parser.parse_args()
    if bool(args.contract) != bool(args.entry) or (args.contract and not args.peer):
        parser.error("--contract and --entry require --peer and must be supplied together")
    if args.peer and not args.repo:
        parser.error("use --peer only with --repo")
    if not __debug__ or not 6 <= args.rounds <= 10000:
        parser.error("enable assertions and select 6–10,000 rounds")
    with tempfile.TemporaryDirectory(prefix="lifeboat-trials-") as tmp:
        root = Path(tmp)
        report = {
            "version": __version__,
            "python": platform.python_version(),
            "system": platform.system(),
            "whole_files": trials(root, args.seed, args.rounds),
            "crc_damage": corrupted(root, args.seed, args.rounds // 2),
        }
        if args.repo:
            report["git_project"] = real(args.repo.resolve(), root)
        if args.peer:
            report["resilience"] = resilience(args.repo.resolve(), args.peer.resolve(), root)
        if args.contract:
            report["component"] = component_trial(root, args.contract, args.entry)
        print(json.dumps(report, indent=2))
        cases = report["whole_files"]
        errors = cases["missing_payload_detection"]
        results = cases["restores"]
        assert not errors["fp"] and not errors["fn"] and not results["spurious_outputs"]
        assert results["available"] == results["identical"]
        crc = report["crc_damage"]
        assert crc["strict_blocked"] == crc["rounds"] and crc["complementary"] == crc["identical"]
        assert crc["shared_losses"] == crc["safely_incomplete"] and not crc["spurious_outputs"]


if __name__ == "__main__":
    main()
