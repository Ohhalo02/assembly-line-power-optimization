"""Only bridge to solver code. Independent checking never imports this file."""
from dataclasses import asdict, is_dataclass
from importlib import import_module
import inspect
from .contracts import Problem


def run_solver(problem: Problem, config: dict, timeout_sec: float, seed: int, threads: int, report_incumbent) -> dict:
    module_name, function_name = config["callable"].split(":", 1)
    module = import_module(module_name)
    solve = getattr(module, function_name)
    params = dict(config.get("params", {}))
    if config.get("adapter", "generic") == "tv1":
        # Match only TV1's documented Instance/Result signatures. Do not invoke
        # TV1's validator, oracle, decoder, bounds, or other helper functions.
        instance = module.Instance(**problem.to_dict())
        sig = inspect.signature(solve)
        if "report_incumbent" in sig.parameters:
            params.setdefault("report_incumbent", report_incumbent)
        result = solve(instance, timeout_sec=timeout_sec, **params)
    else:
        # New TV2/TV3 solvers can return this JSON contract directly.
        result = solve(problem.to_dict(), timeout_sec=timeout_sec, seed=seed,
                       threads=threads, report_incumbent=report_incumbent, **params)
    if is_dataclass(result):
        result = asdict(result)
    if not isinstance(result, dict):
        raise TypeError("solver must return a result dict or dataclass")
    return result
