"""Binary MaxSAT solvers for SALBP-3PM (Zheng et al., ICTAI 2024, Sec. III-B)."""

from __future__ import annotations

import sys
import threading
import time
import types
from typing import Callable, Optional

# pysat.examples.rc2 imports `six`; load salbpm.sat (or provide minimal shim) first.
from .sat import (
    DEFAULT_PB_ENCODING,
    DEFAULT_RC2_ORACLE,
    Instance,
    build_core_feasibility_cnf,
    compute_bounds,
    decode_solution,
)
from .sat_compact import _decode_model, _normalize_instance, _pack_result, build_compact_cnf

try:
    import six  # noqa: F401
except ModuleNotFoundError:
    _six = types.ModuleType("six")
    _six.moves = types.SimpleNamespace(range=range)
    sys.modules["six"] = _six
    sys.modules["six.moves"] = _six.moves

from pysat.examples.rc2 import RC2
from pysat.formula import CNF, WCNF
from pysat.pb import PBEnc
from pysat.solvers import Solver

_NO_INTERRUPT_SOLVERS = ("cd", "cadical")


def _check_oracle(solver_name: str, timeout_sec: Optional[float]) -> None:
    if timeout_sec is not None and solver_name.lower().startswith(_NO_INTERRUPT_SOLVERS):
        raise ValueError(
            f"RC2 oracle '{solver_name}' does not support interrupt(); "
            "use an interruptible oracle (e.g. 'g3') when timeout_sec is set."
        )


def _solve_zero_weight_cnf(
    cnf: CNF,
    decode_fn: Callable[[list[int]], dict],
    lb: int,
    ub: int,
    build_time: float,
    t0: float,
    timeout_sec: Optional[float],
    solver_name: str,
    config_name: str,
) -> dict:
    rem = None if timeout_sec is None else timeout_sec - (time.perf_counter() - t0)
    if rem is not None and rem <= 0.0:
        return _pack_result(
            "UNKNOWN", "timeout", None, lb, ub, cnf.nv, len(cnf.clauses),
            build_time, 0.0, time.perf_counter() - t0, 0, solver_name, config_name,
        )

    ts0 = time.perf_counter()
    with Solver(name=solver_name, bootstrap_with=cnf.clauses) as solver:
        if rem is None:
            sat = solver.solve()
        else:
            timer = threading.Timer(max(0.0, rem), solver.interrupt)
            timer.daemon = True
            timer.start()
            try:
                sat = solver.solve_limited(expect_interrupt=True)
            finally:
                timer.cancel()
                solver.clear_interrupt()
        model = solver.get_model() if sat else None
    solve_time = time.perf_counter() - ts0

    if sat is None:
        return _pack_result(
            "UNKNOWN", "timeout", None, lb, ub, cnf.nv, len(cnf.clauses),
            build_time, solve_time, time.perf_counter() - t0, 1, solver_name, config_name,
        )
    if not sat or model is None:
        return _pack_result(
            "INFEASIBLE", "unsat", None, lb, ub, cnf.nv, len(cnf.clauses),
            build_time, solve_time, time.perf_counter() - t0, 1, solver_name, config_name,
        )
    sol = decode_fn(model)
    return _pack_result(
        "OPTIMAL", "zero_weight_feasible", sol, 0, 0, cnf.nv, len(cnf.clauses),
        build_time, solve_time, time.perf_counter() - t0, 1, solver_name, config_name,
    )


def _build_binary_objective_wcnf(
    core_clauses: list[list[int]],
    vpool,
    n: int,
    c: int,
    weights: dict[int, int],
    a_lit_fn: Callable[[int, int], int],
    lb: int,
    ub: int,
    pb_encoding: int,
    deadline: Optional[float],
) -> tuple[Optional[WCNF], list[int], int]:
    """Attach Zheng et al. (2024) binary objective constraints (1'), (9'), (11') to core CNF."""
    wcnf = WCNF()
    for cl in core_clauses:
        wcnf.append(cl)

    num_bits = max(1, ub.bit_length())
    ub_prime = (1 << num_bits) - 1
    bin_u = [vpool.id(("binU", j)) for j in range(num_bits)]
    pow2 = [1 << j for j in range(num_bits)]
    neg_bin_u = [-lit for lit in bin_u]

    if lb > 0:
        lb_pb = PBEnc.leq(
            lits=neg_bin_u,
            weights=pow2,
            bound=ub_prime - lb,
            vpool=vpool,
            encoding=pb_encoding,
        )
        for cl in lb_pb.clauses:
            wcnf.append(cl)

    if ub < ub_prime:
        ub_pb = PBEnc.leq(
            lits=bin_u,
            weights=pow2,
            bound=ub,
            vpool=vpool,
            encoding=pb_encoding,
        )
        for cl in ub_pb.clauses:
            wcnf.append(cl)

    pos_tasks = [i for i in range(1, n + 1) if weights[i] > 0]
    pos_weights = [weights[i] for i in pos_tasks]
    if pos_tasks and sum(pos_weights) > lb:
        for tau in range(c):
            if deadline is not None and deadline - time.perf_counter() <= 0.02:
                return None, bin_u, num_bits
            a_lits = [a_lit_fn(i, tau) for i in pos_tasks]
            pb_cnf = PBEnc.leq(
                lits=a_lits + neg_bin_u,
                weights=pos_weights + pow2,
                bound=ub_prime,
                vpool=vpool,
                encoding=pb_encoding,
            )
            for cl in pb_cnf.clauses:
                wcnf.append(cl)

    for j in range(num_bits):
        wcnf.append([-bin_u[j]], weight=1 << j)

    return wcnf, bin_u, num_bits


