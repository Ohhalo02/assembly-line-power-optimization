"""Generate SALBP-3PM report figures using cnsplots."""
import argparse
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import cnsplots as cns
from pysat.solvers import Solver
import _bootstrap
from salbpm.contracts import load_problem
from salbpm.sat import Instance, build_core_feasibility_cnf, decode_solution, solve_iterative_sat_pb
from salbpm.validation import validate_schedule


PILOT_ORDER = [
    ("mertens_c7_m5", "mertens\n(7,5,7)"),
    ("jackson_c9_m6", "jackson\n(11,6,9)"),
    ("mitchell_c15_m8", "mitchell\n(21,8,15)"),
    ("sawyer_c27_m13", "sawyer\n(30,13,27)"),
    ("buxey_c30_m12", "buxey\n(29,12,30)"),
    ("warnecke_c56_m29", "warnecke\n(58,29,56)"),
]

PILOT_WALL_TIMES = {
    "OR-Tools CP-SAT": [1.8917, 2.0577, 2.2462],
    "CPLEX CP": [1.9533, 1.9535, 4.6759],
    "Iterative PB SAT": [0.6685, 0.7998, 6.0914],
    "MaxSAT (Pairwise)": [1.4480, 1.6912],
    "MaxSAT (Sequential)": [1.4521, 1.7184],
    "Gurobi MIP": [1.9950, 2.0074],
    "CPLEX MIP": [2.0750, 2.1944],
}


def _save(output_dir: Path, stem: str) -> None:
    plt.tight_layout()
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
        ax.text(b + d / 2.0, st, f"T{idx + 1} (w={w})", ha="center", va="center",
                color="white", fontweight="bold", fontsize=8)
    ax.set_xlim(0, problem.c)
    ax.set_ylim(0.4, problem.m + 0.6)
    ax.set_xticks(range(0, problem.c + 1))
    ax.set_yticks([1, 2, 3])
    ax.set_yticklabels(["Station 1", "Station 2", "Station 3"])
    ax.set_xlabel(r"Intra-cycle time $\tau$")
    ax.set_ylabel("Workstation")
    ax.set_title("Worked example schedule (01_plan_opt10)", fontweight="bold")
    ax.grid(axis="x", linestyle=":", alpha=0.5)
    _save(output_dir, "schedule")

    cns.figure(240, 155)
    ax = plt.gca()
    x_step = list(range(problem.c + 1))
    y_step = list(report.power_profile) + [report.power_profile[-1]]
    ax.fill_between(x_step, y_step, step="post", color="#8ecae6", alpha=0.45)
    ax.step(x_step, y_step, where="post", color="#126782", linewidth=2.0, label=r"Aggregate $W(\tau)$")
    ax.axhline(report.peak_power, color="#d95f02", linestyle="--", linewidth=1.5,
               label=f"Optimal peak $P^* = LB = {report.peak_power}$")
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

    for stem, label in PILOT_ORDER:
        p = load_problem(_bootstrap.ROOT / "instances" / "pilot" / f"{stem}.json")
        inst = Instance(n=p.n, m=p.m, c=p.c, durations=list(p.durations),
                        weights=list(p.weights), precedences=list(p.precedences), name=p.name)
        labels.append(label)
        for key, *_ in encodings:
            _, vm = build_core_feasibility_cnf(inst, amo_encoding=key)
            exo_counts[key].append(vm.component_clauses["assign"])
            aux_counts[key].append(vm.num_aux_card_vars)

    x = np.arange(len(labels))
    short_labels = [lbl.split("\n")[0] for lbl in labels]

    cns.figure(265, 180)
    ax = plt.gca()
    for key, name, color, marker, ls in encodings:
        ax.plot(x, exo_counts[key], color=color, marker=marker, linestyle=ls,
                linewidth=1.8, markersize=5, label=name)
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels(short_labels, rotation=15, ha="right")
    ax.set_xlabel("Pilot instance (increasing $(n, m, c)$)")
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
        ax.plot(x, aux_counts[key], color=color, marker=marker, linestyle=ls,
                linewidth=1.8, markersize=5, label=name)
    ax.set_yscale("log")
    ax.set_xticks(x)
    ax.set_xticklabels(short_labels, rotation=15, ha="right")
    ax.set_xlabel("Pilot instance (increasing $(n, m, c)$)")
    ax.set_ylabel("Auxiliary AMO variables (log scale)")
    ax.set_title("Auxiliary AMO variables (Pairwise = 0)", fontweight="bold")
    ax.grid(axis="y", linestyle=":", alpha=0.5)
    ax.legend(loc="upper left", frameon=True, fontsize=7.0)
    _save(output_dir, "amo_aux_vars")


