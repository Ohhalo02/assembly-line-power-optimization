"""Small-instance reference solver using explicit occupied time slots.

Independent of TV1 and of validation.py. Enumerates every station/start choice,
pruning only forbidden occupied slots, precedence and monotone incumbent power.
Never uses SAT, MaxSAT, PB encodings, or the target solver's helpers.
"""
from time import monotonic
from .contracts import Problem


def solve_exhaustive(problem: Problem, *, timeout_sec: float = 30.0, max_nodes: int = 2_000_000) -> dict:
    if problem.n > 5 or problem.c > 6 or problem.m > 3:
        raise ValueError("reference enumeration is restricted to n<=5, c<=6, m<=3")
    if timeout_sec <= 0 or max_nodes <= 0:
        raise ValueError("timeout_sec and max_nodes must be positive")
    began = monotonic()
    occupied = [[False] * problem.c for _ in range(problem.m)]
    power = [0] * problem.c
    assignments = {}
    best, solution, nodes = None, None, 0
    interrupted = None

    def visit(i):
        nonlocal best, solution, nodes, interrupted
        if monotonic() - began >= timeout_sec:
            interrupted = "timeout"
            return
        if nodes >= max_nodes:
            interrupted = "node_limit"
            return
        nodes += 1
        if i == problem.n + 1:
            peak = max(power)
            if best is None or peak < best:
                best = peak
                solution = {"station": {j: s + 1 for j, (s, b) in assignments.items()},
                            "start_time": {j: b for j, (s, b) in assignments.items()}}
            return
        duration, weight = problem.durations[i - 1], problem.weights[i - 1]
        for s in range(problem.m):
            for b in range(problem.c - duration + 1):
                slots = range(b, b + duration)
                if any(occupied[s][t] for t in slots):
                    continue
                assignments[i] = (s, b)
                allowed = True
                for u, v in problem.precedences:
                    if u in assignments and v in assignments:
                        su, bu = assignments[u]
                        sv, bv = assignments[v]
                        if su > sv or (su == sv and bu + problem.durations[u - 1] > bv):
                            allowed = False
                            break
                if allowed and (best is None or max(power[t] + (weight if t in slots else 0) for t in range(problem.c)) < best):
                    for t in slots:
                        occupied[s][t] = True
                        power[t] += weight
                    visit(i + 1)
                    for t in slots:
                        occupied[s][t] = False
                        power[t] -= weight
                del assignments[i]
                if interrupted:
                    return

    visit(1)
    complete = interrupted is None
    return dict(status=("OPTIMAL" if solution else "INFEASIBLE") if complete else ("FEASIBLE" if solution else "UNKNOWN"),
                stop_reason="enumeration_complete" if complete else interrupted,
                objective=best, solution=solution, complete=complete, nodes=nodes,
                total_time_sec=monotonic() - began)
