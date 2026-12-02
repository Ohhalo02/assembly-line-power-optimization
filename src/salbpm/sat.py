"""
SAT and MaxSAT models for the Simple Assembly Line Balancing Problem with
Power Peak Minimization (SALB3PM).

Contents:
1. Shared data structures (Instance, Solution, Result) and an independent validator.
2. Variable management via PySAT IDPool and analytical bounds (LB, UB).
3. Core feasibility SAT model with a configurable Exactly-One/AMO encoding
   (see AMO_ENCODINGS): sequential counter (default), pairwise, bitwise, ladder.
4. Solution decoder (tasks/stations 1-indexed, start times 0-indexed,
   active interval [b, b + t)).
5. Unary Partial MaxSAT model (PBEnc.leq + RC2).
6. Iterative SAT with PB power bounds (solver rebuilt at every iteration).
7. Exhaustive oracle for very small instances.

References:
- Zheng et al. (ICTAI 2024): "Optimizing Power Peaks in Simple Assembly Line
  Balancing through Maximum Satisfiability".
- Py et al. (2024): "Application of SAT to the Simple Assembly Line Balancing
  Problem with Power Peak Minimization".
- Gianessi et al. (2019): "Simple Assembly Line Balancing Problem with Power
  Peak Minimization".
"""

from __future__ import annotations

import math
import sys
import threading
import time
import types
from dataclasses import asdict, dataclass, field
from typing import Callable, Dict, List, Optional, Tuple

try:
    import six  # noqa: F401
except ModuleNotFoundError:
    _six = types.ModuleType("six")
    _six.moves = types.SimpleNamespace(range=range)
    _six.iteritems = lambda d: iter(d.items())
    _six.itervalues = lambda d: iter(d.values())
    _six.iterkeys = lambda d: iter(d.keys())
    sys.modules["six"] = _six
    sys.modules["six.moves"] = _six.moves

from pysat.card import CardEnc, EncType
from pysat.examples.rc2 import RC2
from pysat.formula import CNF, WCNF, IDPool
from pysat.pb import EncType as PBEncType
from pysat.pb import PBEnc
from pysat.solvers import Solver


STATUS_OPTIMAL = "OPTIMAL"
STATUS_FEASIBLE = "FEASIBLE"
STATUS_INFEASIBLE = "INFEASIBLE"
STATUS_UNKNOWN = "UNKNOWN"
STATUS_ERROR = "ERROR"

# Supported Exactly-One/AMO encodings and the short label used in config names.
AMO_ENCODINGS: Dict[str, int] = {
    "seqcounter": EncType.seqcounter,
    "sequential": EncType.seqcounter,
    "pairwise": EncType.pairwise,
    "bitwise": EncType.bitwise,
    "ladder": EncType.ladder,
}
AMO_SHORT_NAMES: Dict[str, str] = {
    "seqcounter": "seq",
    "sequential": "seq",
    "pairwise": "pw",
    "bitwise": "bw",
    "ladder": "ladder",
}

# Binary Merger (Manthey et al., KI 2014), the PB encoding used by Zheng et al.
# (ICTAI 2024, Sec. IV-A) through PySAT's PBEnc. It maintains GAC.
DEFAULT_PB_ENCODING = PBEncType.binmerge
DEFAULT_SAT_SOLVER = "cadical195"
DEFAULT_RC2_ORACLE = "g3"

# Conflict budget per solve_limited() call when a deadline is enforced.
# CaDiCaL in PySAT does not implement interrupt(), so time limits are enforced by
# repeatedly granting a small conflict budget and checking the wall clock.
_CONFLICT_CHUNK = 1000

# RC2 oracles whose PySAT binding lacks interrupt() support.
_NO_INTERRUPT_SOLVERS = ("cd", "cadical")


def _normalize_amo(amo_encoding: str) -> str:
    key = amo_encoding.lower()
    if key not in AMO_ENCODINGS:
        raise ValueError(
            f"Unsupported amo_encoding='{amo_encoding}'. Choose from {list(AMO_ENCODINGS.keys())}."
        )
    return key


def _remaining(deadline: Optional[float]) -> Optional[float]:
    return None if deadline is None else deadline - time.perf_counter()


def _solve_with_deadline(solver: Solver, deadline: Optional[float]) -> Optional[bool]:
    """
    Solve with an optional absolute deadline (time.perf_counter() scale).
    Returns True (SAT), False (UNSAT) or None (deadline reached, result unknown).
    Works for every PySAT backend, including CaDiCaL, by using conflict budgets.
    """
    if deadline is None:
        return solver.solve()
    while True:
        if time.perf_counter() >= deadline:
            return None
        solver.conf_budget(_CONFLICT_CHUNK)
        result = solver.solve_limited()
        if result is not None:
            return result