def _run_rc2_binary(
    wcnf: WCNF,
    bin_u: list[int],
    num_bits: int,
    decode_fn: Callable[[list[int]], dict],
    lb: int,
    ub: int,
    build_time: float,
    t0: float,
    deadline: Optional[float],
    solver_name: str,
    config_name: str,
) -> dict:
    num_vars = wcnf.nv
    num_clauses = len(wcnf.hard) + len(wcnf.soft)
    if deadline is not None and deadline - time.perf_counter() <= 0.0:
        return _pack_result(
            "UNKNOWN", "timeout", None, lb, ub, num_vars, num_clauses,
            build_time, 0.0, time.perf_counter() - t0, 0, solver_name, config_name,
        )

    ts0 = time.perf_counter()
    with RC2(wcnf, solver=solver_name) as rc2:
        timer = None
        if deadline is not None:
            rem = max(0.0, deadline - time.perf_counter())
            timer = threading.Timer(rem, rc2.interrupt)
            timer.daemon = True
            timer.start()
        model = rc2.compute(expect_interrupt=True)
        if timer is not None:
            timer.cancel()
        interrupted = bool(getattr(rc2, "interrupted", False))
        rc2_cost = rc2.cost if model is not None else None
    solve_time = time.perf_counter() - ts0

    if model is None and (interrupted or (deadline is not None and time.perf_counter() >= deadline)):
        return _pack_result(
            "UNKNOWN", "timeout", None, lb, ub, num_vars, num_clauses,
            build_time, solve_time, time.perf_counter() - t0, 1, solver_name, config_name,
        )
    if model is None or rc2_cost is None:
        return _pack_result(
            "INFEASIBLE", "rc2_unsat", None, lb, ub, num_vars, num_clauses,
            build_time, solve_time, time.perf_counter() - t0, 1, solver_name, config_name,
        )

    sol = decode_fn(model)
    true_set = {lit for lit in model if lit > 0}
    binary_val = sum((1 << j) for j, lit in enumerate(bin_u) if lit in true_set)
    if rc2_cost != sol["peak_power"] or binary_val != sol["peak_power"]:
        raise AssertionError(
            f"Binary MaxSAT cost mismatch: rc2_cost={rc2_cost}, binary_sum={binary_val}, peak={sol['peak_power']}"
        )

    result = _pack_result(
        "OPTIMAL", "rc2_optimal", sol, lb, ub, num_vars, num_clauses,
        build_time, solve_time, time.perf_counter() - t0, 1, solver_name, config_name,
    )
    result["metadata"] = {
        "rc2_cost": int(rc2_cost),
        "binary_sum": int(binary_val),
        "num_bits": num_bits,
        "rc2_oracle": solver_name,
    }
    return result


