"""Compact SAT Encoding with Incremental SAT (CSE_INC) for SALBP-3PM.

Faithful reimplementation of Kieu et al. (arXiv:2512.11435, github.com/salbp-3pm/cse)
adapted to the project's Instance/Solution/Result contract and deadline handling.
"""

from __future__ import annotations

from collections import deque
import math
import time
from typing import Callable, Optional

from pysat.formula import CNF, IDPool
from pysat.pb import EncType as PBEncType
from pysat.pb import PBEnc
from pysat.solvers import Solver

from .sat_compact import _normalize_instance, _pack_result, _solve_call

DEFAULT_SOLVER_NAME = "cadical195"
CONFIG_NAME = "cse_inc"
_INTERRUPTIBLE_SOLVERS = {"g3", "g4", "g42", "m22", "lgl"}


def _check_deadline(deadline: Optional[float]) -> bool:
    return deadline is not None and time.perf_counter() >= deadline


def _toposort_and_closure(
    n: int,
    edges: list[tuple[int, int]],
) -> tuple[Optional[list[int]], Optional[list[tuple[int, int]]], Optional[list[list[bool]]]]:
    """Return 0-indexed topological order, transitive closure edge list, and adjacency matrix."""
    adj_list: list[list[int]] = [[] for _ in range(n)]
    radj_list: list[list[int]] = [[] for _ in range(n)]
    for u, v in edges:
        if u == v:
            return None, None, None
        adj_list[u - 1].append(v - 1)
        radj_list[v - 1].append(u - 1)

    indeg = [len(radj_list[i]) for i in range(n)]
    q = deque(i for i in range(n) if indeg[i] == 0)
    topo: list[int] = []
    while q:
        u = q.popleft()
        topo.append(u)
        for v in adj_list[u]:
            indeg[v] -= 1
            if indeg[v] == 0:
                q.append(v)
    if len(topo) != n:
        return None, None, None

    reach = [[False] * n for _ in range(n)]
    for u in reversed(topo):
        row = reach[u]
        for v in adj_list[u]:
            row[v] = True
            vrow = reach[v]
            for w in range(n):
                if vrow[w]:
                    row[w] = True

    closure_edges = [(i, j) for i in range(n) for j in range(n) if reach[i][j]]
    return topo, closure_edges, reach


def _compute_cse_pruning(
    n: int,
    m: int,
    c: int,
    durations: list[int],
    topo: list[int],
    reach: list[list[bool]],
) -> tuple[Optional[list[list[int]]], Optional[list[list[list[int]]]]]:
    """Compute CSE_INC's forward/backward station and start-time pruning masks (ip1, ip2)."""
    neg_inf = -10**9
    pos_inf = 10**9
    earliest_start = [[neg_inf] * m for _ in range(n)]
    latest_start = [[pos_inf] * m for _ in range(n)]
    ip1 = [[0] * m for _ in range(n)]
    ip2 = [[[0] * c for _ in range(m)] for _ in range(n)]

    for j in topo:
        k = 0
        earliest_start[j][k] = 0
        for i in range(n):
            if reach[i][j]:
                earliest_start[j][k] = max(earliest_start[j][k], earliest_start[i][k] + durations[i])
                while earliest_start[j][k] > c - durations[j]:
                    ip1[j][k] = 1
                    k += 1
                    if k >= m:
                        return None, None
                    earliest_start[j][k] = max(0, earliest_start[i][k] + durations[i])
                if earliest_start[j][k] <= c - durations[j]:
                    for t in range(earliest_start[j][k]):
                        ip2[j][k][t] = 1

    for j in reversed(topo):
        k = m - 1
        latest_start[j][k] = c - durations[j]
        for i in range(n):
            if reach[j][i]:
                latest_start[j][k] = min(latest_start[j][k], latest_start[i][k] - durations[j])
                while latest_start[j][k] < 0:
                    ip1[j][k] = 1
                    k -= 1
                    if k < 0:
                        return None, None
                    latest_start[j][k] = min(c - durations[j], latest_start[i][k] - durations[j])
                if latest_start[j][k] >= 0:
                    for t in range(latest_start[j][k] + 1, c):
                        ip2[j][k][t] = 1

    for j in range(n):
        if all(ip1[j][k] == 1 for k in range(m)):
            return None, None
    return ip1, ip2


