"""Sequential experiments with whole-process deadlines and raw artifacts."""
import csv
from datetime import datetime, timezone
import hashlib
import math
import os
from pathlib import Path
import platform
import re
import signal
import shutil
import subprocess
import sys
from time import monotonic
import uuid
from .contracts import Problem, atomic_json, integer, load_json, load_problem
from .validation import validate_schedule

STATUSES = {"OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN", "ERROR"}
CSV_FIELDS = ["run_id", "instance", "instance_sha256", "config", "repeat", "seed", "threads",
              "status", "stop_reason", "objective", "lower_bound", "upper_bound", "valid",
              "peak_power", "wall_time_sec", "build_time_sec", "solve_time_sec", "total_time_sec",
              "num_vars", "num_clauses", "iterations", "timed_out", "exit_code", "errors", "result_path"]


def positive_number(value, label):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or value <= 0:
        raise ValueError(f"{label} must be finite and positive")
    return value


def load_configs(path):
    data = load_json(path)
    configs = data["configs"]
    if not isinstance(configs, list) or not configs:
        raise ValueError("configs must be a nonempty list")
    names = set()
    for config in configs:
        name = config["name"]
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", name) or name in names:
            raise ValueError("config names must be unique and contain only letters, digits, _ or -")
        names.add(name)
        if not isinstance(config["callable"], str) or len(config["callable"].split(":")) != 2:
            raise ValueError("callable must be module:function")
        if config.get("adapter", "generic") not in {"tv1", "generic"}:
            raise ValueError("adapter must be tv1 or generic")
        if not isinstance(config.get("params", {}), dict):
            raise ValueError("params must be an object")
        if {"timeout_sec", "seed", "threads", "report_incumbent"} & config.get("params", {}).keys():
            raise ValueError("reserved runner options cannot appear in params")
    return configs


def audit_result(problem: Problem, result: dict) -> dict:
    """Reject malformed claims while retaining original solver claims in JSON."""
    result = dict(result)
    status = result.get("status")
    errors = []
    if not isinstance(status, str) or status not in STATUSES:
        errors.append(f"invalid solver status: {status!r}")
    solution = result.get("solution")
    objective = result.get("objective")
    report = None
    if solution is not None:
        report = validate_schedule(problem, solution, objective=objective)
        if not report.valid:
            errors.extend(report.errors)
        if status not in {"OPTIMAL", "FEASIBLE"}:
            errors.append(f"{status} cannot carry a solution; return FEASIBLE for a timeout with incumbent")
        if objective is None:
            errors.append("solution requires objective")
    elif status in {"OPTIMAL", "FEASIBLE"} or objective is not None:
        errors.append("feasible/optimal status and objective require a schedule")
    for label in ("lower_bound", "upper_bound"):
        bound = result.get(label)
        if bound is not None:
            try:
                integer(bound, label, 0)
                if label == "lower_bound" and report and report.peak_power is not None and bound > report.peak_power:
                    errors.append("lower_bound exceeds independently computed objective")
                if label == "upper_bound" and report and report.peak_power is not None and bound < report.peak_power:
                    errors.append("upper_bound is below independently computed objective")
            except ValueError as exc:
                errors.append(str(exc))
    for label in ("build_time_sec", "solve_time_sec", "total_time_sec"):
        val = result.get(label)
        if val is not None and (isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val < 0):
            errors.append(f"{label} must be finite and nonnegative")
    reason = str(result.get("stop_reason", "")).lower()
    if status in ("OPTIMAL", "INFEASIBLE") and ("timeout" in reason or "time_limit" in reason):
        errors.append("timeout does not prove optimality or infeasibility")
    # These optional fields are TV1's public MaxSAT result metadata. Checking
    # the reported cost needs no access to its encoding or optimization code.
    metadata = result.get("metadata", {})
    if status == "OPTIMAL" and report and isinstance(metadata, dict):
        for label in ("rc2_cost", "unary_sum"):
            if label in metadata:
                try:
                    integer(metadata[label], label, 0)
                    if metadata[label] != report.peak_power:
                        errors.append(f"{label} differs from independently recomputed peak")
                except ValueError as exc:
                    errors.append(str(exc))
    return dict(claimed_status=status, status="ERROR" if errors else status,
                stop_reason="validation_failed" if errors else result.get("stop_reason", "unspecified"),
                validation=report.to_dict() if report else None, audit_errors=errors, solver_result=result)


def _kill_process_group(process):
    try:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            process.kill()
    except ProcessLookupError:
        pass
    process.wait()