def _arm_rc2_timer(rc2: RC2, remaining: Optional[float]) -> Optional[threading.Timer]:
    """Start a timer that interrupts RC2 when the time budget is exhausted."""
    if remaining is None:
        return None
    timer = threading.Timer(max(0.0, remaining), rc2.interrupt)
    timer.daemon = True
    timer.start()
    return timer


def _is_int(value: object) -> bool:
    return type(value) is int


@dataclass
class Instance:
    """
    SALB3PM instance.
    - tasks are numbered 1..n, stations 1..m, time slots tau in {0, ..., c - 1};
    - durations / weights: dict {i: value} with keys exactly 1..n, or a list of length n;
    - precedences: list of pairs (i, j) meaning i precedes j.
    """
    n: int
    m: int
    c: int
    durations: Dict[int, int]
    weights: Dict[int, int]
    precedences: List[Tuple[int, int]] = field(default_factory=list)
    name: str = "unnamed_instance"

    def __init__(
        self,
        n: int,
        m: int,
        c: int,
        durations: Dict[int, int] | List[int],
        weights: Dict[int, int] | List[int],
        precedences: Optional[List[Tuple[int, int]]] = None,
        name: str = "unnamed_instance",
    ) -> None:
        self.n = int(n)
        self.m = int(m)
        self.c = int(c)
        if self.n < 0:
            raise ValueError(f"n must be non-negative, got {self.n}")
        self.durations = self._normalize_task_map(durations, "durations")
        self.weights = self._normalize_task_map(weights, "weights")
        self.precedences = [(int(u), int(v)) for u, v in (precedences or [])]
        for u, v in self.precedences:
            if not (1 <= u <= self.n and 1 <= v <= self.n):
                raise ValueError(f"Precedence ({u}, {v}) refers to a task outside 1..{self.n}")
        self.name = name

    def _normalize_task_map(self, data: Dict[int, int] | List[int], label: str) -> Dict[int, int]:
        if isinstance(data, (list, tuple)):
            if len(data) != self.n:
                raise ValueError(f"Expected {self.n} {label}, got {len(data)}")
            return {i + 1: int(data[i]) for i in range(self.n)}
        if isinstance(data, dict):
            normalized = {int(k): int(v) for k, v in data.items()}
            expected = set(range(1, self.n + 1))
            if set(normalized) != expected:
                missing = sorted(expected - set(normalized))
                extra = sorted(set(normalized) - expected)
                raise ValueError(f"{label} keys must be exactly 1..{self.n} (missing={missing}, extra={extra})")
            return normalized
        raise TypeError(f"{label} must be a dict or a list, got {type(data).__name__}")

    def feasible_start_times(self, i: int) -> List[int]:
        """Start-time window T_i = {0, ..., c - t_i}."""
        t_i = self.durations[i]
        if t_i > self.c or t_i <= 0:
            return []
        return list(range(0, self.c - t_i + 1))


@dataclass
class Solution:
    """
    Schedule of an SALB3PM instance:
    - station: {i: s_i}, s_i in 1..m
    - start_time: {i: b_i}, b_i in 0..c - t_i
    - power_profile: W_tau for tau = 0..c-1
    - peak_power: P_peak = max_tau W_tau
    """
    station: Dict[int, int]
    start_time: Dict[int, int]
    power_profile: List[int] = field(default_factory=list)
    peak_power: int = 0


@dataclass
class Result:
    """
    Common result returned by every solving method.
    - status: OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN | ERROR
    - stop_reason: e.g. "proved_optimal_unsat", "reached_lower_bound", "rc2_optimal", "timeout"
    - objective: best peak found (None if no schedule)
    - lower_bound / upper_bound: analytical LB / UB
    - config_name: e.g. "maxsat_unary_seq", "maxsat_unary_pw", "sat_iter_pb_seq"
    - num_vars / num_clauses: size of the last formula
    - iterations: number of SAT calls (1 for MaxSAT / feasibility)
    - metadata: extra information (convergence history, RC2 cost, ...)
    """
    status: str
    stop_reason: str
    objective: Optional[int]
    lower_bound: int
    upper_bound: int
    solution: Optional[Solution]
    build_time_sec: float
    solve_time_sec: float
    total_time_sec: float
    config_name: str
    num_vars: int = 0
    num_clauses: int = 0
    iterations: int = 0
    metadata: Dict[str, object] = field(default_factory=dict)


