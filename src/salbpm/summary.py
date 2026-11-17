"""Aggregate raw CSV without treating timeout/error as an optimal solve."""
import csv
from collections import defaultdict
from pathlib import Path
from statistics import median
from .contracts import atomic_json


def summarize(csv_path, output):
    with Path(csv_path).open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if not rows:
        raise ValueError("empty results CSV")
    required = {"config", "instance", "instance_sha256", "status", "objective", "wall_time_sec", "valid", "result_path"}
    if not required <= rows[0].keys():
        raise ValueError(f"missing CSV columns: {required - rows[0].keys()}")
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    groups, by_instance = defaultdict(list), defaultdict(list)
    for row in rows:
        groups[row["config"]].append(row)
        by_instance[(row["instance"], row["instance_sha256"])].append(row)
    conflicts = []
    for (name, digest), runs in by_instance.items():
        optima = {int(r["objective"]) for r in runs if r["status"] == "OPTIMAL" and r["valid"] == "True"}
        feasible = [r for r in runs if r["status"] in {"OPTIMAL", "FEASIBLE"} and r["valid"] == "True"]
        infeasible = any(r["status"] == "INFEASIBLE" for r in runs)
        if len(optima) > 1 or (feasible and infeasible) or (optima and any(int(r["objective"]) < min(optima) for r in feasible)):
            conflicts.append(dict(instance=name, sha256=digest, optimal_objectives=sorted(optima),
                                  infeasible_claim=infeasible, runs=[r["result_path"] for r in runs]))
    summaries = []
    for config, runs in sorted(groups.items()):
        counts = {s: sum(r["status"] == s for r in runs) for s in ("OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "ERROR")}
        solved = [r for r in runs if r["status"] == "INFEASIBLE" or (r["status"] == "OPTIMAL" and r["valid"] == "True")]
        summaries.append(dict(config=config, runs=len(runs), **counts,
                              validated_schedules=sum(r["valid"] == "True" for r in runs),
                              median_wall_all_sec=median(float(r["wall_time_sec"]) for r in runs),
                              median_wall_proved_sec=median(float(r["wall_time_sec"]) for r in solved) if solved else ""))
    with (output / "summary.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(summaries[0]))
        writer.writeheader()
        writer.writerows(summaries)
    details = []
    for (name, digest), runs in sorted(by_instance.items()):
        for config in sorted({r["config"] for r in runs}):
            selected = [r for r in runs if r["config"] == config]
            valid = [r for r in selected if r["status"] in {"OPTIMAL", "FEASIBLE"} and r["valid"] == "True"]
            objectives = [int(r["objective"]) for r in valid]
            details.append(dict(instance=name, instance_sha256=digest, config=config, runs=len(selected),
                                optimal_runs=sum(r["status"] == "OPTIMAL" and r["valid"] == "True" for r in selected),
                                infeasible_runs=sum(r["status"] == "INFEASIBLE" for r in selected),
                                error_runs=sum(r["status"] == "ERROR" for r in selected),
                                best_valid_objective=min(objectives) if objectives else "",
                                median_wall_all_sec=median(float(r["wall_time_sec"]) for r in selected)))
    with (output / "by_instance.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(details[0]))
        writer.writeheader()
        writer.writerows(details)
    atomic_json(output / "conflicts.json", conflicts)
    return rows, conflicts


def plot_cactus(rows, output):
    """Optional plotting dependency; every point is a proved solve, including repeats."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    # Use cnsplots' public styling API when installed; runner needs neither library.
    style = "matplotlib"
    try:
        import cnsplots as cns
    except ImportError:
        pass
    else:
        cns.setup_matplotlib(title_fontsize=10, legend_fontsize=9)
        style = "cnsplots"
    fig, ax = plt.subplots(figsize=(7, 4))
    groups = defaultdict(list)
    for row in rows:
        groups[row["config"]]  # retain configurations with zero solved runs
        if row["status"] == "INFEASIBLE" or (row["status"] == "OPTIMAL" and row["valid"] == "True"):
            groups[row["config"]].append(float(row["wall_time_sec"]))
    for config, values in sorted(groups.items()):
        ax.plot(range(1, len(values) + 1), sorted(values), marker=".", label=config)
    ax.set(xlabel="Proved runs (repeats included)", ylabel="Whole-process wall time (s)")
    ax.legend()
    ax.grid(alpha=0.25)
    fig.tight_layout()
    for suffix in ("png", "pdf"):
        fig.savefig(Path(output) / f"cactus.{suffix}", dpi=200)
    plt.close(fig)
    atomic_json(Path(output) / "rendering.json", dict(style=style, matplotlib_version=matplotlib.__version__,
                                                     basis="proved runs; repeats included; whole-process wall time"))
