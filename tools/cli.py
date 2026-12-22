"""Unified command-line interface; reports on stdout, diagnostics on stderr."""

import argparse
import json

from . import (
    __version__,
    audit_repository,
    execute_bundle,
    inventory_bundle,
    rescue,
    restore_bundle,
    verify_bundle,
    verify_handoff,
)
from .verify import PROFILES


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lifeboat", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    i = sub.add_parser("inventory", help="record a known-good bundle and keep its ID separately")
    i.add_argument("bundle")
    i.add_argument("--output", help="create a private inventory JSON file")
    r = sub.add_parser("rescue", help="plan exact recovery from 1–8 verified backups")
    r.add_argument("inventory", help="independent reference inventory JSON")
    r.add_argument("bundles", nargs="+", help="one or more .lifeboat bundles")
    r.add_argument("--expect", help="trusted inventory ID, required to write")
    r.add_argument("--output", help="create a new .lifeboat after full readback (default dry run)")
    r.add_argument("--details", action="store_true", help="include private path mappings")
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
    if args.command == "inventory":
        report = inventory_bundle(args.bundle, output=args.output)
        success = report["status"] in ("read", "recorded")
    elif args.command == "rescue":
        report = rescue(
            args.inventory,
            args.bundles,
            expect=args.expect,
            output=args.output,
            details=args.details,
        )
        success = report["status"] in ("ready", "recovered")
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
