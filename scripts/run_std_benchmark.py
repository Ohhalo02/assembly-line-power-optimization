"""Run the full 89-instance standard benchmark suite sequentially and merge summaries."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import _bootstrap  # noqa: F401
from salbpm.experiments import CSV_FIELDS, load_configs, run_matrix
from salbpm.summary import summarize

CONFIG_ORDER = [
    "sat_order_inc",
    "cp_sat",
    "cplex_cp",
    "maxsat_bin_compact",
    "sat_order_non_inc",
    "sat_order_no_win",
    "sat_iter_pb_seq",
    "maxsat_bin_direct",
    "maxsat_unary_seq",
    "gurobi_mip",
    "cplex_mip",
]

MAIN_CONFIGS = [
    "maxsat_unary_seq",
    "maxsat_bin_direct",
    "maxsat_bin_compact",
    "sat_iter_pb_seq",
    "sat_order_inc",
    "sat_order_non_inc",
    "gurobi_mip",
    "cplex_mip",
    "cplex_cp",
    "cp_sat",
]

ABLATION_CONFIGS = [
    "sat_iter_pb_seq",
    "sat_order_no_win",
    "sat_order_non_inc",
    "sat_order_inc",
]


def _merge_csvs(per_cfg_dirs: list[Path], out_csv: Path) -> int:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with out_csv.open("w", newline="", encoding="utf-8") as out_f:
        writer = csv.DictWriter(out_f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for cfg_dir in per_cfg_dirs:
            src_csv = cfg_dir / "results.csv"
            with src_csv.open(newline="", encoding="utf-8") as in_f:
                for row in csv.DictReader(in_f):
                    writer.writerow(row)
                    total += 1
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instances", type=Path, default=_bootstrap.ROOT / "instances" / "salbp3pm_std")
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()

    root = _bootstrap.ROOT
    all_cfgs = {
        c["name"]: c
        for c in (
            load_configs(root / "configs" / "std_all_solvers.json")
            + load_configs(root / "configs" / "std_ablation.json")
        )
    }
    instance_paths = sorted(args.instances.glob("*.json"))
    per_cfg_root = root / "results" / "std-60s"
    per_cfg_root.mkdir(parents=True, exist_ok=True)

    for cfg_name in CONFIG_ORDER:
        out_dir = per_cfg_root / cfg_name
        comp_path = out_dir / "completion.json"
        if comp_path.exists():
            comp = json.loads(comp_path.read_text(encoding="utf-8"))
            if comp.get("complete") and comp.get("errors", 1) == 0:
                print(f"[SKIP] {cfg_name} already completed cleanly.", flush=True)
                continue
        print(f"=== Running {cfg_name} on {len(instance_paths)} instances (timeout={args.timeout}s) ===", flush=True)
        failures = run_matrix(
            instance_paths,
            [all_cfgs[cfg_name]],
            out_dir,
            repeats=args.repeats,
            timeout_sec=args.timeout,
            seed=args.seed,
            threads=args.threads,
        )
        print(f"=== Finished {cfg_name}: failures={failures} ===", flush=True)
        if failures:
            raise RuntimeError(f"Configuration {cfg_name} recorded {failures} ERROR runs")

    main_dir = root / "results" / "std-all-60s"
    n_main = _merge_csvs([per_cfg_root / name for name in MAIN_CONFIGS], main_dir / "results.csv")
    _, main_conflicts = summarize(main_dir / "results.csv", main_dir / "summary")
    print(f"Merged std-all-60s: {n_main} rows, conflicts={len(main_conflicts)}", flush=True)

    abl_dir = root / "results" / "std-ablation-60s"
    n_abl = _merge_csvs([per_cfg_root / name for name in ABLATION_CONFIGS], abl_dir / "results.csv")
    _, abl_conflicts = summarize(abl_dir / "results.csv", abl_dir / "summary")
    print(f"Merged std-ablation-60s: {n_abl} rows, conflicts={len(abl_conflicts)}", flush=True)

    return 1 if (main_conflicts or abl_conflicts) else 0


if __name__ == "__main__":
    raise SystemExit(main())