def compute_bounds(inst: Instance) -> Tuple[int, int]:
    """
    Analytical bounds on the optimal peak.
    - LB = max( max_i w_i, ceil( sum_i w_i * t_i / c ) )
    - UB = sum of the min(m, n) largest weights (at most min(m, n) tasks run
      simultaneously, one per station).
    """
    if inst.n == 0 or inst.m <= 0 or inst.c <= 0:
        return 0, 0

    max_w = max(inst.weights.values())
    total_energy = sum(inst.weights[i] * inst.durations[i] for i in range(1, inst.n + 1))
    lb = max(max_w, math.ceil(total_energy / inst.c))

    k = min(inst.m, inst.n)
    ub = sum(sorted(inst.weights.values(), reverse=True)[:k])
    return lb, ub


class SALB3PMVariableManager:
    """
    Boolean variable IDs through a shared PySAT IDPool, so that primary variables
    (X, B, A, U) never collide with auxiliary variables created by CardEnc / PBEnc.
    """

    def __init__(self, inst: Instance, vpool: Optional[IDPool] = None) -> None:
        self.inst = inst
        self.vpool = vpool if vpool is not None else IDPool()
        self.num_primary_vars = 0
        self.num_aux_card_vars = 0
        self.component_clauses: Dict[str, int] = {}

    def x(self, i: int, s: int) -> int:
        """X_{i,s} = 1 iff task i is assigned to station s."""
        return self.vpool.id(("X", i, s))

    def b(self, i: int, u: int) -> int:
        """B_{i,u} = 1 iff task i starts at time u (u in 0..c-t_i)."""
        return self.vpool.id(("B", i, u))

    def a(self, i: int, tau: int) -> int:
        """A_{i,tau} = 1 iff task i is active at time slot tau (tau in 0..c-1)."""
        return self.vpool.id(("A", i, tau))

    def u(self, j: int) -> int:
        """U_j = 1 iff the peak bound is >= j (j in 1..UB)."""
        return self.vpool.id(("U", j))


def build_core_feasibility_cnf(
    inst: Instance,
    amo_encoding: str = "seqcounter",
    vm: Optional[SALB3PMVariableManager] = None,
) -> Tuple[CNF, SALB3PMVariableManager]:
    """
    Core feasibility CNF (hard clauses that characterise valid schedules):
      (C1) Exactly-One over X_{i,s} (stations) and over B_{i,u}, u in T_i (start times).
      (C2) Bidirectional link: A_{i,tau} <-> OR_{u in T_i : u <= tau < u + t_i} B_{i,u}.
      (C3) No overlap on a station: ~X_{i,s} v ~X_{j,s} v ~A_{i,tau} v ~A_{j,tau}.
      (C4) Precedence across stations: for (i, j) in P forbid s_i > s_j.
      (C5) Precedence on the same station: for (i, j) in P forbid start pairs
           (u, v) with v < u + t_i: ~X_{i,s} v ~X_{j,s} v ~B_{i,u} v ~B_{j,v}.
    """
    enc_type = AMO_ENCODINGS[_normalize_amo(amo_encoding)]

    if vm is None:
        vm = SALB3PMVariableManager(inst)
    cnf = CNF()

    if inst.n > 0 and (inst.m <= 0 or inst.c <= 0):
        cnf.append([])
        return cnf, vm

    for i in range(1, inst.n + 1):
        for s in range(1, inst.m + 1):
            vm.x(i, s)
    for i in range(1, inst.n + 1):
        for u in inst.feasible_start_times(i):
            vm.b(i, u)
    for i in range(1, inst.n + 1):
        for tau in range(inst.c):
            vm.a(i, tau)
    vm.num_primary_vars = vm.vpool.top

    stats: Dict[str, int] = {}
    vm.component_clauses = stats

    # (C1) Exactly one station and exactly one start time in T_i.
    for i in range(1, inst.n + 1):
        valid_starts = inst.feasible_start_times(i)
        if not valid_starts:
            cnf.append([])
            return cnf, vm

        station_lits = [vm.x(i, s) for s in range(1, inst.m + 1)]
        cnf.extend(CardEnc.equals(lits=station_lits, bound=1, vpool=vm.vpool, encoding=enc_type).clauses)

        start_lits = [vm.b(i, u) for u in valid_starts]
        cnf.extend(CardEnc.equals(lits=start_lits, bound=1, vpool=vm.vpool, encoding=enc_type).clauses)

    stats["assign"] = len(cnf.clauses)
    vm.num_aux_card_vars = vm.vpool.top - vm.num_primary_vars

    # (C2) A_{i,tau} <-> OR of the covering start variables.
    # For t_i <= c and tau in 0..c-1 the covering set
    # {max(0, tau - t_i + 1), ..., min(tau, c - t_i)} is never empty.
    for i in range(1, inst.n + 1):
        t_i = inst.durations[i]
        valid_starts = inst.feasible_start_times(i)
        for tau in range(inst.c):
            covering_starts = [u for u in valid_starts if u <= tau < u + t_i]
            a_lit = vm.a(i, tau)
            for u in covering_starts:
                cnf.append([-vm.b(i, u), a_lit])
            cnf.append([-a_lit] + [vm.b(i, u) for u in covering_starts])

    stats["link"] = len(cnf.clauses) - stats["assign"]
    mark = len(cnf.clauses)

    # (C3) No overlap between two tasks on the same station.
    for i in range(1, inst.n + 1):
        for j in range(i + 1, inst.n + 1):
            for s in range(1, inst.m + 1):
                neg_xi_s = -vm.x(i, s)
                neg_xj_s = -vm.x(j, s)
                for tau in range(inst.c):
                    cnf.append([neg_xi_s, neg_xj_s, -vm.a(i, tau), -vm.a(j, tau)])

    stats["overlap"] = len(cnf.clauses) - mark
    mark = len(cnf.clauses)

    # (C4) Precedence across stations.
    for i, j in inst.precedences:
        if i == j:
            cnf.append([])
            return cnf, vm
        for s_i in range(1, inst.m + 1):
            for s_j in range(1, s_i):
                cnf.append([-vm.x(i, s_i), -vm.x(j, s_j)])

    stats["prec_station"] = len(cnf.clauses) - mark
    mark = len(cnf.clauses)

    # (C5) Precedence on the same station: j may start only after i has finished.
    # Py et al. (constraint 9) and Zheng et al. (constraint 4) forbid only u > v and
    # rely on (C3) for the rest; v < u + t_i encodes the condition directly.
    for i, j in inst.precedences:
        t_i = inst.durations[i]
        starts_i = inst.feasible_start_times(i)
        starts_j = inst.feasible_start_times(j)
        for s in range(1, inst.m + 1):
            neg_xi_s = -vm.x(i, s)
            neg_xj_s = -vm.x(j, s)
            for u in starts_i:
                neg_bi_u = -vm.b(i, u)
                for v in starts_j:
                    if v < u + t_i:
                        cnf.append([neg_xi_s, neg_xj_s, neg_bi_u, -vm.b(j, v)])

    stats["prec_time"] = len(cnf.clauses) - mark
    return cnf, vm


