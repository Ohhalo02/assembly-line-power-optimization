"""Private subprocess entry point; stdout/stderr are preserved by the parent."""
import importlib.metadata
import sys
import traceback
from .adapters import run_solver
from .contracts import atomic_json, load_json, load_problem


def main():
    request = load_json(sys.argv[1])
    problem = load_problem(request["instance_path"])
    versions = {}
    for package in ("python-sat", "pypblib", "pindakaas", "ortools", "gurobipy", "cplex", "docplex"):
        try:
            versions[package] = importlib.metadata.version(package)
        except importlib.metadata.PackageNotFoundError:
            pass
    def report_incumbent(result):
        # A checkpoint cannot be used as a proof of optimality after a timeout.
        atomic_json(request["checkpoint_path"], result)
    try:
        result = run_solver(problem, request["config"], request["timeout_sec"],
                            request["seed"], request["threads"], report_incumbent)
    except Exception as exc:
        traceback.print_exc()
        reason = "missing_dependency" if isinstance(exc, (ImportError, ModuleNotFoundError)) else "solver_exception"
        result = dict(status="ERROR", stop_reason=reason, objective=None, solution=None,
                      error_type=type(exc).__name__, error=str(exc))
    result["dependency_versions"] = versions
    atomic_json(request["output_path"], result)


if __name__ == "__main__":
    main()
