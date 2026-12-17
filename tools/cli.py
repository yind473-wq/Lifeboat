"""Unified command-line interface; reports on stdout, diagnostics on stderr."""
import argparse
import json
from . import (__version__, verify_bundle, verify_handoff, audit_repository,
               execute_bundle)
from .verify import PROFILES


def main(argv=None):
    parser = argparse.ArgumentParser(prog="lifeboat", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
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
    if args.command == "verify":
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
            report = execute_bundle(args.bundle, profile=args.profile,
                                    image=args.image, timeout=args.timeout)
        except ValueError as exc:
            parser.error(str(exc))
        success = (report["integrity"]["status"] == "passed" and
                   report["execution"]["status"] == "passed")
    print(json.dumps(report, ensure_ascii=True, indent=2))
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