def build_cse_cnf(
    instance: dict,
    deadline: Optional[float] = None,
) -> tuple[Optional[CNF], IDPool, dict, tuple[int, int]]:
    """Build Kieu et al.'s Compact SAT Encoding (CSE) feasibility CNF.

    Returns (None, vpool, meta, (lb, ub)) if deadline expires while constructing clauses.
    """
    n, m, c, dur_map, w_map, edges = _normalize_instance(instance)
    durations = [dur_map[i] for i in range(1, n + 1)]
    weights = [w_map[i] for i in range(1, n + 1)]
    total_energy = sum(d * w for d, w in zip(durations, weights))
    lb = max(max(weights), math.ceil(total_energy / c))
    ub = sum(sorted(weights, reverse=True)[: min(m, n)])

    base_meta = {"n": n, "m": m, "c": c, "durations": durations, "weights": weights}

    if any(d > c for d in durations) or sum(durations) > m * c:
        cnf = CNF()
        cnf.append([])
        return cnf, IDPool(), base_meta, (lb, ub)

    topo, closure_edges, reach = _toposort_and_closure(n, edges)
    if topo is None or closure_edges is None or reach is None:
        cnf = CNF()
        cnf.append([])
        return cnf, IDPool(), base_meta, (lb, ub)

    ip1, ip2 = _compute_cse_pruning(n, m, c, durations, topo, reach)
    if ip1 is None or ip2 is None:
        cnf = CNF()
        cnf.append([])
        return cnf, IDPool(), base_meta, (lb, ub)

    vpool = IDPool()
    x = [[vpool.id(("X", j, k)) for k in range(m)] for j in range(n)]
    a = [[vpool.id(("A", j, t)) for t in range(c)] for j in range(n)]
    s = [[vpool.id(("S", j, t)) for t in range(c - durations[j] + 1)] for j in range(n)]

    cnf = CNF()
    r_vars: dict[tuple[int, int], int] = {}
    t_vars: dict[tuple[int, int], int] = {}

    def get_r(task: int, k: int) -> int:
        key = (task, k)
        if key not in r_vars:
            r_vars[key] = vpool.id(("R", task, k))
        return r_vars[key]

    def get_t(task: int, t: int) -> int:
        key = (task, t)
        if key not in t_vars:
            t_vars[key] = vpool.id(("T", task, t))
        return t_vars[key]

    # Sequential-counter station assignment & cross-station precedence (#1, #2, #3).
    for j in range(n):
        if m == 1:
            cnf.append([x[j][0]])
            continue
        r_vars[(j, 0)] = x[j][0]
        for k in range(1, m - 1):
            if ip1[j][k] == 1:
                r_vars[(j, k)] = get_r(j, k - 1)
            else:
                r_prev = get_r(j, k - 1)
                r_cur = get_r(j, k)
                xk = x[j][k]
                cnf.append([-r_prev, r_cur])
                cnf.append([-xk, r_cur])
                cnf.append([-xk, -r_prev])
                cnf.append([xk, r_prev, -r_cur])
        if ip1[j][m - 1] == 1:
            cnf.append([get_r(j, m - 2)])
        else:
            r_last = get_r(j, m - 2)
            x_last = x[j][m - 1]
            cnf.append([r_last, x_last])
            cnf.append([-r_last, -x_last])

    for i, j in closure_edges:
        for k in range(m - 1):
            if ip1[i][k + 1] == 1:
                continue
            cnf.append([-get_r(j, k), -x[i][k + 1]])

    # Sequential-counter start-time EXO staircase (#4, #5, #6).
    for j in range(n):
        last_t = c - durations[j]
        if last_t == 0:
            cnf.append([s[j][0]])
        else:
            t_vars[(j, 0)] = s[j][0]
            for t in range(1, last_t):
                t_prev = get_t(j, t - 1)
                t_cur = get_t(j, t)
                st = s[j][t]
                cnf.append([-t_prev, t_cur])
                cnf.append([-st, t_cur])
                cnf.append([-st, -t_prev])
                cnf.append([st, t_prev, -t_cur])
            t_last = get_t(j, last_t - 1)
            s_last = s[j][last_t]
            cnf.append([t_last, s_last])
            cnf.append([-t_last, -s_last])

    # Slot-indexed same-station non-overlap (#7).
    for i in range(n - 1):
        if _check_deadline(deadline):
            return None, vpool, base_meta, (lb, ub)
        for j in range(i + 1, n):
            for k in range(m):
                if ip1[i][k] == 1 or ip1[j][k] == 1:
                    continue
                neg_xik = -x[i][k]
                neg_xjk = -x[j][k]
                for t in range(c):
                    cnf.append([neg_xik, neg_xjk, -a[i][t], -a[j][t]])

    # Activity link (#8) and long-task unit active slots (#12).
    for j in range(n):
        dur_j = durations[j]
        long_task = dur_j >= c / 2
        forced_lo = c - dur_j
        for t in range(c - dur_j + 1):
            st = s[j][t]
            for offset in range(dur_j):
                slot = t + offset
                if long_task and forced_lo <= slot < dur_j:
                    continue
                cnf.append([-st, a[j][slot]])
        if long_task:
            for slot in range(forced_lo, dur_j):
                cnf.append([a[j][slot]])

    # Sequential-counter same-station precedence (#9).
    for i, j in closure_edges:
        dur_i = durations[i]
        dur_j = durations[j]
        for k in range(m):
            if ip1[i][k] == 1 or ip1[j][k] == 1:
                continue
            neg_xik = -x[i][k]
            neg_xjk = -x[j][k]
            if dur_i + dur_j > c:
                cnf.append([neg_xik, neg_xjk])
                continue
            left_bound = dur_i - 1
            right_bound = c - dur_j
            if right_bound > 0:
                cnf.append([neg_xik, neg_xjk, -get_t(j, left_bound)])
            for t in range(left_bound + 1, right_bound):
                t_i = t - dur_i + 1
                cnf.append([neg_xik, neg_xjk, -get_t(j, t), -s[i][t_i]])
            tail_end = right_bound - dur_i + 1
            for t in range(max(0, tail_end), c - dur_i + 1):
                if right_bound - 1 >= 0:
                    cnf.append([neg_xik, neg_xjk, -s[i][t], -get_t(j, right_bound - 1)])

    # Station and station-start pruning clauses (#10, #11).
    for j in range(n):
        for k in range(m):
            if ip1[j][k] == 1:
                cnf.append([-x[j][k]])
                continue
            for t in range(c - durations[j] + 1):
                if ip2[j][k][t] == 1:
                    cnf.append([-x[j][k], -s[j][t]])

    meta = {
        "n": n,
        "m": m,
        "c": c,
        "durations": durations,
        "weights": weights,
        "x": x,
        "a": a,
        "s": s,
    }
    return cnf, vpool, meta, (lb, ub)


