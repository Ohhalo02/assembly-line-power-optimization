"""Run a sequential instance x configuration x repeat matrix."""
import argparse
from pathlib import Path
import _bootstrap
from salbpm.experiments import load_configs, run_matrix


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instances", type=Path, required=True)
    parser.add_argument("--configs", default=str(_bootstrap.ROOT / "configs/tv1.json"))
    parser.add_argument("--output", required=True, help="new directory; existing results are never overwritten")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--threads", type=int, default=1)
    args = parser.parse_args()
    try:
        failures = run_matrix(sorted(args.instances.glob("*.json")), load_configs(args.configs), args.output,
                              repeats=args.repeats, timeout_sec=args.timeout, seed=args.seed, threads=args.threads)
        return int(failures > 0)
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
