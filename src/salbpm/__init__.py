"""
Package: salbpm
Simple Assembly Line Balancing Problem with Power Peak Minimization (SALBP-3PM)
"""

# Preserve TV1's public API, but load its optional PySAT dependency only when
# requested. TV3 modules can therefore run with the Python standard library.
from importlib import import_module


def __getattr__(name):
    if name in __all__:
        return getattr(import_module(".sat", __name__), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "Instance",
    "Solution",
    "SALB3PMVariableManager",
    "compute_bounds",
    "build_core_feasibility_cnf",
    "solve_feasibility_sat",
    "build_maxsat_unary_wcnf",
    "solve_maxsat_unary",
    "solve_iterative_sat_pb",
    "solve_exhaustive_oracle",
    "validate_solution",
    "STATUS_OPTIMAL",
    "STATUS_FEASIBLE",
    "STATUS_INFEASIBLE",
    "STATUS_UNKNOWN",
    "DEFAULT_PB_ENCODING",
]
