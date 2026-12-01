"""Generate SALBP-3PM report figures using cnsplots from the 89-instance standard benchmark."""

from __future__ import annotations

import argparse
from pathlib import Path

import cnsplots as cns
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from pysat.solvers import Solver

import _bootstrap  # noqa: F401
from salbpm.contracts import load_problem
from salbpm.sat import Instance, build_core_feasibility_cnf, decode_solution, solve_iterative_sat_pb
from salbpm.validation import validate_schedule

PILOT_FILES = [
    ("03_easy_mertens_c7_m5.json", "mertens_c7_m5"),
    ("15_easy_jackson_c9_m6.json", "jackson_c9_m6"),
    ("24_easy_mitchell_c15_m8.json", "mitchell_c15_m8"),
    ("51_hard_sawyer_c27_m13.json", "sawyer_c27_m13"),
    ("44_hard_buxey_c30_m12.json", "buxey_c30_m12"),
    ("65_hard_warnecke_c56_m29.json", "warnecke_c56_m29"),
]


def _save(output_dir: Path, stem: str) -> None:
    plt.tight_layout()
    plt.rcParams["pdf.fonttype"] = 3
    for ext in ("pdf", "png"):
        cns.savefig(str(output_dir / f"{stem}.{ext}"), dpi=220)
    plt.close()


def plot_worked_example(output_dir: Path) -> None:
    fixture_path = _bootstrap.ROOT / "instances" / "verification" / "01_plan_opt10.json"
    problem = load_problem(fixture_path)
    witness = {"station": [1, 2, 2, 3], "start_time": [0, 0, 2, 2]}
    report = validate_schedule(problem, witness, objective=10)
    if not report.valid:
        raise ValueError(f"Invalid worked-example witness: {report.errors}")

    cns.figure(240, 155)
    ax = plt.gca()
    palette = ["#2b5c8f", "#388e3c", "#d95f02", "#7570b3"]
    for idx in range(problem.n):
        st = witness["station"][idx]
        b = witness["start_time"][idx]
        d = problem.durations[idx]
        w = problem.weights[idx]
        ax.barh(st, d, left=b, height=0.58, color=palette[idx], edgecolor="black", linewidth=0.8)
        ax.text(
            b + d / 2.0,
            st,
            f"T{idx + 1} (w={w})",
            ha="center",
            va="center",
            color="white",
            fontweight="bold",
            fontsize=8,
        )
    ax.set_xlim(0, problem.c)
    ax.set_ylim(0.4, problem.m + 0.6)
    ax.set_xticks(range(0, problem.c + 1))
    ax.set_yticks([1, 2, 3])
    ax.set_yticklabels(["Station 1", "Station 2", "Station 3"])
    ax.set_xlabel(r"Intra-cycle time $\tau$")
    ax.set_ylabel("Workstation")
    ax.set_title("Illustrative SALBP-3PM schedule (n=4, m=3, c=5)", fontweight="bold")
    ax.grid(axis="x", linestyle=":", alpha=0.5)
    _save(output_dir, "schedule")

    cns.figure(240, 155)
    ax = plt.gca()
    x_step = list(range(problem.c + 1))
    y_step = list(report.power_profile) + [report.power_profile[-1]]
    ax.fill_between(x_step, y_step, step="post", color="#8ecae6", alpha=0.45)
    ax.step(x_step, y_step, where="post", color="#126782", linewidth=2.0, label=r"Aggregate $W(\tau)$")
    ax.axhline(
        report.peak_power,
        color="#d95f02",
        linestyle="--",
        linewidth=1.5,
        label=f"Optimal peak $P^* = LB = {report.peak_power}$",
    )
    ax.set_xlim(0, problem.c)
    ax.set_ylim(0, 12.5)
    ax.set_xticks(range(0, problem.c + 1))
    ax.set_yticks(range(0, 13, 2))
    ax.set_xlabel(r"Intra-cycle time $\tau$")
    ax.set_ylabel(r"Power demand $W(\tau)$")
    ax.set_title("Cumulative power profile (Peak = 10)", fontweight="bold")
    ax.grid(linestyle=":", alpha=0.5)
    ax.legend(loc="lower right", frameon=True)
    _save(output_dir, "power_profile")