def run_one(problem: Problem, config: dict, run_dir: Path, *, timeout_sec=300.0, seed=2026, threads=1) -> dict:
    positive_number(timeout_sec, "timeout_sec")
    integer(seed, "seed", 0)
    integer(threads, "threads", 1)
    run_dir = Path(run_dir).resolve()
    run_dir.mkdir(parents=True, exist_ok=False)
    atomic_json(run_dir / "instance.json", problem.to_dict())
    solver_timeout = max(0.5, timeout_sec - 2.0) if timeout_sec > 5.0 else timeout_sec
    request = dict(instance_path=str(run_dir / "instance.json"), config=config, timeout_sec=solver_timeout,
                   seed=seed, threads=threads, output_path=str(run_dir / "solver-result.json"),
                   checkpoint_path=str(run_dir / "incumbent.json"))
    atomic_json(run_dir / "request.json", request)
    environment = os.environ.copy()
    source = str(Path(__file__).resolve().parents[1])
    environment["PYTHONPATH"] = source + os.pathsep + environment.get("PYTHONPATH", "")
    environment["PYTHONHASHSEED"] = str(seed % (2**32))
    for var in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        environment[var] = str(threads)
    began = monotonic()
    timed_out, exit_code = False, None
    try:
        with (run_dir / "stdout.log").open("wb") as out, (run_dir / "stderr.log").open("wb") as err:
            process = subprocess.Popen([sys.executable, "-m", "salbpm.worker", str(run_dir / "request.json")],
                                       stdout=out, stderr=err, env=environment, start_new_session=(os.name == "posix"))
            try:
                exit_code = process.wait(timeout=timeout_sec)
            except subprocess.TimeoutExpired:
                timed_out = True
                _kill_process_group(process)
                exit_code = process.returncode
            except BaseException:
                _kill_process_group(process)
                raise
        path = run_dir / "solver-result.json"
        checkpoint = run_dir / "incumbent.json"
        if timed_out:
            # Even a just-finished output cannot confer a proof after the deadline.
            result = load_json(path if path.exists() else checkpoint) if path.exists() or checkpoint.exists() else {}
            has_solution = result.get("solution") is not None
            result.update(status="FEASIBLE" if has_solution else "UNKNOWN", stop_reason="timeout")
            if not has_solution:
                result["objective"] = None
        elif exit_code != 0 or not path.exists():
            result = dict(status="ERROR", stop_reason="worker_failed", objective=None, solution=None)
        else:
            result = load_json(path)
        if not isinstance(result, dict):
            raise ValueError("solver result must be an object")
        audited = audit_result(problem, result)
    except (OSError, ValueError, TypeError) as exc:
        audited = audit_result(problem, dict(status="ERROR", stop_reason="runner_error", objective=None,
                                            solution=None, error=str(exc)))
    audited.update(wall_time_sec=monotonic() - began, timed_out=timed_out, exit_code=exit_code,
                   config=config, seed=seed, threads=threads, timeout_sec=timeout_sec,
                   instance=problem.name)
    atomic_json(run_dir / "result.json", audited)
    return audited


def _git(repository, *args):
    try:
        return subprocess.check_output(["git", "-C", str(repository), *args], text=True, stderr=subprocess.DEVNULL).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run_matrix(instance_paths, configs, output, *, repeats=3, timeout_sec=300.0, seed=2026, threads=1):
    integer(repeats, "repeats", 1)
    integer(seed, "seed", 0)
    integer(threads, "threads", 1)
    positive_number(timeout_sec, "timeout_sec")
    problems = [(Path(p).resolve(), load_problem(p)) for p in instance_paths]
    if not problems or len({p.name for _, p in problems}) != len(problems):
        raise ValueError("provide instances with unique names")
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    (output / "inputs").mkdir()
    input_hashes = {}
    for index, (path, problem) in enumerate(problems, 1):
        snapshot = output / "inputs" / f"{index:03d}.json"
        shutil.copyfile(path, snapshot)
        if load_problem(snapshot) != problem:
            raise ValueError(f"input changed while preparing experiment: {path}")
        input_hashes[path] = _sha(snapshot)
    repository = Path(__file__).resolve().parents[2]
    source_hashes = {str(p.relative_to(repository)): _sha(p) for folder in ("src", "scripts", "configs")
                     for p in sorted((repository / folder).rglob("*")) if p.is_file() and "__pycache__" not in p.parts}
    manifest = dict(created_utc=datetime.now(timezone.utc).isoformat(), python=sys.version,
                    python_executable=sys.executable, platform=platform.platform(), machine=platform.machine(),
                    git_commit=_git(repository, "rev-parse", "HEAD"), git_branch=_git(repository, "branch", "--show-current"),
                    git_status=_git(repository, "status", "--porcelain"), source_sha256=source_hashes,
                    configs=configs, repeats=repeats, seed=seed, threads=threads, timeout_sec=timeout_sec,
                    instances=[dict(path=str(p), snapshot=f"inputs/{index:03d}.json", name=i.name, sha256=input_hashes[p])
                               for index, (p, i) in enumerate(problems, 1)],
                    seed_note="TV1 adapter records seed; TV1 API exposes no solver seed/thread arguments.",
                    order="instance, configuration, repeat; sequential; same seed for every repeat")
    atomic_json(output / "manifest.json", manifest)
    failed, count = 0, 0
    with (output / "results.csv").open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for path, problem in problems:
            for config in configs:
                for repeat in range(1, repeats + 1):
                    count += 1
                    run_id = f"{count:05d}-{config['name']}-{uuid.uuid4().hex[:8]}"
                    result = run_one(problem, config, output / "runs" / run_id,
                                     timeout_sec=timeout_sec, seed=seed, threads=threads)
                    solver, report = result["solver_result"], result["validation"] or {}
                    row = {key: solver.get(key) for key in CSV_FIELDS}
                    row.update(run_id=run_id, instance=problem.name, instance_sha256=input_hashes[path],
                               config=config["name"], repeat=repeat, seed=seed, threads=threads,
                               status=result["status"], stop_reason=result["stop_reason"],
                               valid=report.get("valid"), peak_power=report.get("peak_power"),
                               wall_time_sec=result["wall_time_sec"], timed_out=result["timed_out"],
                               exit_code=result["exit_code"], errors="; ".join(result["audit_errors"]),
                               result_path=f"runs/{run_id}/result.json")
                    writer.writerow(row)
                    stream.flush()
                    failed += result["status"] == "ERROR"
                    print(f"[{count}] {problem.name} / {config['name']} / {repeat}: {result['status']} {solver.get('objective')}", flush=True)
    atomic_json(output / "completion.json", dict(runs=count, errors=failed, complete=True))
    return failed
