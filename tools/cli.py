"""Unified command-line interface; reports on stdout, diagnostics on stderr."""

import argparse
import json

from . import (
    __version__,
    audit_repository,
    compact_bundle,
    drill_repository,
    execute_bundle,
    inventory_bundle,
    inventory_repository,
    replay_recovery,
    rescue,
    reserve,
    restore_bundle,
    salvage,
    snapshot_repository,
    triage,
    verify_bundle,
    verify_handoff,
    vite_contract,
)
from .protocol import SCHEMAS, protocol_schema
from .verify import PROFILES


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lifeboat", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    schema = sub.add_parser("schema", help="print a bundled JSON Schema Draft 2020-12 document")
    schema.add_argument("name", choices=SCHEMAS)
    i = sub.add_parser("inventory", help="record a known-good bundle and keep its ID separately")
    source = i.add_mutually_exclusive_group(required=True)
    source.add_argument("bundle", nargs="?")
    source.add_argument("--repo", help="use committed Git objects independently of a backup")
    i.add_argument("--details", action="store_true", help="include private Git omission paths")
    i.add_argument("--output", help="create a private inventory JSON file")
    snap = sub.add_parser("snapshot", help="capture a Git commit as a portable .lifeboat")
    snap.add_argument("--repo", default=".")
    snap.add_argument("--expect", help="refuse if committed inventory changed")
    snap.add_argument("--output", required=True, help="new .lifeboat path")
    snap.add_argument("--details", action="store_true", help="include private omission paths")
    drill = sub.add_parser("drill", help="rehearse a real ZIP restore against committed Git bytes")
    drill.add_argument("--repo", default=".")
    drill.add_argument(
        "--against", help="check an existing .lifeboat instead of creating a scratch copy"
    )
    drill.add_argument("--contract", help="validate a lifeboat.contract.v1 dependency graph")
    drill.add_argument("--expect-contract", help="require the separately reviewed contract ID")
    drill.add_argument(
        "--fail-on-omissions", action="store_true", help="require no excluded Git paths"
    )
    drill.add_argument("--details", action="store_true", help="include private paths and witnesses")
    contract = sub.add_parser("contract", help="convert existing build metadata to required paths")
    contract.add_argument("--vite", required=True, help="existing .vite/manifest.json")
    contract.add_argument(
        "--prefix", default="", help="relative output directory inside the Git tree"
    )
    contract.add_argument("--output", required=True, help="new contract JSON")
    r = sub.add_parser("rescue", help="plan exact recovery from 1–8 verified backups")
    r.add_argument("inventory", help="independent reference inventory JSON")
    r.add_argument("bundles", nargs="+", help="one or more .lifeboat bundles")
    r.add_argument("--expect", help="trusted inventory ID, required to write")
    r.add_argument("--output", help="create a new .lifeboat after full readback (default dry run)")
    r.add_argument("--details", action="store_true", help="include private path mappings")
    reserve_parser = sub.add_parser(
        "reserve", help="protect exposed files against a single lost backup"
    )
    reserve_parser.add_argument("inventory")
    reserve_parser.add_argument("bundles", nargs="+", help="1–7 strict backups")
    reserve_parser.add_argument("--expect", required=True, help="trusted inventory ID")
    reserve_parser.add_argument("--output", help="new private reserve.lifeboat (default dry run)")
    reserve_parser.add_argument("--details", action="store_true", help="show private exposed paths")
    compact = sub.add_parser("compact", help="measure or save a smaller verified .lifeboat copy")
    compact.add_argument("bundle", help="a full or reserve bundle, never a transfer ZIP")
    compact.add_argument("--expect", required=True, help="trusted ID of this exact inventory")
    compact.add_argument(
        "--output", help="new archive only if smaller. Keep the original for handoff checks"
    )
    salvage_parser = sub.add_parser(
        "salvage", help="match whole files in damaged backups or ordinary ZIPs"
    )
    salvage_parser.add_argument("inventory")
    salvage_parser.add_argument(
        "archives", nargs="+", help="1–8 readable ZIPs with intact directories"
    )
    salvage_parser.add_argument("--expect", required=True, help="separately retained inventory ID")
    salvage_parser.add_argument("--output", help="new complete .lifeboat only (default dry run)")
    salvage_parser.add_argument(
        "--details", action="store_true", help="include private path mappings"
    )
    components = sub.add_parser(
        "triage", help="check declared components independently of full recovery"
    )
    components.add_argument("inventory")
    components.add_argument("sources", nargs="+", help="1–8 independent recovery inputs")
    components.add_argument("--contract", required=True, help="reference requirements JSON")
    components.add_argument("--expect", help="independently saved inventory ID")
    components.add_argument("--expect-contract", help="independently saved contract ID")
    components.add_argument(
        "--entry", action="append", dest="entries", help="declared entrypoint, repeatable"
    )
    components.add_argument(
        "--save-scope", help="new scoped inventory, requires entries and both IDs"
    )
    components.add_argument(
        "--salvage", action="store_true", help="explicitly allow damaged or ordinary ZIP files"
    )
    components.add_argument(
        "--details", action="store_true", help="include private names and gap witnesses"
    )
    replay = sub.add_parser("replay", help="recompute a recovery receipt and verify the output")
    replay.add_argument("inventory")
    replay.add_argument("sources", nargs="+", help="original inputs to the recovery")
    replay.add_argument("--expect", required=True, help="trusted reference inventory ID")
    replay.add_argument("--receipt", required=True, help="completed rescue or salvage JSON")
    replay.add_argument("--result", required=True, help="recovered .lifeboat")
    z = sub.add_parser("restore", help="restore retained files to a new ordinary ZIP")
    z.add_argument("bundle")
    z.add_argument("--expect", required=True, help="trusted inventory ID")
    z.add_argument("--output", required=True, help="new project ZIP")
    v = sub.add_parser("verify", help="verify bundle integrity without execution")
    v.add_argument("bundle")
    h = sub.add_parser("handoff", help="verify handoff binding and bundle integrity")
    h.add_argument("bundle")
    h.add_argument("sidecar")
    a = sub.add_parser("audit", help="audit committed Git metadata")
    a.add_argument("--repo", default=".")
    a.add_argument("--fail-on", choices=["none", "warnings"], default="none")
    e = sub.add_parser("execute", help="explicit offline Docker execution on a disposable host")
    e.add_argument("bundle")
    e.add_argument("--profile", required=True, choices=PROFILES)
    e.add_argument("--image", required=True)
    e.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args(argv)
    if args.command == "schema":
        report = protocol_schema(args.name)
        success = True
    elif args.command == "inventory":
        if args.repo is not None:
            report = inventory_repository(args.repo, output=args.output, details=args.details)
        else:
            report = inventory_bundle(args.bundle, output=args.output)
        success = report["status"] in ("read", "recorded")
    elif args.command == "snapshot":
        report = snapshot_repository(
            args.repo, output=args.output, expect=args.expect, details=args.details
        )
        success = report["status"] == "saved"
    elif args.command == "drill":
        report = drill_repository(
            args.repo,
            against=args.against,
            contract=args.contract,
            expect_contract=args.expect_contract,
            fail_on_omissions=args.fail_on_omissions,
            details=args.details,
        )
        success = report["status"] == "passed"
    elif args.command == "contract":
        report = vite_contract(args.vite, prefix=args.prefix, output=args.output)
        success = report["status"] == "saved"
    elif args.command == "rescue":
        report = rescue(
            args.inventory,
            args.bundles,
            expect=args.expect,
            output=args.output,
            details=args.details,
        )
        success = report["status"] in ("ready", "recovered")
    elif args.command == "reserve":
        report = reserve(
            args.inventory,
            args.bundles,
            expect=args.expect,
            output=args.output,
            details=args.details,
        )
        success = report["status"] in ("ready", "saved", "already-covered")
    elif args.command == "compact":
        report = compact_bundle(args.bundle, expect=args.expect, output=args.output)
        success = report["status"] in ("ready", "saved", "unchanged")
    elif args.command == "salvage":
        report = salvage(
            args.inventory,
            args.archives,
            expect=args.expect,
            output=args.output,
            details=args.details,
        )
        success = report["status"] in ("ready", "recovered")
    elif args.command == "triage":
        report = triage(
            args.inventory,
            args.sources,
            contract=args.contract,
            expect=args.expect,
            expect_contract=args.expect_contract,
            entries=args.entries,
            save_scope=args.save_scope,
            allow_salvage=args.salvage,
            details=args.details,
        )
        success = report["status"] in ("ready", "scope-saved")
    elif args.command == "replay":
        report = replay_recovery(
            args.receipt, args.inventory, args.sources, expect=args.expect, result=args.result
        )
        success = report["status"] == "passed"
    elif args.command == "restore":
        report = restore_bundle(args.bundle, output=args.output, expect=args.expect)
        success = report["status"] == "restored"
    elif args.command == "verify":
        report = verify_bundle(args.bundle)
        success = report["integrity"]["status"] == "passed"
    elif args.command == "handoff":
        report = verify_handoff(args.bundle, args.sidecar)
        success = report["binding"] == report["integrity"] == "passed"
    elif args.command == "audit":
        report = audit_repository(args.repo)
        state = report["audit"]["status"]
        success = state == "clear" or (state == "attention" and args.fail_on == "none")
    else:
        try:
            report = execute_bundle(
                args.bundle, profile=args.profile, image=args.image, timeout=args.timeout
            )
        except ValueError as exc:
            parser.error(str(exc))
        success = (
            report["integrity"]["status"] == "passed" and report["execution"]["status"] == "passed"
        )
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
