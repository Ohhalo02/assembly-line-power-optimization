"""Compact disjunctive order-encoded SAT solver for SALBP-3PM."""

from __future__ import annotations

from collections import deque
import math
import threading
import time
from typing import Callable, Optional

from pysat.formula import CNF, IDPool
from pysat.pb import EncType as PBEncType
from pysat.pb import PBEnc
from pysat.solvers import Solver

DEFAULT_SOLVER_NAME = "cadical195"
CONFIG_NAME = "sat_order_inc"
_INTERRUPTIBLE_SOLVERS = {"g3", "g4", "g42", "m22", "lgl"}


def _normalize_instance(instance: dict) -> tuple[int, int, int, dict[int, int], dict[int, int], list[tuple[int, int]]]:
    n = int(instance["n"])
    m = int(instance["m"])
    c = int(instance["c"])
    if n <= 0 or m <= 0 or c <= 0:
        raise ValueError("n, m, and c must be positive integers")

    if "tasks" in instance:
        tasks = {int(task["id"]): task for task in instance["tasks"]}
        if set(tasks) != set(range(1, n + 1)):
            raise ValueError("tasks must map IDs 1..n")
        durations = {i: int(tasks[i]["duration"]) for i in range(1, n + 1)}
        weights = {i: int(tasks[i]["power"]) for i in range(1, n + 1)}
    else:
        raw_d = instance["durations"]
        raw_w = instance["weights"] if "weights" in instance else instance["powers"]
        if isinstance(raw_d, dict):
            durations = {i: int(raw_d.get(i, raw_d.get(str(i)))) for i in range(1, n + 1)}
        else:
            durations = {i + 1: int(raw_d[i]) for i in range(n)}
        if isinstance(raw_w, dict):
            weights = {i: int(raw_w.get(i, raw_w.get(str(i)))) for i in range(1, n + 1)}
        else:
            weights = {i + 1: int(raw_w[i]) for i in range(n)}

    if any(d <= 0 for d in durations.values()):
        raise ValueError("task durations must be positive")
    if any(w < 0 for w in weights.values()):
        raise ValueError("task weights must be non-negative")

    raw_precs = instance.get("precedences") if "precedences" in instance else instance.get("precedence", ())
    edges = list(dict.fromkeys((int(u), int(v)) for u, v in (raw_precs or ())))
    return n, m, c, durations, weights, edges