def plot_amo_comparison(output_dir: Path) -> None:
    encodings = [
        ("pairwise", "Pairwise", "#d95f02", "s", "-"),
        ("bitwise", "Bitwise (Binary)", "#2b5c8f", "^", "-"),
        ("ladder", "Ladder", "#7570b3", "D", "--"),
        ("seqcounter", "SeqCounter", "#1b9e77", "o", "-"),
    ]
    labels = []
    exo_counts = {key: [] for key, *_ in encodings}
    aux_counts = {key: [] for key, *_ in encodings}

    std_dir = _bootstrap.ROOT / "instances" / "salbp3pm_std"
    for fname, label in PILOT_FILES:
        p = load_problem(std_dir / fname)
        inst = Instance(
            n=p.n,
            m=p.m,
            c=p.c,
            durations=list(p.durations),
            weights=list(p.weights),
            precedences=list(p.precedences),
            name=p.name,
        )
        labels.append(label)
        for key, *_ in encodings:
            _, vm = build_core_feasibility_cnf(inst, amo_encoding=key)
            exo_counts[key].append(vm.component_clauses["assign"])
            aux_counts[key].append(vm.num_aux_card_vars)

    x = np.arange(len(labels))

    cns.figure(265, 180)
    ax = plt.gca()
    for key, name, color, marker, ls in encodings:
        ax.plot(x, exo_counts[key], color=color, marker=marker, linestyle=ls, linewidth=1.8, markersize=5, label=name)
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=18, ha="right", fontsize=7.0)
    ax.set_xlabel("Standard benchmark instance (increasing graph & cycle scale)")
    ax.set_ylabel("EXO clauses (log scale)")
    ax.set_title("EXO assignment clauses by AMO encoding", fontweight="bold")
    ax.grid(axis="y", linestyle=":", alpha=0.5)
    ax.legend(loc="upper left", frameon=True, fontsize=7.0)
    _save(output_dir, "amo_clauses")

    cns.figure(265, 180)
    ax = plt.gca()
    for key, name, color, marker, ls in encodings:
        if key == "pairwise":
            continue
        ax.plot(x, aux_counts[key], color=color, marker=marker, linestyle=ls, linewidth=1.8, markersize=5, label=name)
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels(labels, rotation=18, ha="right", fontsize=7.0)
    ax.set_xlabel("Standard benchmark instance (increasing graph & cycle scale)")
    ax.set_ylabel("Auxiliary AMO variables (log scale)")
    ax.set_title("Auxiliary AMO variables (Pairwise = 0)", fontweight="bold")
    ax.grid(axis="y", linestyle=":", alpha=0.5)
    ax.legend(loc="upper left", frameon=True, fontsize=7.0)
    _save(output_dir, "amo_aux_vars")


