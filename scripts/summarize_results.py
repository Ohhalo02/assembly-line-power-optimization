"""Create aggregate CSV, detect contradictory claims, optionally plot a cactus."""
import argparse
import _bootstrap
from salbpm.summary import plot_cactus, summarize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv")
    parser.add_argument("--output", required=True)
    parser.add_argument("--plots", action="store_true", help="requires matplotlib; uses cnsplots.setup_matplotlib if installed")
    args = parser.parse_args()
    try:
        rows, conflicts = summarize(args.csv, args.output)
        if args.plots:
            plot_cactus(rows, args.output)
        print(f"{len(rows)} runs; {len(conflicts)} conflicting instance(s); output: {args.output}")
        return int(bool(conflicts))
    except (ValueError, OSError, ImportError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
