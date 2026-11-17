"""Verify tiny fixtures by enumeration, optionally compare configured solvers."""
import argparse
from pathlib import Path
import _bootstrap
from salbpm.experiments import load_configs
from salbpm.verification import verify_suite


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instances", type=Path, default=_bootstrap.ROOT / "instances/verification")
    parser.add_argument("--configs", help="omit to check the independent reference only")
    parser.add_argument("--output", required=True)
    parser.add_argument("--timeout", type=float, default=30)
    parser.add_argument("--max-nodes", type=int, default=2_000_000)
    args = parser.parse_args()
    try:
        return 0 if verify_suite(sorted(args.instances.glob("*.json")), args.output,
                                  configs=load_configs(args.configs) if args.configs else (),
                                  timeout_sec=args.timeout, max_nodes=args.max_nodes) else 1
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