def plot_peak_shaving_case_study(output_dir: Path) -> None:
    prob_path = _bootstrap.ROOT / "instances" / "main" / "mitchell_c14_m8.json"
    p = load_problem(prob_path)
    inst = Instance(n=p.n, m=p.m, c=p.c, durations=list(p.durations),
                    weights=list(p.weights), precedences=list(p.precedences), name=p.name)

    cnf, vm = build_core_feasibility_cnf(inst, amo_encoding="seqcounter")
    with Solver(name="cadical153", bootstrap_with=cnf.clauses) as solver:
        if not solver.solve():
            raise RuntimeError("mitchell_c14_m8 feasibility core unexpectedly UNSAT")
        init_sol = decode_solution(inst, solver.get_model(), vm)

    opt_res = solve_iterative_sat_pb(inst, timeout_sec=20.0)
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
    ax.step(x_step, y_init, where="post", color="#d95f02", linestyle="--",
            linewidth=1.6, label=f"Initial feasible (Peak = {init_peak})")
    ax.step(x_step, y_opt, where="post", color="#1b9e77", linestyle="-",
            linewidth=2.0, label=f"Optimal schedule (Peak = {opt_peak})")
    ax.axhline(lb, color="#4d4d4d", linestyle=":", linewidth=1.3, label=f"Analytical LB = {lb}")
    ax.set_xlim(0, p.c)
    ax.set_ylim(150, 310)
    ax.set_xticks(range(0, p.c + 1, 2))
    ax.set_xlabel(r"Intra-cycle time $\tau$")
    ax.set_ylabel(r"Power demand $W(\tau)$")
    ax.set_title(f"Peak shaving on mitchell_c14_m8 (-{reduction_pct:.1f}%)", fontweight="bold")
    ax.grid(linestyle=":", alpha=0.5)
    ax.legend(loc="lower left", frameon=True, fontsize=6.6)
    _save(output_dir, "peak_shaving_profile")

    history = opt_res.metadata.get("history", [])
    sat_iters = [h["iter"] for h in history if h["result"] == "SAT"]
    sat_peaks = [h["peak"] for h in history if h["result"] == "SAT"]
    unsat_entry = next((h for h in history if "UNSAT" in h["result"]), None)

    cns.figure(265, 185)
    ax = plt.gca()
    ax.plot(sat_iters, sat_peaks, color="#2b5c8f", marker="o", linewidth=1.8,
            markersize=4.8, label="Best feasible peak (SAT)")
    if unsat_entry is not None:
        ax.scatter([unsat_entry["iter"]], [unsat_entry["bound"]], color="#d95f02",
                   marker="X", s=58, zorder=5,
                   label=f"UNSAT at K = {unsat_entry['bound']} (proves $P^* = {opt_peak}$)")
    ax.axhline(lb, color="#4d4d4d", linestyle=":", linewidth=1.3, label=f"Analytical LB = {lb}")
    ax.set_xlim(0.5, len(history) + 0.6)
    ax.set_ylim(225, 286)
    ax.set_xticks(range(1, len(history) + 1, 2))
    ax.set_xlabel("Iterative PB SAT iteration")
    ax.set_ylabel("Power peak bound")
    ax.set_title("Iterative PB SAT convergence (mitchell_c14_m8)", fontweight="bold")
    ax.grid(linestyle=":", alpha=0.5)
    ax.legend(loc="upper right", frameon=True, fontsize=6.6)
    _save(output_dir, "peak_shaving_convergence")