def decode_solution(
    inst: Instance,
    model: List[int],
    vm: SALB3PMVariableManager,
) -> Solution:
    """
    Decode a Boolean model into a Solution: the unique true X_{i,s} and B_{i,u} of each
    task give s_i and b_i; the power profile is recomputed from (s, b), independently
    of the A variables.
    """
    true_lits = {lit for lit in model if lit > 0}

    station_map: Dict[int, int] = {}
    start_map: Dict[int, int] = {}

    for i in range(1, inst.n + 1):
        assigned_stations = [s for s in range(1, inst.m + 1) if vm.x(i, s) in true_lits]
        if len(assigned_stations) != 1:
            raise ValueError(
                f"Decoder error: Task {i} assigned to {len(assigned_stations)} stations: {assigned_stations}"
            )
        station_map[i] = assigned_stations[0]

        assigned_starts = [u for u in inst.feasible_start_times(i) if vm.b(i, u) in true_lits]
        if len(assigned_starts) != 1:
            raise ValueError(
                f"Decoder error: Task {i} has {len(assigned_starts)} start times: {assigned_starts}"
            )
        start_map[i] = assigned_starts[0]

    power_profile = compute_power_profile(inst, start_map)
    return Solution(
        station=station_map,
        start_time=start_map,
        power_profile=power_profile,
        peak_power=max(power_profile) if power_profile else 0,
    )


def compute_power_profile(inst: Instance, start_time: Dict[int, int]) -> List[int]:
    """W_tau = sum of w_i over tasks i with b_i <= tau < b_i + t_i, for tau = 0..c-1."""
    return [
        sum(
            inst.weights[i]
            for i in range(1, inst.n + 1)
            if start_time[i] <= tau < start_time[i] + inst.durations[i]
        )
        for tau in range(inst.c)
    ]