def plot_sat_maxsat_cactus(output_dir: Path) -> None:
    main_csv = _bootstrap.ROOT / "results" / "std-all-60s" / "results.csv"
    abl_csv = _bootstrap.ROOT / "results" / "std-ablation-60s" / "results.csv"
    if not main_csv.exists() or not abl_csv.exists():
        return
    df = pd.concat([pd.read_csv(main_csv), pd.read_csv(abl_csv)], ignore_index=True)
    df = df.drop_duplicates(subset=["config", "instance"])

    cfg_specs = [
        ("sat_order_non_inc", "Order-SAT (Non-Inc)", "#c51b7d", "*", "-"),
        ("sat_order_no_win", "Order-SAT (No-Win)", "#2b5c8f", "s", "-."),
        ("sat_order_inc", "Compact Order-SAT (Inc)", "#1b9e77", "o", "-"),
        ("maxsat_bin_compact", "Compact Binary MaxSAT", "#d95f02", "^", "-"),
        ("sat_iter_pb_seq", "Direct Iterative PB SAT", "#7570b3", "D", "--"),
        ("maxsat_bin_direct", "Direct Binary MaxSAT", "#66a61e", "P", "--"),
        ("maxsat_unary_seq", "Direct Unary MaxSAT (Seq)", "#a6761d", "v", ":"),
    ]
    cns.figure(290, 210)
    ax = plt.gca()
    max_solved = 30
    for cfg, label, color, marker, ls in cfg_specs:
        times = sorted(
            max(0.005, float(t))
            for t in df[(df["config"] == cfg) & (df["status"] == "OPTIMAL")]["total_time_sec"].dropna().tolist()
        )
        if not times:
            continue
        max_solved = max(max_solved, len(times))
        xs = list(range(1, len(times) + 1))
        ax.plot(
            xs,
            times,
            color=color,
            marker=marker,
            linestyle=ls,
            linewidth=1.55,
            markersize=3.8 if marker != "*" else 5.2,
            markevery=3,
            label=f"{label} ({len(times)})",
        )
    ax.set_yscale("log")
    ax.set_xlim(0.5, max_solved + 2)
    ax.set_ylim(0.002, 85.0)
    ax.set_xlabel("Solved standard instances (proved OPTIMAL)")
    ax.set_ylabel("In-process solving time (s, log scale)")
    ax.set_title("SAT and MaxSAT variants across 89 instances (60s limit)", fontweight="bold")
    ax.grid(which="both", linestyle=":", alpha=0.45)
    ax.legend(loc="lower right", frameon=True, fontsize=5.8, ncol=1)
    _save(output_dir, "sat_maxsat_cactus")