def _decode_cse_model(model: list[int], meta: dict) -> tuple[dict, list[set[int]]]:
    """Decode schedule strictly from X_{j,k} and S_{j,t} (0-indexed to 1-indexed contract)."""
    true_lits = {lit for lit in model if lit > 0}
    n, m, c = meta["n"], meta["m"], meta["c"]
    durations, weights = meta["durations"], meta["weights"]
    x, s = meta["x"], meta["s"]

    stations: list[int] = []
    starts: list[int] = []
    profile = [0] * c
    active_by_slot: list[set[int]] = [set() for _ in range(c)]

    for j in range(n):
        st = next(k for k in range(m) if x[j][k] in true_lits)
        start_t = next(t for t in range(c - durations[j] + 1) if s[j][t] in true_lits)
        stations.append(st + 1)
        starts.append(start_t)
        w_j = weights[j]
        for tau in range(start_t, start_t + durations[j]):
            profile[tau] += w_j
            active_by_slot[tau].add(j)

    peak = max(profile) if profile else 0
    peak_sets: list[set[int]] = []
    seen: set[frozenset[int]] = set()
    for tau in range(c):
        if profile[tau] >= peak and active_by_slot[tau]:
            key = frozenset(active_by_slot[tau])
            if key not in seen:
                seen.add(key)
                peak_sets.append(active_by_slot[tau])

    return {"station": stations, "start_time": starts, "peak_power": peak}, peak_sets