def validate_solution(inst: Instance, sol: Solution) -> Tuple[bool, List[str]]:
    """
    Independent schedule check:
    1. every task has an integer station in 1..m and an integer start time with
       0 <= b_i and b_i + t_i <= c;
    2. no two tasks on the same station overlap;
    3. precedences hold (s_i < s_j, or s_i == s_j and b_i + t_i <= b_j);
    4. the reported power profile and peak match the recomputed ones.
    Tasks on different stations may run at the same time.
    """
    errors: List[str] = []

    for i in range(1, inst.n + 1):
        if i not in sol.station:
            errors.append(f"Missing station assignment for task {i}.")
            continue
        if i not in sol.start_time:
            errors.append(f"Missing start_time assignment for task {i}.")
            continue

        s_i = sol.station[i]
        b_i = sol.start_time[i]
        t_i = inst.durations[i]

        if not _is_int(s_i):
            errors.append(f"Task {i}: station must be an int, got {type(s_i).__name__}.")
            continue
        if not _is_int(b_i):
            errors.append(f"Task {i}: start time must be an int, got {type(b_i).__name__}.")
            continue
        if not (1 <= s_i <= inst.m):
            errors.append(f"Task {i}: invalid station {s_i} (must be in 1..{inst.m}).")
        if b_i < 0:
            errors.append(f"Task {i}: negative start time {b_i}.")
        if b_i + t_i > inst.c:
            errors.append(
                f"Task {i}: finishes at {b_i + t_i} > cycle time {inst.c} (start={b_i}, duration={t_i})."
            )

    if errors:
        return False, errors

    for i in range(1, inst.n + 1):
        for j in range(i + 1, inst.n + 1):
            if sol.station[i] == sol.station[j]:
                bi, ti = sol.start_time[i], inst.durations[i]
                bj, tj = sol.start_time[j], inst.durations[j]
                if not (bi + ti <= bj or bj + tj <= bi):
                    errors.append(
                        f"Overlap on station {sol.station[i]} between task {i} [{bi}, {bi+ti}) and task {j} [{bj}, {bj+tj})."
                    )

    for i, j in inst.precedences:
        si, sj = sol.station[i], sol.station[j]
        bi, ti = sol.start_time[i], inst.durations[i]
        bj = sol.start_time[j]
        if si > sj:
            errors.append(f"Precedence ({i} < {j}) violated across stations: s_{i}={si} > s_{j}={sj}.")
        elif si == sj and bi + ti > bj:
            errors.append(
                f"Precedence ({i} < {j}) violated on same station {si}: b_{i}+t_{i}={bi+ti} > b_{j}={bj}."
            )

    recomputed_profile = compute_power_profile(inst, sol.start_time)
    recomputed_peak = max(recomputed_profile) if recomputed_profile else 0

    if list(sol.power_profile) != recomputed_profile:
        errors.append(
            f"Power profile mismatch: solution reports {list(sol.power_profile)}, recomputed is {recomputed_profile}."
        )
    if not _is_int(sol.peak_power) or sol.peak_power != recomputed_peak:
        errors.append(
            f"Peak power mismatch: solution reports {sol.peak_power!r}, recomputed is {recomputed_peak}."
        )

    return len(errors) == 0, errors


def solve_feasibility_sat(
    inst: Instance,
    amo_encoding: str = "seqcounter",
    solver_name: str = DEFAULT_SAT_SOLVER,
    timeout_sec: Optional[float] = None,
) -> Result:
    """Find any valid schedule with the core feasibility SAT model."""
    t0 = time.perf_counter()
    deadline = None if timeout_sec is None else t0 + timeout_sec
    amo_key = _normalize_amo(amo_encoding)
    lb, ub = compute_bounds(inst)
    cnf, vm = build_core_feasibility_cnf(inst, amo_encoding=amo_key)
    t_build = time.perf_counter() - t0

    config_name = f"sat_feasibility_{AMO_SHORT_NAMES[amo_key]}"

    def make_result(status, stop_reason, sol=None, t_solve=0.0):
        return Result(
            status=status,
            stop_reason=stop_reason,
            objective=sol.peak_power if sol is not None else None,
            lower_bound=lb,
            upper_bound=ub,
            solution=sol,
            build_time_sec=t_build,
            solve_time_sec=t_solve,
            total_time_sec=time.perf_counter() - t0,
            config_name=config_name,
            num_vars=cnf.nv,
            num_clauses=len(cnf.clauses),
            iterations=1,
        )

    if any(len(c) == 0 for c in cnf.clauses):
        return make_result(STATUS_INFEASIBLE, "unsat_at_build")

    rem = _remaining(deadline)
    if rem is not None and rem <= 0:
        return make_result(STATUS_UNKNOWN, "timeout")

    t_solve_start = time.perf_counter()
    with Solver(name=solver_name, bootstrap_with=cnf.clauses) as solver:
        is_sat = _solve_with_deadline(solver, deadline)
        model = solver.get_model() if is_sat else None
    t_solve = time.perf_counter() - t_solve_start

    if is_sat is None:
        return make_result(STATUS_UNKNOWN, "timeout", t_solve=t_solve)
    if not is_sat or model is None:
        return make_result(STATUS_INFEASIBLE, "unsat", t_solve=t_solve)

    sol = decode_solution(inst, model, vm)
    if sol.peak_power <= lb:
        return make_result(STATUS_OPTIMAL, "reached_lower_bound", sol, t_solve)
    return make_result(STATUS_FEASIBLE, "feasible_found", sol, t_solve)