def solve_direct_binary_maxsat(
    instance: dict,
    timeout_sec: Optional[float] = 300.0,
    seed: Optional[int] = None,
    threads: int = 1,
    report_incumbent: Optional[Callable[[dict], None]] = None,
    amo_encoding: str = "seqcounter",
    pb_encoding: int = DEFAULT_PB_ENCODING,
    solver_name: str = DEFAULT_RC2_ORACLE,
    **kwargs,
) -> dict:
    """Solve SALBP-3PM via Zheng et al. (2024) Binary MaxSAT on the direct feasibility core."""
    t0 = time.perf_counter()
    config_name = "maxsat_bin_direct"
    _check_oracle(solver_name, timeout_sec)
    deadline = None if timeout_sec is None else t0 + timeout_sec

    n, m, c, durations, weights, edges = _normalize_instance(instance)
    inst = Instance(
        n=n, m=m, c=c, durations=durations, weights=weights,
        precedences=edges, name=str(instance.get("name", "unnamed")),
    )
    lb, ub = compute_bounds(inst)

    if timeout_sec is not None and timeout_sec <= 0.0:
        return _pack_result(
            "UNKNOWN", "timeout", None, lb, ub, 0, 0,
            0.0, 0.0, time.perf_counter() - t0, 0, solver_name, config_name,
        )

    core_cnf, vm = build_core_feasibility_cnf(inst, amo_encoding=amo_encoding)
    if lb > ub or any(len(cl) == 0 for cl in core_cnf.clauses):
        return _pack_result(
            "INFEASIBLE", "unsat_at_build", None, lb, ub, core_cnf.nv, len(core_cnf.clauses),
            time.perf_counter() - t0, 0.0, time.perf_counter() - t0, 1, solver_name, config_name,
        )

    def decode_to_dict(model: list[int]) -> dict:
        sol_obj = decode_solution(inst, model, vm)
        return {
            "station": [sol_obj.station[i] for i in range(1, n + 1)],
            "start_time": [sol_obj.start_time[i] for i in range(1, n + 1)],
            "peak_power": sol_obj.peak_power,
        }

    if ub == 0:
        return _solve_zero_weight_cnf(
            core_cnf, decode_to_dict, lb, ub, time.perf_counter() - t0, t0, timeout_sec, solver_name, config_name,
        )

    built = _build_binary_objective_wcnf(
        core_cnf.clauses, vm.vpool, n, c, weights, vm.a, lb, ub, pb_encoding, deadline,
    )
    build_time = time.perf_counter() - t0
    wcnf, bin_u, num_bits = built
    if wcnf is None:
        return _pack_result(
            "UNKNOWN", "timeout", None, lb, ub, vm.vpool.top, len(core_cnf.clauses),
            build_time, 0.0, time.perf_counter() - t0, 0, solver_name, config_name,
        )

    return _run_rc2_binary(
        wcnf, bin_u, num_bits, decode_to_dict, lb, ub, build_time, t0, deadline, solver_name, config_name,
    )


def solve_compact_binary_maxsat(
    instance: dict,
    timeout_sec: Optional[float] = 300.0,
    seed: Optional[int] = None,
    threads: int = 1,
    report_incumbent: Optional[Callable[[dict], None]] = None,
    use_windows: bool = True,
    pb_encoding: int = DEFAULT_PB_ENCODING,
    solver_name: str = DEFAULT_RC2_ORACLE,
    **kwargs,
) -> dict:
    """Solve SALBP-3PM via Binary MaxSAT over the compact order-encoded disjunctive core."""
    t0 = time.perf_counter()
    config_name = "maxsat_bin_compact"
    _check_oracle(solver_name, timeout_sec)
    deadline = None if timeout_sec is None else t0 + timeout_sec

    if timeout_sec is not None and timeout_sec <= 0.0:
        n, m, c, durations, weights, _ = _normalize_instance(instance)
        inst = Instance(n=n, m=m, c=c, durations=durations, weights=weights, precedences=[])
        lb, ub = compute_bounds(inst)
        return _pack_result(
            "UNKNOWN", "timeout", None, lb, ub, 0, 0,
            0.0, 0.0, time.perf_counter() - t0, 0, solver_name, config_name,
        )

    core_cnf, vpool, meta, (lb, ub) = build_compact_cnf(instance, use_windows=use_windows)
    if lb > ub or any(len(cl) == 0 for cl in core_cnf.clauses):
        return _pack_result(
            "INFEASIBLE", "unsat_at_build", None, lb, ub, core_cnf.nv, len(core_cnf.clauses),
            time.perf_counter() - t0, 0.0, time.perf_counter() - t0, 1, solver_name, config_name,
        )

    decode_to_dict = lambda model: _decode_model(model, meta)
    if ub == 0:
        return _solve_zero_weight_cnf(
            core_cnf, decode_to_dict, lb, ub, time.perf_counter() - t0, t0, timeout_sec, solver_name, config_name,
        )

    a_map = meta["a"]
    wcnf, bin_u, num_bits = _build_binary_objective_wcnf(
        core_cnf.clauses,
        vpool,
        meta["n"],
        meta["c"],
        meta["weights"],
        lambda i, tau: a_map[i, tau],
        lb,
        ub,
        pb_encoding,
        deadline,
    )
    build_time = time.perf_counter() - t0
    if wcnf is None:
        return _pack_result(
            "UNKNOWN", "timeout", None, lb, ub, vpool.top, len(core_cnf.clauses),
            build_time, 0.0, time.perf_counter() - t0, 0, solver_name, config_name,
        )

    return _run_rc2_binary(
        wcnf, bin_u, num_bits, decode_to_dict, lb, ub, build_time, t0, deadline, solver_name, config_name,
    )