def solve(
    instance: dict,
    timeout_sec: Optional[float] = 300.0,
    seed: Optional[int] = None,
    threads: int = 1,
    report_incumbent: Optional[Callable[[dict], None]] = None,
    solver_name: str = DEFAULT_SOLVER_NAME,
    warmup_iters: int = 10,
    **kwargs,
) -> dict:
    """Solve SALBP-3PM using Kieu et al.'s CSE_INC algorithm."""
    t0 = time.perf_counter()
    deadline = None if timeout_sec is None else t0 + timeout_sec

    def remaining_budget() -> Optional[float]:
        return None if deadline is None else deadline - time.perf_counter()

    if timeout_sec is not None and timeout_sec <= 0:
        n, m, c, dur_map, w_map, _ = _normalize_instance(instance)
        lb = max(max(w_map.values()), math.ceil(sum(dur_map[i] * w_map[i] for i in dur_map) / c))
        ub = sum(sorted(w_map.values(), reverse=True)[: min(m, n)])
        return _pack_result("UNKNOWN", "timeout", None, lb, ub, 0, 0, 0.0, 0.0, time.perf_counter() - t0, 0, solver_name, CONFIG_NAME)

    tb0 = time.perf_counter()
    cnf, vpool, meta, (lb, ub) = build_cse_cnf(instance, deadline=deadline)
    build_time = time.perf_counter() - tb0

    if cnf is None:
        return _pack_result("UNKNOWN", "timeout", None, lb, ub, vpool.top, 0, build_time, 0.0, time.perf_counter() - t0, 0, solver_name, CONFIG_NAME)

    total_vars = max(cnf.nv, vpool.top)
    total_clauses = len(cnf.clauses)
    if any(len(cl) == 0 for cl in cnf.clauses):
        return _pack_result("INFEASIBLE", "unsat_at_build", None, lb, ub, total_vars, total_clauses, build_time, 0.0, time.perf_counter() - t0, 1, solver_name, CONFIG_NAME)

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
                CONFIG_NAME,
            )
        )

    can_interrupt = solver_name in _INTERRUPTIBLE_SOLVERS
    n, c = meta["n"], meta["c"]
    weights = meta["weights"]
    a = meta["a"]

    solve_time = 0.0
    iterations = 0
    best_sol: Optional[dict] = None
    best_peak: Optional[int] = None

    with Solver(name=solver_name, bootstrap_with=cnf.clauses) as solver:
        rem = remaining_budget()
        if rem is not None and rem <= 0:
            return _pack_result("UNKNOWN", "timeout", None, lb, ub, total_vars, total_clauses, build_time, 0.0, time.perf_counter() - t0, 0, solver_name, CONFIG_NAME)

        iterations += 1
        ts0 = time.perf_counter()
        sat = _solve_call(solver, [], rem, can_interrupt)
        solve_time += time.perf_counter() - ts0
        if sat is None:
            return _pack_result("UNKNOWN", "timeout", None, lb, ub, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)
        if not sat:
            return _pack_result("INFEASIBLE", "core_unsat", None, lb, ub, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)

        best_sol, peak_sets = _decode_cse_model(solver.get_model(), meta)
        best_peak = best_sol["peak_power"]
        checkpoint(best_sol, lb, solve_time, iterations)
        if best_peak <= lb:
            return _pack_result("OPTIMAL", "lower_bound_reached", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)

        # Phase 1: CSE_INC warmup (up to 10 iterations blocking active task subsets on peak slots).
        if warmup_iters > 0:
            with Solver(name=solver_name, bootstrap_with=cnf.clauses) as test_solver:
                for tau in range(c):
                    for pset in peak_sets:
                        test_solver.add_clause([-a[j][tau] for j in pset])

                for _ in range(warmup_iters):
                    rem = remaining_budget()
                    if rem is not None and rem <= 0.02:
                        return _pack_result("FEASIBLE", "timeout", best_sol, lb, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)
                    iterations += 1
                    ts0 = time.perf_counter()
                    wsat = _solve_call(test_solver, [], rem, can_interrupt)
                    solve_time += time.perf_counter() - ts0
                    if wsat is None:
                        return _pack_result("FEASIBLE", "timeout", best_sol, lb, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)
                    if not wsat:
                        break
                    cur_sol, cur_sets = _decode_cse_model(test_solver.get_model(), meta)
                    if cur_sol["peak_power"] < best_peak:
                        best_sol = cur_sol
                        best_peak = cur_sol["peak_power"]
                        checkpoint(best_sol, lb, solve_time, iterations)
                        if best_peak <= lb:
                            return _pack_result("OPTIMAL", "lower_bound_reached", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)
                    for tau in range(c):
                        for pset in cur_sets:
                            test_solver.add_clause([-a[j][tau] for j in pset])

        # Phase 2: CSE_INC unary threshold + BinMerge PB encoding added incrementally to persistent solver.
        # u_vals = [lb+1 .. init_peak-1]. When [-u_vars[k]] is added, chain sets u_vars[k..init_peak-1]=False,
        # tightening sum w_j A_{j,tau} <= (init_peak - 1) - (init_peak - k) = k - 1.
        init_bound = best_peak - 1
        u_vals = list(range(lb + 1, best_peak))
        u_vars = {val: vpool.id(("cse_U", val)) for val in u_vals}

        t_pb0 = time.perf_counter()
        for idx in range(1, len(u_vals)):
            cl = [-u_vars[u_vals[idx]], u_vars[u_vals[idx - 1]]]
            solver.add_clause(cl)
            total_clauses += 1

        pos_tasks = [j for j in range(n) if weights[j] > 0]
        pos_weights = [weights[j] for j in pos_tasks]
        neg_u_lits = [-u_vars[val] for val in u_vals]
        neg_u_weights = [1] * len(u_vals)
        pb_rhs = init_bound

        if pos_tasks and sum(pos_weights) + len(u_vals) > pb_rhs:
            for tau in range(c):
                rem = remaining_budget()
                if rem is not None and rem <= 0.02:
                    build_time += time.perf_counter() - t_pb0
                    return _pack_result("FEASIBLE", "timeout", best_sol, lb, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)
                pb = PBEnc.leq(
                    lits=[a[j][tau] for j in pos_tasks] + neg_u_lits,
                    weights=pos_weights + neg_u_weights,
                    bound=pb_rhs,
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
                return _pack_result("FEASIBLE", "timeout", best_sol, lb, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)

            iterations += 1
            ts0 = time.perf_counter()
            sat = _solve_call(solver, [], rem, can_interrupt)
            solve_time += time.perf_counter() - ts0
            if sat is None:
                return _pack_result("FEASIBLE", "timeout", best_sol, lb, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)
            if not sat:
                return _pack_result("OPTIMAL", "incremental_unsat_proven", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)

            best_sol, _ = _decode_cse_model(solver.get_model(), meta)
            best_peak = best_sol["peak_power"]
            checkpoint(best_sol, lb, solve_time, iterations)
            if best_peak <= lb:
                return _pack_result("OPTIMAL", "lower_bound_reached", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)

            if best_peak in u_vars:
                solver.add_clause([-u_vars[best_peak]])
                total_clauses += 1
            else:
                return _pack_result("OPTIMAL", "lower_bound_reached", best_sol, best_peak, best_peak, total_vars, total_clauses, build_time, solve_time, time.perf_counter() - t0, iterations, solver_name, CONFIG_NAME)
