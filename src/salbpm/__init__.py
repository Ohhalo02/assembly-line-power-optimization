"""Simple Assembly Line Balancing Problem with Power Peak Minimization (SALBP-3PM)."""

# Preserve TV1's public API while keeping optional PySAT dependencies lazy so
# stdlib-only verification modules can import salbpm cleanly.
from importlib import import_module


def __getattr__(name):
    if name in __all__:
        return getattr(import_module(".sat", __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "AMO_ENCODINGS",
    "DEFAULT_PB_ENCODING",
    "STATUS_ERROR",
    "STATUS_FEASIBLE",
    "STATUS_INFEASIBLE",
    "STATUS_OPTIMAL",
    "STATUS_UNKNOWN",
    "Instance",
    "Result",
    "SALB3PMVariableManager",
    "Solution",
    "build_core_feasibility_cnf",
    "build_maxsat_unary_wcnf",
    "compute_bounds",
    "compute_power_profile",
    "decode_solution",
    "solve_exhaustive_oracle",
    "solve_feasibility_sat",
    "solve_iterative_sat_pb",
    "solve_maxsat_unary",
    "validate_solution",
]