def build_maxsat_unary_wcnf(
    inst: Instance,
    amo_encoding: str = "seqcounter",
    pb_encoding: int = DEFAULT_PB_ENCODING,
) -> Tuple[WCNF, SALB3PMVariableManager, int, int]:
    """
    Unary Partial MaxSAT model (Zheng et al. 2024, Sec. III-A):
    - hard: core feasibility clauses;
    - hard: U_j for j in 1..LB (lower bound);
    - hard: ~U_j v U_{j-1} for j in 2..UB (unary order);
    - hard, for every tau: sum_i w_i A_{i,tau} <= sum_j U_j, rewritten with
      U_j = 1 - ~U_j as sum_i w_i A_{i,tau} + sum_j ~U_j <= UB and encoded with PBEnc.leq;
    - soft: (~U_j) with weight 1 for j in 1..UB, so the RC2 cost equals sum_j U_j.
    """
    lb, ub = compute_bounds(inst)
    core_cnf, vm = build_core_feasibility_cnf(inst, amo_encoding=amo_encoding)

    wcnf = WCNF()
    for clause in core_cnf.clauses:
        wcnf.append(clause)

    if any(len(c) == 0 for c in core_cnf.clauses):
        return wcnf, vm, lb, ub

    u_lits = [vm.u(j) for j in range(1, ub + 1)]

    for j in range(1, min(lb, ub) + 1):
        wcnf.append([vm.u(j)])

    for j in range(2, ub + 1):
        wcnf.append([-vm.u(j), vm.u(j - 1)])

    neg_u_lits = [-lit for lit in u_lits]
    neg_u_weights = [1] * ub
    task_weights = [inst.weights[i] for i in range(1, inst.n + 1)]

    for tau in range(inst.c):
        a_tau_lits = [vm.a(i, tau) for i in range(1, inst.n + 1)]
        pb_cnf = PBEnc.leq(
            lits=a_tau_lits + neg_u_lits,
            weights=task_weights + neg_u_weights,
            bound=ub,
            vpool=vm.vpool,
            encoding=pb_encoding,
        )
        for clause in pb_cnf.clauses:
            wcnf.append(clause)

    for j in range(1, ub + 1):
        wcnf.append([-vm.u(j)], weight=1)

    return wcnf, vm, lb, ub


def solve_maxsat_unary(
    inst: Instance,
    amo_encoding: str = "seqcounter",
    pb_encoding: int = DEFAULT_PB_ENCODING,
    solver_name: str = DEFAULT_RC2_ORACLE,
    timeout_sec: Optional[float] = None,
) -> Result:
    """
    Solve SALB3PM with the Unary MaxSAT model and RC2.
    The time limit uses RC2.interrupt() + compute(expect_interrupt=True). RC2 is
    core-guided, so an interrupted run has no intermediate schedule and returns
    UNKNOWN (a timeout is never reported as INFEASIBLE).
    """
    t0 = time.perf_counter()
    deadline = None if timeout_sec is None else t0 + timeout_sec
    amo_key = _normalize_amo(amo_encoding)
    if timeout_sec is not None and solver_name.lower().startswith(_NO_INTERRUPT_SOLVERS):
        raise ValueError(
            f"RC2 oracle '{solver_name}' does not support interrupt(); "
            "choose another oracle (e.g. 'g3') when timeout_sec is set."
        )

    wcnf, vm, lb, ub = build_maxsat_unary_wcnf(inst=inst, amo_encoding=amo_key, pb_encoding=pb_encoding)
    t_build = time.perf_counter() - t0

    config_name = f"maxsat_unary_{AMO_SHORT_NAMES[amo_key]}"
    total_clauses = len(wcnf.hard) + len(wcnf.soft)

    def make_result(status, stop_reason, sol=None, t_solve=0.0, metadata=None):
        return Result(
            status=status,
            stop_reason=stop_reason,
            objective=sol.peak_power if sol is not None else None,
            lower_bound=lb,
            upper_bound=ub,
            solution=sol,
            build_time_sec=t_build,
            solve_time_sec=t_solve,
            total_time_sec=time.perf_counter() - t0,
            config_name=config_name,
            num_vars=wcnf.nv,
            num_clauses=total_clauses,
            iterations=1,
            metadata=metadata or {},
        )

    if any(len(c) == 0 for c in wcnf.hard):
        return make_result(STATUS_INFEASIBLE, "unsat_at_build")

    rem = _remaining(deadline)
    if rem is not None and rem <= 0:
        return make_result(STATUS_UNKNOWN, "timeout")

    t_solve_start = time.perf_counter()
    with RC2(wcnf, solver=solver_name) as rc2:
        timer = _arm_rc2_timer(rc2, _remaining(deadline))
        model = rc2.compute(expect_interrupt=True)
        if timer is not None:
            timer.cancel()
        interrupted = bool(getattr(rc2, "interrupted", False))
        rc2_cost = rc2.cost if model is not None else None
    t_solve = time.perf_counter() - t_solve_start

    if model is None and (interrupted or (deadline is not None and time.perf_counter() >= deadline)):
        return make_result(STATUS_UNKNOWN, "timeout", t_solve=t_solve)
    if model is None or rc2_cost is None:
        return make_result(STATUS_INFEASIBLE, "rc2_unsat", t_solve=t_solve)

    sol = decode_solution(inst, model, vm)

    # The optimal MaxSAT cost must equal the recomputed peak of the decoded schedule.
    true_set = {lit for lit in model if lit > 0}
    unary_sum = sum(1 for j in range(1, ub + 1) if vm.u(j) in true_set)
    if rc2_cost != sol.peak_power or unary_sum != sol.peak_power:
        raise AssertionError(
            f"MaxSAT cost consistency check failed: RC2 cost={rc2_cost}, "
            f"sum(U_j)={unary_sum}, recomputed peak={sol.peak_power}"
        )

    return make_result(
        STATUS_OPTIMAL,
        "rc2_optimal",
        sol,
        t_solve,
        metadata={
            "rc2_cost": rc2_cost,
            "unary_sum": unary_sum,
            "hard_clauses": len(wcnf.hard),
            "soft_clauses": len(wcnf.soft),
            "pb_encoding": pb_encoding,
            "rc2_oracle": solver_name,
        },
    )