def compute_station_windows(
    n: int,
    m: int,
    c: int,
    durations: dict[int, int],
    edges: list[tuple[int, int]],
) -> tuple[Optional[dict[int, int]], Optional[dict[int, int]], Optional[dict[int, set[int]]]]:
    """Compute earliest/latest feasible stations and transitive descendants, or (None, None, None) if infeasible."""
    if any(durations[i] > c for i in range(1, n + 1)) or sum(durations.values()) > m * c:
        return None, None, None

    adj: dict[int, list[int]] = {i: [] for i in range(1, n + 1)}
    radj: dict[int, list[int]] = {i: [] for i in range(1, n + 1)}
    for u, v in edges:
        if u == v:
            return None, None, None
        adj[u].append(v)
        radj[v].append(u)

    indeg = {i: len(radj[i]) for i in range(1, n + 1)}
    queue = deque([i for i in range(1, n + 1) if indeg[i] == 0])
    topo: list[int] = []
    while queue:
        u = queue.popleft()
        topo.append(u)
        for v in adj[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                queue.append(v)
    if len(topo) != n:
        return None, None, None

    anc: dict[int, set[int]] = {}
    desc: dict[int, set[int]] = {}
    for i in range(1, n + 1):
        for graph, store in ((radj, anc), (adj, desc)):
            visited: set[int] = set()
            dq = deque(graph[i])
            while dq:
                node = dq.popleft()
                if node not in visited:
                    visited.add(node)
                    dq.extend(graph[node])
            store[i] = visited

    earliest = {
        i: max(1, math.ceil((durations[i] + sum(durations[p] for p in anc[i])) / c))
        for i in range(1, n + 1)
    }
    latest = {
        i: min(m, m + 1 - math.ceil((durations[i] + sum(durations[q] for q in desc[i])) / c))
        for i in range(1, n + 1)
    }

    # Propagate monotone precedence bounds so every edge satisfies E[u] <= E[v] and L[u] <= L[v].
    for u in topo:
        for v in adj[u]:
            if earliest[v] < earliest[u]:
                earliest[v] = earliest[u]
    for v in reversed(topo):
        for u in radj[v]:
            if latest[u] > latest[v]:
                latest[u] = latest[v]

    if any(earliest[i] > latest[i] for i in range(1, n + 1)):
        return None, None, None
    return earliest, latest, desc


def build_compact_cnf(instance: dict, use_windows: bool = True) -> tuple[CNF, IDPool, dict, tuple[int, int]]:
    """Build the core feasibility CNF with station windows, order encoding, one-way channeling, and disjunctive ordering."""
    n, m, c, durations, weights, edges = _normalize_instance(instance)
    total_energy = sum(durations[i] * weights[i] for i in range(1, n + 1))
    lb = max(max(weights.values()), math.ceil(total_energy / c))
    ub = sum(sorted(weights.values(), reverse=True)[: min(m, n)])

    earliest, latest, desc = compute_station_windows(n, m, c, durations, edges)
    if earliest is None or latest is None or desc is None:
        cnf = CNF()
        cnf.append([])
        return cnf, IDPool(), {"n": n, "m": m, "c": c, "durations": durations, "weights": weights}, (lb, ub)

    if not use_windows:
        earliest = {i: 1 for i in range(1, n + 1)}
        latest = {i: m for i in range(1, n + 1)}

    vpool = IDPool()
    cnf = CNF()
    ge: dict[tuple[int, int], int] = {}
    x: dict[tuple[int, int], int] = {}

    def lit_ge(task: int, station: int):
        if station <= earliest[task]:
            return True
        if station > latest[task]:
            return False
        return ge[task, station]

    for i in range(1, n + 1):
        for s in range(earliest[i] + 1, latest[i] + 1):
            ge[i, s] = vpool.id(("ge", i, s))
        for s in range(earliest[i] + 2, latest[i] + 1):
            cnf.append([-ge[i, s], ge[i, s - 1]])
        for s in range(earliest[i], latest[i] + 1):
            var_x = vpool.id(("x", i, s))
            x[i, s] = var_x
            if earliest[i] == latest[i]:
                cnf.append([var_x])
                continue
            g_cur = lit_ge(i, s)
            g_nxt = lit_ge(i, s + 1)
            # X_{i,s} appears only negatively in pairwise clauses, so one-way channeling is exact.
            if g_cur is True:
                cnf.append([var_x, g_nxt])
            elif g_nxt is False:
                cnf.append([var_x, -g_cur])
            else:
                cnf.append([-g_cur, g_nxt, var_x])

    for u, v in edges:
        for s in range(earliest[u] + 1, latest[u] + 1):
            if s > latest[v]:
                cnf.append([-ge[u, s]])
            elif s > earliest[v]:
                cnf.append([-ge[u, s], ge[v, s]])

    sa: dict[tuple[int, int], int] = {}
    for i in range(1, n + 1):
        max_u = c - durations[i]
        for u in range(1, max_u + 1):
            sa[i, u] = vpool.id(("sa", i, u))
        for u in range(2, max_u + 1):
            cnf.append([-sa[i, u], sa[i, u - 1]])

    def lit_sa(task: int, start: int):
        if start <= 0:
            return True
        if start > c - durations[task]:
            return False
        return sa[task, start]

    a: dict[tuple[int, int], int] = {}
    for i in range(1, n + 1):
        if weights[i] <= 0:
            continue
        t_i = durations[i]
        for tau in range(c):
            g_lo = lit_sa(i, tau - t_i + 1)
            g_hi = lit_sa(i, tau + 1)
            av = vpool.id(("a", i, tau))
            a[i, tau] = av
            # A_{i,tau} appears only positively in peak-power PB constraints, so one-way channeling is exact.
            if g_lo is False or g_hi is True:
                cnf.append([-av])
            elif g_lo is True and g_hi is False:
                cnf.append([av])
            elif g_lo is True:
                cnf.append([av, g_hi])
            elif g_hi is False:
                cnf.append([av, -g_lo])
            else:
                cnf.append([-g_lo, g_hi, av])

    def add_guarded_order(guard: int, first: int, second: int) -> None:
        t_first = durations[first]
        for u in range(c - t_first + 1):
            lu = lit_sa(first, u)
            lv = lit_sa(second, u + t_first)
            if lu is False or lv is True:
                continue
            clause = [-guard]
            if lu is not True:
                clause.append(-lu)
            if lv is not False:
                clause.append(lv)
            cnf.append(clause)

    for i in range(1, n + 1):
        for j in range(i + 1, n + 1):
            lo_s = max(earliest[i], earliest[j])
            hi_s = min(latest[i], latest[j])
            if lo_s > hi_s:
                continue
            if durations[i] + durations[j] > c:
                for s in range(lo_s, hi_s + 1):
                    cnf.append([-x[i, s], -x[j, s]])
                continue
            same_ij = vpool.id(("same", i, j))
            for s in range(lo_s, hi_s + 1):
                cnf.append([-x[i, s], -x[j, s], same_ij])
            if j in desc[i]:
                add_guarded_order(same_ij, i, j)
            elif i in desc[j]:
                add_guarded_order(same_ij, j, i)
            else:
                pr_ij = vpool.id(("pr", i, j))
                pr_ji = vpool.id(("pr", j, i))
                cnf.append([-same_ij, pr_ij, pr_ji])
                add_guarded_order(pr_ij, i, j)
                add_guarded_order(pr_ji, j, i)

    meta = {
        "n": n,
        "m": m,
        "c": c,
        "durations": durations,
        "weights": weights,
        "earliest": earliest,
        "latest": latest,
        "ge": ge,
        "x": x,
        "sa": sa,
        "a": a,
    }
    return cnf, vpool, meta, (lb, ub)


def _decode_model(model: list[int], meta: dict) -> dict:
    true_lits = {lit for lit in model if lit > 0}
    n, c = meta["n"], meta["c"]
    durations, weights = meta["durations"], meta["weights"]
    earliest, latest = meta["earliest"], meta["latest"]
    ge, sa = meta["ge"], meta["sa"]

    stations: list[int] = []
    starts: list[int] = []
    profile = [0] * c
    for i in range(1, n + 1):
        # Decode from monotone staircase ge/sa because one-way channeling leaves unused X unconstrained.
        st = earliest[i]
        for s in range(earliest[i] + 1, latest[i] + 1):
            if ge[i, s] in true_lits:
                st = s
        b_i = 0
        for u in range(1, c - durations[i] + 1):
            if sa[i, u] in true_lits:
                b_i = u
        stations.append(st)
        starts.append(b_i)
        w_i = weights[i]
        for tau in range(b_i, b_i + durations[i]):
            profile[tau] += w_i

    return {"station": stations, "start_time": starts, "peak_power": max(profile)}


def _pack_result(
    status: str,
    stop_reason: str,
    solution: Optional[dict],
    lower_bound: int,
    upper_bound: int,
    num_vars: int,
    num_clauses: int,
    build_time: float,
    solve_time: float,
    wall_time: float,
    iterations: int,
    solver_name: str,
    config_name: str = CONFIG_NAME,
) -> dict:
    objective = solution["peak_power"] if solution is not None else None
    return {
        "status": status,
        "stop_reason": stop_reason,
        "objective": objective,
        "lower_bound": lower_bound,
        "upper_bound": upper_bound,
        "solution": solution,
        "num_vars": num_vars,
        "num_clauses": num_clauses,
        "build_time_sec": build_time,
        "solve_time_sec": solve_time,
        "total_time_sec": build_time + solve_time,
        "wall_time_sec": wall_time,
        "config_name": config_name,
        "iterations": iterations,
        "solver_name": solver_name,
    }


def _solve_call(solver: Solver, assumptions: list[int], remaining: Optional[float], can_interrupt: bool) -> Optional[bool]:
    if remaining is None:
        return solver.solve(assumptions=assumptions)
    if not can_interrupt:
        deadline = time.perf_counter() + remaining
        while True:
            if time.perf_counter() >= deadline:
                return None
            solver.conf_budget(2000)
            res = solver.solve_limited(assumptions=assumptions)
            if res is not None:
                return res
    timer = threading.Timer(max(0.0, remaining), solver.interrupt)
    timer.daemon = True
    timer.start()
    try:
        res = solver.solve_limited(assumptions=assumptions, expect_interrupt=True)
    finally:
        timer.cancel()
        solver.clear_interrupt()
    return res


def _solve_non_incremental(
    cnf: CNF,
    meta: dict,
    lb: int,
    ub: int,
    total_vars: int,
    total_clauses: int,
    build_time: float,
    t0: float,
    remaining_budget: Callable[[], Optional[float]],
    checkpoint: Callable[[dict, int, float, int], None],
    solver_name: str,
    can_interrupt: bool,
    cfg_name: str,
    search_mode: str = "binary",
) -> dict:
    c = meta["c"]
    n = meta["n"]
    weights = meta["weights"]
    a = meta["a"]
    pos_tasks = [i for i in range(1, n + 1) if weights[i] > 0]
    pos_weights = [weights[i] for i in pos_tasks]
    max_pos_sum = sum(pos_weights)
    base_nv = cnf.nv

    rem = remaining_budget()
    if rem is not None and rem <= 0:
        return _pack_result("UNKNOWN", "timeout", None, lb, ub, total_vars, total_clauses, build_time, 0.0, time.perf_counter() - t0, 0, solver_name, cfg_name)

    iterations = 1
    solve_time = 0.0
    ts0 = time.perf_counter()
    with Solver(name=solver_name, bootstrap_with=cnf.clauses) as solver:
        sat = _solve_call(solver, [], rem, can_interrupt)
        model = solver.get_model() if sat else None
    solve_time += time.perf_counter() - ts0
    if sat is None:
        return _pack_result("UNKNOWN", "timeout", None, lb, ub, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)
    if not sat or model is None:
        return _pack_result("INFEASIBLE", "core_unsat", None, lb, ub, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)

    best_sol = _decode_model(model, meta)
    best_peak = best_sol["peak_power"]
    lo = lb
    checkpoint(best_sol, lo, solve_time, iterations)
    if best_peak <= lo:
        return _pack_result("OPTIMAL", "lower_bound_reached", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)

    hi = best_peak - 1
    while lo <= hi:
        rem = remaining_budget()
        if rem is not None and rem <= 0.02:
            return _pack_result("FEASIBLE", "timeout", best_sol, lo, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)

        mid = hi if search_mode == "linear" else (lo + hi) // 2
        iter_clauses = list(cnf.clauses)
        iter_vpool = IDPool(start_from=base_nv + 1)
        t_pb0 = time.perf_counter()
        if pos_tasks and max_pos_sum > mid:
            for tau in range(c):
                rem = remaining_budget()
                if rem is not None and rem <= 0.02:
                    build_time += time.perf_counter() - t_pb0
                    return _pack_result("FEASIBLE", "timeout", best_sol, lo, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)
                pb = PBEnc.leq(
                    lits=[a[i, tau] for i in pos_tasks],
                    weights=pos_weights,
                    bound=mid,
                    vpool=iter_vpool,
                    encoding=PBEncType.binmerge,
                )
                iter_clauses.extend(pb.clauses)
        total_vars = max(total_vars, iter_vpool.top)
        total_clauses = max(total_clauses, len(iter_clauses))
        build_time += time.perf_counter() - t_pb0

        rem = remaining_budget()
        if rem is not None and rem <= 0.02:
            return _pack_result("FEASIBLE", "timeout", best_sol, lo, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)

        iterations += 1
        ts0 = time.perf_counter()
        with Solver(name=solver_name, bootstrap_with=iter_clauses) as solver:
            sat = _solve_call(solver, [], rem, can_interrupt)
            model = solver.get_model() if sat else None
        solve_time += time.perf_counter() - ts0
        if sat is None:
            return _pack_result("FEASIBLE", "timeout", best_sol, lo, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)

        if sat and model is not None:
            best_sol = _decode_model(model, meta)
            best_peak = best_sol["peak_power"]
            hi = best_peak - 1
            if best_peak <= lo:
                return _pack_result("OPTIMAL", "lower_bound_reached", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)
        else:
            if search_mode == "linear":
                return _pack_result("OPTIMAL", "linear_search_proven", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)
            lo = mid + 1
        checkpoint(best_sol, lo, solve_time, iterations)

    return _pack_result("OPTIMAL", "binary_search_proven", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)


def solve(
    instance: dict,
    timeout_sec: Optional[float] = 300.0,
    seed: Optional[int] = None,
    threads: int = 1,
    report_incumbent: Optional[Callable[[dict], None]] = None,
    solver_name: str = DEFAULT_SOLVER_NAME,
    use_windows: bool = True,
    incremental: bool = True,
    search_mode: str = "binary",
    **kwargs,
) -> dict:
    """Solve SALBP-3PM via single-build unary incremental SAT (or clean-restart binary/linear search) on the compact order-encoded core."""
    t0 = time.perf_counter()
    if search_mode not in ("binary", "linear"):
        raise ValueError(f"Unsupported search_mode={search_mode!r}; expected 'binary' or 'linear'")
    if not use_windows:
        cfg_name = "sat_order_no_win" if incremental else "sat_order_non_inc_no_win"
    elif not incremental:
        cfg_name = "sat_order_lin" if search_mode == "linear" else "sat_order_non_inc"
    else:
        cfg_name = CONFIG_NAME

    if timeout_sec is not None and timeout_sec <= 0:
        _, _, _, durations, weights, _ = _normalize_instance(instance)
        lb = max(max(weights.values()), math.ceil(sum(durations[i] * weights[i] for i in durations) / int(instance["c"])))
        ub = sum(sorted(weights.values(), reverse=True)[: min(int(instance["m"]), len(durations))])
        return _pack_result("UNKNOWN", "timeout", None, lb, ub, 0, 0, 0.0, 0.0, time.perf_counter() - t0, 0, solver_name, cfg_name)

    tb0 = time.perf_counter()
    cnf, vpool, meta, (lb, ub) = build_compact_cnf(instance, use_windows=use_windows)
    build_time = time.perf_counter() - tb0
    total_clauses = len(cnf.clauses)
    total_vars = cnf.nv

    if any(len(cl) == 0 for cl in cnf.clauses):
        return _pack_result("INFEASIBLE", "unsat_at_build", None, lb, ub, total_vars, total_clauses, build_time, 0.0, time.perf_counter() - t0, 1, solver_name, cfg_name)

    def remaining_budget() -> Optional[float]:
        if timeout_sec is None:
            return None
        return timeout_sec - (time.perf_counter() - t0)

    def checkpoint(sol: dict, cur_lb: int, cur_solve: float, iters: int) -> None:
        if report_incumbent is None:
            return
        report_incumbent(
            _pack_result(
                "FEASIBLE",
                "timeout",
                sol,
                cur_lb,
                sol["peak_power"],
                total_vars,
                total_clauses,
                build_time,
                cur_solve,
                time.perf_counter() - t0,
                iters,
                solver_name,
                cfg_name,
            )
        )

    can_interrupt = solver_name in _INTERRUPTIBLE_SOLVERS
    if not incremental:
        return _solve_non_incremental(
            cnf,
            meta,
            lb,
            ub,
            total_vars,
            total_clauses,
            build_time,
            t0,
            remaining_budget,
            checkpoint,
            solver_name,
            can_interrupt,
            cfg_name,
            search_mode=search_mode,
        )

    c = meta["c"]
    n = meta["n"]
    weights = meta["weights"]
    a = meta["a"]
    pos_tasks = [i for i in range(1, n + 1) if weights[i] > 0]
    pos_weights = [weights[i] for i in pos_tasks]
    max_pos_sum = sum(pos_weights)

    best_sol: Optional[dict] = None
    best_peak: Optional[int] = None
    solve_time = 0.0
    iterations = 0
    lo = lb

    with Solver(name=solver_name, bootstrap_with=cnf.clauses) as solver:
        rem = remaining_budget()
        if rem is not None and rem <= 0:
            return _pack_result("UNKNOWN", "timeout", None, lb, ub, total_vars, total_clauses, build_time, 0.0, time.perf_counter() - t0, 0, solver_name, cfg_name)

        iterations = 1
        ts0 = time.perf_counter()
        sat = _solve_call(solver, [], rem, can_interrupt)
        solve_time += time.perf_counter() - ts0
        if sat is None:
            return _pack_result("UNKNOWN", "timeout", None, lb, ub, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)
        if not sat:
            return _pack_result("INFEASIBLE", "core_unsat", None, lb, ub, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)

        best_sol = _decode_model(solver.get_model(), meta)
        best_peak = best_sol["peak_power"]
        checkpoint(best_sol, lo, solve_time, iterations)

        if best_peak <= lo:
            return _pack_result("OPTIMAL", "lower_bound_reached", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)

        # Single-build unary threshold PB encoding tightened by unit clauses [-U_k].
        init_bound = best_peak - 1
        u_vals = list(range(lb + 1, best_peak))
        u_vars = {val: vpool.id(("ord_U", val)) for val in u_vals}

        t_pb0 = time.perf_counter()
        for idx in range(1, len(u_vals)):
            solver.add_clause([-u_vars[u_vals[idx]], u_vars[u_vals[idx - 1]]])
            total_clauses += 1

        neg_u_lits = [-u_vars[val] for val in u_vals]
        neg_u_weights = [1] * len(u_vals)

        if pos_tasks and max_pos_sum + len(u_vals) > init_bound:
            for tau in range(c):
                rem = remaining_budget()
                if rem is not None and rem <= 0.02:
                    build_time += time.perf_counter() - t_pb0
                    return _pack_result("FEASIBLE", "timeout", best_sol, lb, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)
                pb = PBEnc.leq(
                    lits=[a[i, tau] for i in pos_tasks] + neg_u_lits,
                    weights=pos_weights + neg_u_weights,
                    bound=init_bound,
                    vpool=vpool,
                    encoding=PBEncType.binmerge,
                )
                if pb.clauses:
                    solver.append_formula(pb.clauses)
                    total_clauses += len(pb.clauses)

        total_vars = max(total_vars, vpool.top)
        build_time += time.perf_counter() - t_pb0

        while True:
            rem = remaining_budget()
            if rem is not None and rem <= 0.02:
                return _pack_result("FEASIBLE", "timeout", best_sol, lb, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)

            iterations += 1
            ts0 = time.perf_counter()
            sat = _solve_call(solver, [], rem, can_interrupt)
            solve_time += time.perf_counter() - ts0
            if sat is None:
                return _pack_result("FEASIBLE", "timeout", best_sol, lb, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)
            if not sat:
                return _pack_result("OPTIMAL", "incremental_unsat_proven", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)

            best_sol = _decode_model(solver.get_model(), meta)
            best_peak = best_sol["peak_power"]
            checkpoint(best_sol, lb, solve_time, iterations)
            if best_peak <= lb:
                return _pack_result("OPTIMAL", "lower_bound_reached", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)

            if best_peak in u_vars:
                solver.add_clause([-u_vars[best_peak]])
                total_clauses += 1
            else:
                return _pack_result("OPTIMAL", "lower_bound_reached", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, cfg_name)