def plot_std_outcomes_and_cactus(output_dir: Path) -> None:
    csv_path = _bootstrap.ROOT / "results" / "std-all-60s" / "results.csv"
    if not csv_path.exists():
        return
    df = pd.read_csv(csv_path)
    label_map = {
        "cplex_cp": "IBM CPLEX CP",
        "cp_sat": "OR-Tools CP-SAT",
        "sat_order_non_inc": "Order-SAT (Non-Inc)",
        "sat_order_inc": "Compact Order-SAT (Inc)",
        "maxsat_bin_compact": "Compact Binary MaxSAT",
        "sat_iter_pb_seq": "Iterative PB SAT",
        "maxsat_bin_direct": "Direct Binary MaxSAT",
        "gurobi_mip": "Gurobi MIP",
        "maxsat_unary_seq": "Direct Unary MaxSAT",
        "cplex_mip": "IBM CPLEX MIP",
    }
    order_keys = [
        "cplex_mip",
        "gurobi_mip",
        "maxsat_unary_seq",
        "maxsat_bin_direct",
        "sat_iter_pb_seq",
        "maxsat_bin_compact",
        "sat_order_inc",
        "cp_sat",
        "sat_order_non_inc",
        "cplex_cp",
    ]
    labels = [label_map[k] for k in order_keys]
    opt_c, feas_c, to_c = [], [], []
    for k in order_keys:
        sub = df[df["config"] == k]
        opt_c.append(int((sub["status"] == "OPTIMAL").sum()))
        feas_c.append(int((sub["status"] == "FEASIBLE").sum()))
        to_c.append(int((~sub["status"].isin(["OPTIMAL", "FEASIBLE"])).sum()))

    cns.figure(280, 220)
    ax = plt.gca()
    y = np.arange(len(labels))
    left_feas = np.array(opt_c)
    left_to = left_feas + np.array(feas_c)
    ax.barh(y, opt_c, height=0.64, color="#1b9e77", edgecolor="black", linewidth=0.55, label="OPTIMAL")
    ax.barh(y, feas_c, left=left_feas, height=0.64, color="#6baed6", edgecolor="black", linewidth=0.55, label="FEASIBLE")
    ax.barh(y, to_c, left=left_to, height=0.64, color="#fdae6b", edgecolor="black", linewidth=0.55, label="UNKNOWN")
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=6.6)
    ax.set_xlim(0, 89)
    ax.set_ylim(-0.6, len(labels) + 1.25)
    ax.set_xticks([0, 15, 30, 45, 60, 75, 89])
    ax.set_xlabel("Number of standard instances (89 total)")
    ax.set_title("All-solver outcomes across 89 instances (60s limit)", fontweight="bold")
    ax.grid(axis="x", linestyle=":", alpha=0.5)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.0), ncol=3, frameon=True, fontsize=6.2, handlelength=1.2, columnspacing=1.0)
    _save(output_dir, "std_status_counts")

    cns.figure(285, 220)
    ax = plt.gca()
    styles = {
        "cplex_cp": ("#2b5c8f", "s", "-"),
        "cp_sat": ("#1b9e77", "o", "-"),
        "sat_order_non_inc": ("#810f7c", "h", "-"),
        "sat_order_inc": ("#c51b7d", "*", "-"),
        "maxsat_bin_compact": ("#d95f02", "^", "-"),
        "sat_iter_pb_seq": ("#7570b3", "D", "--"),
        "maxsat_bin_direct": ("#66a61e", "P", "--"),
        "gurobi_mip": ("#e7298a", "X", "-."),
        "maxsat_unary_seq": ("#a6761d", "v", ":"),
        "cplex_mip": ("#666666", "<", "-."),
    }
    max_solved = 30
    for k in reversed(order_keys):
        times = sorted(
            max(0.005, float(t))
            for t in df[(df["config"] == k) & (df["status"] == "OPTIMAL")]["total_time_sec"].dropna().tolist()
        )
        if not times:
            continue
        max_solved = max(max_solved, len(times))
        color, marker, ls = styles[k]
        xs = list(range(1, len(times) + 1))
        ax.plot(
            xs,
            times,
            color=color,
            marker=marker,
            linestyle=ls,
            linewidth=1.45,
            markersize=3.6 if marker != "*" else 5.0,
            markevery=3,
            label=f"{label_map[k]} ({len(times)})",
        )
    ax.set_yscale("log")
    ax.set_xlim(0.5, max_solved + 2)
    ax.set_ylim(0.0005, 90.0)
    ax.set_xlabel("Solved standard instances (proved OPTIMAL)")
    ax.set_ylabel("In-process solving time (s, log scale)")
    ax.set_title("89-instance solved cactus plot (60s limit)", fontweight="bold")
    ax.grid(which="both", linestyle=":", alpha=0.45)
    ax.legend(loc="lower right", frameon=True, fontsize=5.1, ncol=2, columnspacing=0.8)
    _save(output_dir, "std_cactus")