def plot_pilot_outcomes_and_cactus(output_dir: Path) -> None:
    order = [
        "CPLEX MIP",
        "Gurobi MIP",
        "MaxSAT (Pairwise)",
        "MaxSAT (Sequential)",
        "Iterative PB SAT",
        "CPLEX CP",
        "OR-Tools CP-SAT",
    ]
    opt_counts = [len(PILOT_WALL_TIMES[k]) for k in order]
    to_counts = [6 - c for c in opt_counts]

    cns.figure(250, 175)
    ax = plt.gca()
    y = np.arange(len(order))
    ax.barh(y, opt_counts, height=0.6, color="#1f77b4", edgecolor="black", linewidth=0.6, label="OPTIMAL")
    ax.barh(y, to_counts, left=opt_counts, height=0.6, color="#ffbb78", edgecolor="black",
            linewidth=0.6, label="TIMEOUT (>30s)")
    ax.set_yticks(y)
    ax.set_yticklabels(order)
    ax.set_xlim(0, 6)
    ax.set_xticks(range(0, 7))
    ax.set_xlabel("Number of pilot instances")
    ax.set_title("Pilot benchmark outcomes (6 instances)", fontweight="bold")
    ax.grid(axis="x", linestyle=":", alpha=0.5)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 0.98), ncol=2, frameon=True)
    _save(output_dir, "status_counts")

    cns.figure(250, 175)
    ax = plt.gca()
    styles = {
        "OR-Tools CP-SAT": ("#1b9e77", "o", "-"),
        "CPLEX CP": ("#2b5c8f", "s", "-"),
        "Iterative PB SAT": ("#d95f02", "^", "-"),
        "MaxSAT (Pairwise)": ("#7570b3", "D", "--"),
        "MaxSAT (Sequential)": ("#e7298a", "v", ":"),
        "Gurobi MIP": ("#66a61e", "P", "--"),
        "CPLEX MIP": ("#a6761d", "X", "-."),
    }
    for name, times in PILOT_WALL_TIMES.items():
        color, marker, ls = styles[name]
        xs = list(range(1, len(times) + 1))
        ax.plot(xs, sorted(times), color=color, marker=marker, linestyle=ls,
                linewidth=1.8, markersize=5, label=name)
    ax.set_xlim(0.8, 3.2)
    ax.set_ylim(0, 6.8)
    ax.set_xticks([1, 2, 3])
    ax.set_xlabel("Solved instances (proved OPTIMAL)")
    ax.set_ylabel("Subprocess wall time (s)")
    ax.set_title("Pilot benchmark cactus plot (30s deadline)", fontweight="bold")
    ax.grid(linestyle=":", alpha=0.5)
    ax.legend(loc="upper left", frameon=True, fontsize=7)
    _save(output_dir, "cactus")


