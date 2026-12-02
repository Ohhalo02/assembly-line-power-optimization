"""Run sequential 1-worker 60s fix benchmarks, patch killed baseline runs, and merge clean summaries."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path

import _bootstrap  # noqa: F401
from salbpm.experiments import CSV_FIELDS, load_configs, run_matrix
from salbpm.summary import summarize


NEW_CONFIG_RUNS = [
    ("sat_order_non_inc_no_win", "sat_order_non_inc_no_win"),
    ("sat_iter_pb_seq", "sat_iter_pb_seq_cd195_v2"),
]

RESUME_TAIL_CONFIGS = [
    ("cse_inc", "cse_inc", "cse_inc_tail"),
    ("sat_order_lin", "sat_order_lin", "sat_order_lin_tail"),
]

PATCH_BASELINES = ["cp_sat", "cplex_cp", "gurobi_mip", "cplex_mip"]

MAIN_CONFIG_SOURCES = [
    ("maxsat_unary_seq", "std-60s/maxsat_unary_seq"),
    ("maxsat_bin_direct", "std-60s/maxsat_bin_direct"),
    ("maxsat_bin_compact", "std-60s/maxsat_bin_compact"),
    ("sat_iter_pb_seq", "std-60s/sat_iter_pb_seq_cd195_v2"),
    ("cse_inc", "std-60s/cse_inc"),
    ("sat_order_inc", "std-60s/sat_order_inc"),
    ("sat_order_non_inc", "std-60s/sat_order_non_inc"),
    ("gurobi_mip", "std-60s/gurobi_mip"),
    ("cplex_mip", "std-60s/cplex_mip"),
    ("cplex_cp", "std-60s/cplex_cp"),
    ("cp_sat", "std-60s/cp_sat"),
]

ABLATION_CONFIG_SOURCES = [
    ("sat_iter_pb_seq", "std-60s/sat_iter_pb_seq_cd195_v2"),
    ("cse_inc", "std-60s/cse_inc"),
    ("sat_order_lin", "std-60s/sat_order_lin"),
    ("sat_order_no_win", "std-60s/sat_order_no_win"),
    ("sat_order_non_inc_no_win", "std-60s/sat_order_non_inc_no_win"),
    ("sat_order_inc", "std-60s/sat_order_inc"),
    ("sat_order_non_inc", "std-60s/sat_order_non_inc"),
]


def _is_complete(out_dir: Path) -> bool:
    comp_path = out_dir / "completion.json"
    if not comp_path.exists():
        return False
    comp = json.loads(comp_path.read_text(encoding="utf-8"))
    return bool(comp.get("complete") and comp.get("errors", 1) == 0)


def _find_killed_unknown_instances(base_dir: Path) -> list[str]:
    csv_path = base_dir / "results.csv"
    killed: list[str] = []
    with csv_path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            if row["timed_out"] == "True" and row["status"] == "UNKNOWN":
                run_dir = base_dir / Path(row["result_path"]).parent
                has_sr = (run_dir / "solver-result.json").exists()
                has_cp = (run_dir / "incumbent.json").exists()
                if not has_sr and not has_cp:
                    killed.append(row["instance"])
    return killed


def _load_rows(csv_path: Path, path_prefix: str) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    with csv_path.open(newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            updated = dict(row)
            updated["result_path"] = f"{path_prefix}/{row['result_path']}"
            out[row["instance"]] = updated
    return out


def _write_merged_csv(
    sources: list[tuple[str, str]],
    patch_root: Path,
    results_root: Path,
    out_csv: Path,
    instance_order: list[str],
) -> int:
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    total = 0
    with out_csv.open("w", newline="", encoding="utf-8") as out_f:
        writer = csv.DictWriter(out_f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for cfg_name, rel_src in sources:
            base_rows = _load_rows(results_root / rel_src / "results.csv", f"../{rel_src}")
            tail_csv = results_root / "std-60s" / f"{cfg_name}_tail" / "results.csv"
            if tail_csv.exists():
                base_rows.update(_load_rows(tail_csv, f"../std-60s/{cfg_name}_tail"))
            patch_csv = patch_root / cfg_name / "results.csv"
            if cfg_name in PATCH_BASELINES and patch_csv.exists():
                patch_rows = _load_rows(patch_csv, f"../{patch_root.name}/{cfg_name}")
                base_rows.update(patch_rows)
            for inst_name in instance_order:
                writer.writerow(base_rows[inst_name])
                total += 1
    return total


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--instances", type=Path, default=_bootstrap.ROOT / "instances" / "salbp3pm_std")
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--seed", type=int, default=2026)
    parser.add_argument("--threads", type=int, default=1)
    parser.add_argument("--summary-tag", default="summary-v2")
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
    by_name = {json.loads(p.read_text(encoding="utf-8"))["name"]: p for p in instance_paths}
    instance_order = [json.loads(p.read_text(encoding="utf-8"))["name"] for p in instance_paths]

    results_root = root / "results"
    std_dir = results_root / "std-60s"
    patch_root = results_root / "std-60s-patch"
    patch_root.mkdir(parents=True, exist_ok=True)

    # 1. Resume any paused configs via *_tail folders without touching existing dirs,
    # then run remaining full 89-instance configurations sequentially.
    for cfg_name, head_name, tail_name in RESUME_TAIL_CONFIGS:
        head_dir = std_dir / head_name
        tail_dir = std_dir / tail_name
        if _is_complete(head_dir) or _is_complete(tail_dir):
            print(f"[SKIP] {head_name} (+ {tail_name}) already completed cleanly.", flush=True)
            continue
        done_names: set[str] = set()
        head_csv = head_dir / "results.csv"
        if head_csv.exists():
            with head_csv.open(newline="", encoding="utf-8") as f:
                done_names = {row["instance"] for row in csv.DictReader(f)}
        rem_paths = [p for p in instance_paths if json.loads(p.read_text(encoding="utf-8"))["name"] not in done_names]
        if rem_paths:
            print(f"=== Resuming {cfg_name} -> {tail_name} ({len(rem_paths)} instances remaining, timeout={args.timeout}s) ===", flush=True)
            failures = run_matrix(
                rem_paths,
                [all_cfgs[cfg_name]],
                tail_dir,
                repeats=1,
                timeout_sec=args.timeout,
                seed=args.seed,
                threads=args.threads,
            )
            print(f"=== Finished {tail_name}: failures={failures} ===", flush=True)
            if failures:
                raise RuntimeError(f"Configuration {tail_name} recorded {failures} ERROR runs")

    for cfg_name, dir_name in NEW_CONFIG_RUNS:
        out_dir = std_dir / dir_name
        if _is_complete(out_dir):
            print(f"[SKIP] {dir_name} already completed cleanly.", flush=True)
            continue
        print(f"=== Running {cfg_name} -> {dir_name} ({len(instance_paths)} instances, timeout={args.timeout}s) ===", flush=True)
        failures = run_matrix(
            instance_paths,
            [all_cfgs[cfg_name]],
            out_dir,
            repeats=1,
            timeout_sec=args.timeout,
            seed=args.seed,
            threads=args.threads,
        )
        print(f"=== Finished {dir_name}: failures={failures} ===", flush=True)
        if failures:
            raise RuntimeError(f"Configuration {dir_name} recorded {failures} ERROR runs")

    # 2. Patch killed UNKNOWN baseline instances sequentially.
    for cfg_name in PATCH_BASELINES:
        patch_dir = patch_root / cfg_name
        if _is_complete(patch_dir):
            print(f"[SKIP] patch {cfg_name} already completed cleanly.", flush=True)
            continue
        targets = _find_killed_unknown_instances(std_dir / cfg_name)
        if not targets:
            print(f"[SKIP] {cfg_name} has 0 killed UNKNOWN runs to patch.", flush=True)
            continue
        target_paths = [by_name[name] for name in targets]
        print(f"=== Patching {cfg_name} on {len(target_paths)} killed instances (timeout={args.timeout}s) ===", flush=True)
        failures = run_matrix(
            target_paths,
            [all_cfgs[cfg_name]],
            patch_dir,
            repeats=1,
            timeout_sec=args.timeout,
            seed=args.seed,
            threads=args.threads,
        )
        print(f"=== Finished patch {cfg_name}: failures={failures} ===", flush=True)
        if failures:
            raise RuntimeError(f"Patch {cfg_name} recorded {failures} ERROR runs")

    # 3. Merge main (11 x 89 = 979) and ablation (7 x 89 = 623) CSVs and summarize.
    main_csv = results_root / "std-all-60s" / "results.csv"
    n_main = _write_merged_csv(MAIN_CONFIG_SOURCES, patch_root, results_root, main_csv, instance_order)
    main_sum_dir = results_root / "std-all-60s" / args.summary_tag
    if not main_sum_dir.exists():
        _, main_conflicts = summarize(main_csv, main_sum_dir)
    else:
        main_conflicts = []
    print(f"Merged std-all-60s: {n_main} rows, conflicts={len(main_conflicts)}", flush=True)

    abl_csv = results_root / "std-ablation-60s" / "results.csv"
    n_abl = _write_merged_csv(ABLATION_CONFIG_SOURCES, patch_root, results_root, abl_csv, instance_order)
    abl_sum_dir = results_root / "std-ablation-60s" / args.summary_tag
    if not abl_sum_dir.exists():
        _, abl_conflicts = summarize(abl_csv, abl_sum_dir)
    else:
        abl_conflicts = []
    print(f"Merged std-ablation-60s: {n_abl} rows, conflicts={len(abl_conflicts)}", flush=True)

    if main_conflicts or abl_conflicts:
        print("CONFLICTS DETECTED!", main_conflicts, abl_conflicts, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