def solve_iterative_sat_pb(
    inst: Instance,
    amo_encoding: str = "seqcounter",
    pb_encoding: int = DEFAULT_PB_ENCODING,
    solver_name: str = DEFAULT_SAT_SOLVER,
    timeout_sec: Optional[float] = None,
    report_incumbent: Optional[Callable[[dict], None]] = None,
) -> Result:
    """
    Iterative SAT with PB power bounds:
      1. Find a first valid schedule with peak P (UNSAT -> INFEASIBLE).
      2. If P <= LB, stop: OPTIMAL.
      3. Otherwise rebuild the solver with the core CNF plus, for every tau,
         sum_i w_i A_{i,tau} <= P - 1 (PBEnc.leq).
      4. SAT: keep the new schedule (peak <= P - 1) and repeat.
      5. UNSAT: the previous schedule (peak P) is OPTIMAL.
    A timeout is never treated as UNSAT: the best schedule so far is returned as
    FEASIBLE (or UNKNOWN when none was found).
    """
    t0 = time.perf_counter()
    deadline = None if timeout_sec is None else t0 + timeout_sec
    amo_key = _normalize_amo(amo_encoding)
    lb, ub = compute_bounds(inst)
    config_name = f"sat_iter_pb_{AMO_SHORT_NAMES[amo_key]}"

    total_build_time = 0.0
    total_solve_time = 0.0
    iterations = 0
    history: List[Dict[str, object]] = []

    best_sol: Optional[Solution] = None
    best_peak: Optional[int] = None
    last_nv = 0
    last_nclauses = 0

    task_weights = [inst.weights[i] for i in range(1, inst.n + 1)]

    def make_result(status, stop_reason):
        return Result(
            status=status,
            stop_reason=stop_reason,
            objective=best_peak,
            lower_bound=lb,
            upper_bound=ub,
            solution=best_sol,
            build_time_sec=total_build_time,
            solve_time_sec=total_solve_time,
            total_time_sec=time.perf_counter() - t0,
            config_name=config_name,
            num_vars=last_nv,
            num_clauses=last_nclauses,
            iterations=iterations,
            metadata={"history": history},
        )

    def checkpoint_incumbent() -> None:
        if report_incumbent is None or best_sol is None:
            return
        payload = asdict(make_result(STATUS_FEASIBLE, "timeout"))
        payload["solution"] = {
            "station": [best_sol.station[i] for i in range(1, inst.n + 1)],
            "start_time": [best_sol.start_time[i] for i in range(1, inst.n + 1)],
            "peak_power": best_sol.peak_power,
        }
        report_incumbent(payload)

    def timeout_result():
        return make_result(STATUS_FEASIBLE if best_sol is not None else STATUS_UNKNOWN, "timeout")

    # First iteration (target_bound=None) only checks feasibility;
    # later iterations tighten the bound to best_peak - 1.
    target_bound: Optional[int] = None

    while True:
        rem = _remaining(deadline)
        if rem is not None and rem <= 0:
            return timeout_result()

        tb0 = time.perf_counter()
        cnf, vm = build_core_feasibility_cnf(inst, amo_encoding=amo_key)
        last_nv = max(last_nv, cnf.nv)
        last_nclauses = max(last_nclauses, len(cnf.clauses))
        has_empty = any(len(c) == 0 for c in cnf.clauses)

        if target_bound is not None and not has_empty:
            for tau in range(inst.c):
                rem = _remaining(deadline)
                if rem is not None and rem <= 0.02:
                    total_build_time += time.perf_counter() - tb0
                    return timeout_result()
                a_tau_lits = [vm.a(i, tau) for i in range(1, inst.n + 1)]
                pb_cnf = PBEnc.leq(
                    lits=a_tau_lits,
                    weights=task_weights,
                    bound=target_bound,
                    vpool=vm.vpool,
                    encoding=pb_encoding,
                )
                cnf.extend(pb_cnf.clauses)
            has_empty = any(len(c) == 0 for c in cnf.clauses)

        tb = time.perf_counter() - tb0
        total_build_time += tb
        last_nv = max(last_nv, cnf.nv)
        last_nclauses = max(last_nclauses, len(cnf.clauses))

        # Building the PB constraints may itself exhaust the budget.
        rem = _remaining(deadline)
        if rem is not None and rem <= 0.02:
            return timeout_result()

        iterations += 1
        ts0 = time.perf_counter()
        if has_empty:
            is_sat: Optional[bool] = False
            model = None
        else:
            with Solver(name=solver_name, bootstrap_with=cnf.clauses) as solver:
                is_sat = _solve_with_deadline(solver, deadline)
                model = solver.get_model() if is_sat else None
        ts = time.perf_counter() - ts0
        total_solve_time += ts

        entry: Dict[str, object] = {
            "iter": iterations,
            "bound": target_bound,
            "build_sec": round(tb, 6),
            "solve_sec": round(ts, 6),
        }

        if is_sat is None:
            entry["result"] = "INTERRUPTED"
            history.append(entry)
            return timeout_result()

        if not is_sat or model is None:
            if best_sol is None:
                entry["result"] = "UNSAT"
                history.append(entry)
                return make_result(STATUS_INFEASIBLE, "unsat_initial")
            entry["result"] = "UNSAT_PROVED_OPTIMAL"
            history.append(entry)
            return make_result(STATUS_OPTIMAL, "proved_optimal_unsat")

        sol = decode_solution(inst, model, vm)
        if target_bound is not None and sol.peak_power > target_bound:
            raise AssertionError(
                f"Iterative SAT PB violation: decoded peak {sol.peak_power} > bound {target_bound}"
            )

        best_sol = sol
        best_peak = sol.peak_power
        entry["result"] = "SAT"
        entry["peak"] = best_peak
        history.append(entry)
        checkpoint_incumbent()

        if best_peak <= lb:
            return make_result(STATUS_OPTIMAL, "reached_lower_bound")

        target_bound = best_peak - 1