def plot_main_24_outcomes_and_cactus(output_dir: Path) -> None:
    csv_path = _bootstrap.ROOT / "results" / "main-all-01" / "results.csv"
    if not csv_path.exists():
        return
    df = pd.read_csv(csv_path)
    label_map = {
        "cp_sat": "OR-Tools CP-SAT",
        "cplex_cp": "CPLEX CP",
        "sat_iter_pb_seq": "Iterative PB SAT",
        "maxsat_unary_pw": "MaxSAT (Pairwise)",
        "maxsat_unary_seq": "MaxSAT (Sequential)",
        "gurobi_mip": "Gurobi MIP",
        "cplex_mip": "CPLEX MIP",
    }
    order_keys = [
        "cplex_mip",
        "gurobi_mip",
        "maxsat_unary_seq",
        "maxsat_unary_pw",
        "sat_iter_pb_seq",
        "cplex_cp",
        "cp_sat",
    ]
    labels = [label_map[k] for k in order_keys]
    opt_c, feas_c, to_c, lic_c = [], [], [], []
    for k in order_keys:
        sub = df[df["config"] == k]
        opt_c.append(int((sub["status"] == "OPTIMAL").sum()))
        feas_c.append(int((sub["status"] == "FEASIBLE").sum()))
        to_c.append(int((sub["status"] == "UNKNOWN").sum()))
        lic_c.append(int((sub["status"] == "ERROR").sum()))

    cns.figure(265, 185)
    ax = plt.gca()
    y = np.arange(len(labels))
    left_feas = np.array(opt_c)
    left_to = left_feas + np.array(feas_c)
    left_lic = left_to + np.array(to_c)
    ax.barh(y, opt_c, height=0.6, color="#1b9e77", edgecolor="black", linewidth=0.6, label="OPTIMAL")
    ax.barh(y, feas_c, left=left_feas, height=0.6, color="#6baed6", edgecolor="black", linewidth=0.6, label="FEASIBLE")
    ax.barh(y, to_c, left=left_to, height=0.6, color="#fdae6b", edgecolor="black", linewidth=0.6, label="TIMEOUT")
    ax.barh(y, lic_c, left=left_lic, height=0.6, color="#bdbdbd", edgecolor="black", linewidth=0.6, label="LIC. LIMIT")
    ax.set_yticks(y)
    ax.set_yticklabels(labels)
    ax.set_xlim(0, 24)
    ax.set_ylim(-0.6, len(labels) + 0.9)
    ax.set_xticks(range(0, 25, 4))
    ax.set_xlabel("Number of main instances (24 total)")
    ax.set_title("Main 24-instance outcomes (30s deadline)", fontweight="bold")
    ax.grid(axis="x", linestyle=":", alpha=0.5)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.0), ncol=4, frameon=True, fontsize=6.0, handlelength=1.1, columnspacing=0.8)
    _save(output_dir, "main_status_counts")

    cns.figure(265, 185)
    ax = plt.gca()
    styles = {
        "cp_sat": ("#1b9e77", "o", "-"),
        "cplex_cp": ("#2b5c8f", "s", "-"),
        "sat_iter_pb_seq": ("#d95f02", "^", "-"),
        "maxsat_unary_pw": ("#7570b3", "D", "--"),
        "maxsat_unary_seq": ("#e7298a", "v", ":"),
        "gurobi_mip": ("#66a61e", "P", "--"),
        "cplex_mip": ("#a6761d", "X", "-."),
    }
    for k in reversed(order_keys):
        times = sorted(df[(df["config"] == k) & (df["status"] == "OPTIMAL")]["wall_time_sec"].tolist())
        if not times:
            continue
        color, marker, ls = styles[k]
        xs = list(range(1, len(times) + 1))
        ax.plot(xs, times, color=color, marker=marker, linestyle=ls,
                linewidth=1.7, markersize=4.5, label=label_map[k])
    ax.set_xlim(0.5, 14.6)
    ax.set_ylim(0, 30.0)
    ax.set_xticks(range(1, 15))
    ax.set_xlabel("Solved instances (proved OPTIMAL)")
    ax.set_ylabel("Subprocess wall time (s)")
    ax.set_title("Main 24-instance cactus plot (30s deadline)", fontweight="bold")
    ax.grid(linestyle=":", alpha=0.5)
    ax.legend(loc="upper left", frameon=True, fontsize=6.8)
    _save(output_dir, "main_cactus")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=_bootstrap.ROOT / "report" / "figures")
    args = parser.parse_args()
    output_dir = args.output.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    plot_worked_example(output_dir)
    plot_amo_comparison(output_dir)
    plot_pilot_outcomes_and_cactus(output_dir)
    plot_main_24_outcomes_and_cactus(output_dir)
    plot_peak_shaving_case_study(output_dir)
    print(f"Generated report figures (.pdf and .png) in {output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