def plot_peak_shaving_case_study(output_dir: Path) -> None:
    prob_path = _bootstrap.ROOT / "instances" / "salbp3pm_std" / "22_easy_mitchell_c14_m8.json"
    p = load_problem(prob_path)
    inst = Instance(
        n=p.n,
        m=p.m,
        c=p.c,
        durations=list(p.durations),
        weights=list(p.weights),
        precedences=list(p.precedences),
        name=p.name,
    )

    cnf, vm = build_core_feasibility_cnf(inst, amo_encoding="seqcounter")
    with Solver(name="cadical153", bootstrap_with=cnf.clauses) as solver:
        if not solver.solve():
            raise RuntimeError("mitchell_c14_m8 feasibility core unexpectedly UNSAT")
        init_sol = decode_solution(inst, solver.get_model(), vm)

    opt_res = solve_iterative_sat_pb(inst, timeout_sec=30.0)
    if opt_res.status != "OPTIMAL" or opt_res.solution is None:
        raise RuntimeError(f"Expected OPTIMAL on mitchell_c14_m8, got {opt_res.status}")

    init_prof = init_sol.power_profile
    opt_prof = opt_res.solution.power_profile
    init_peak = init_sol.peak_power
    opt_peak = opt_res.objective
    lb = opt_res.lower_bound
    reduction_pct = (init_peak - opt_peak) / init_peak * 100.0

    x_step = list(range(p.c + 1))
    y_init = list(init_prof) + [init_prof[-1]]
    y_opt = list(opt_prof) + [opt_prof[-1]]

    y_min = min(min(init_prof), min(opt_prof), lb) - 22
    y_max = max(init_peak, opt_peak) + 12

    cns.figure(265, 185)
    ax = plt.gca()
    ax.fill_between(
        x_step,
        np.minimum(y_init, opt_peak),
        y_init,
        step="post",
        color="#d95f02",
        alpha=0.22,
        label="Shaved peak demand",
    )
    ax.step(x_step, y_init, where="post", color="#d95f02", linestyle="--", linewidth=1.6, label=f"Initial feasible (Peak = {init_peak})")
    ax.step(x_step, y_opt, where="post", color="#1b9e77", linestyle="-", linewidth=2.0, label=f"Optimal schedule (Peak = {opt_peak})")
    ax.axhline(lb, color="#4d4d4d", linestyle=":", linewidth=1.3, label=f"Analytical LB = {lb}")
    ax.set_xlim(0, p.c)
    ax.set_ylim(y_min, y_max)
    ax.set_xticks(range(0, p.c + 1, 2))
    ax.set_xlabel(r"Intra-cycle time $\tau$")
    ax.set_ylabel(r"Power demand $W(\tau)$")
    ax.set_title(f"Peak shaving on standard mitchell_c14_m8 (-{reduction_pct:.1f}%)", fontweight="bold")
    ax.grid(linestyle=":", alpha=0.5)
    ax.legend(loc="lower right", frameon=True, fontsize=6.4)
    _save(output_dir, "peak_shaving_profile")

    history = opt_res.metadata.get("history", [])
    sat_iters = [h["iter"] for h in history if h["result"] == "SAT"]
    sat_peaks = [h["peak"] for h in history if h["result"] == "SAT"]
    unsat_entry = next((h for h in history if "UNSAT" in h["result"]), None)

    cns.figure(265, 185)
    ax = plt.gca()
    ax.plot(sat_iters, sat_peaks, color="#2b5c8f", marker="o", linewidth=1.8, markersize=4.8, label="Best feasible peak (SAT)")
    if unsat_entry is not None:
        ax.scatter(
            [unsat_entry["iter"]],
            [unsat_entry["bound"]],
            color="#d95f02",
            marker="X",
            s=58,
            zorder=5,
            label=f"UNSAT at K = {unsat_entry['bound']} (proves $P^* = {opt_peak}$)",
        )
    ax.axhline(lb, color="#4d4d4d", linestyle=":", linewidth=1.3, label=f"Analytical LB = {lb}")
    ax.set_xlim(0.5, len(history) + 0.6)
    ax.set_ylim(lb - 8, init_peak + 8)
    ax.set_xticks(range(1, len(history) + 1))
    ax.set_xlabel("Iterative PB SAT iteration")
    ax.set_ylabel("Power peak bound")
    ax.set_title("Iterative PB SAT convergence (mitchell_c14_m8)", fontweight="bold")
    ax.grid(linestyle=":", alpha=0.5)
    ax.legend(loc="upper right", frameon=True, fontsize=6.4)
    _save(output_dir, "peak_shaving_convergence")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=_bootstrap.ROOT / "report" / "figures")
    args = parser.parse_args()
    output_dir = args.output.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    plot_worked_example(output_dir)
    plot_amo_comparison(output_dir)
    plot_sat_maxsat_cactus(output_dir)
    plot_std_outcomes_and_cactus(output_dir)
    plot_peak_shaving_case_study(output_dir)
    print(f"Generated report figures (.pdf and .png) in {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