def solve_exhaustive_oracle(inst: Instance) -> Tuple[Optional[int], Optional[Solution]]:
    """
    Recursive exhaustive search, independent of SAT/MaxSAT, used to cross-check the
    models on very small instances (n <= 6).
    """
    best_peak: Optional[int] = None
    best_sol: Optional[Solution] = None

    station_assign: Dict[int, int] = {}
    start_assign: Dict[int, int] = {}

    def is_partial_valid(task_idx: int) -> bool:
        s_curr = station_assign[task_idx]
        b_curr = start_assign[task_idx]
        t_curr = inst.durations[task_idx]

        for prev in range(1, task_idx):
            if station_assign[prev] == s_curr:
                b_prev = start_assign[prev]
                t_prev = inst.durations[prev]
                if not (b_prev + t_prev <= b_curr or b_curr + t_curr <= b_prev):
                    return False

        for u, v in inst.precedences:
            if (u == task_idx and v <= task_idx) or (v == task_idx and u <= task_idx):
                su, sv = station_assign[u], station_assign[v]
                if su > sv:
                    return False
                if su == sv and start_assign[u] + inst.durations[u] > start_assign[v]:
                    return False
        return True

    def backtrack(task_idx: int) -> None:
        nonlocal best_peak, best_sol
        if task_idx > inst.n:
            profile = compute_power_profile(inst, start_assign)
            peak = max(profile) if profile else 0
            if best_peak is None or peak < best_peak:
                best_peak = peak
                best_sol = Solution(
                    station=dict(station_assign),
                    start_time=dict(start_assign),
                    power_profile=profile,
                    peak_power=peak,
                )
            return

        valid_starts = inst.feasible_start_times(task_idx)
        for s in range(1, inst.m + 1):
            station_assign[task_idx] = s
            for b in valid_starts:
                start_assign[task_idx] = b
                if is_partial_valid(task_idx):
                    backtrack(task_idx + 1)

    if inst.n == 0:
        return 0, Solution({}, {}, [0] * inst.c, 0)

    backtrack(1)
    return best_peak, best_sol
