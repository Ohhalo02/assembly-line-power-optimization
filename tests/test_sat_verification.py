"""
Verification suite for the SAT/MaxSAT models in salbpm.sat.

Run with pytest (`pytest tests/test_sat_verification.py -s`) or directly
(`python tests/test_sat_verification.py`).

Covered checks:
1. The two literature examples:
   - Py et al. (2024): n=4, m=3, c=5, t=(5,2,3,3), w=(4,4,2,4),
     P={(1,2),(2,3),(3,4)} -> LB=10, UB=12, OPT=10.
   - Zheng et al. (2024, Fig. 1): n=4, m=3, c=5, t=(3,2,2,5), w=(4,3,4,2),
     P={(1,2),(1,3),(2,4),(3,4)} -> OPT=9.
2. Ten small instances (n <= 5, c <= 6, m <= 3, including infeasible ones), where
   MaxSAT Unary (sequential counter and pairwise), iterative SAT PB and the
   exhaustive oracle must agree.
3. Validator rules: overlap on a station, reversed precedence on the same station,
   reversed precedence across stations, tasks on different stations starting at 0,
   tasks exceeding the cycle, inconsistent power profile, non-integer values.
4. Closed-form encoding size formulas of each clause group.
5. Timeout semantics (a timeout is never reported as UNSAT / INFEASIBLE).
"""

import os
import sys
import time
from math import comb
from typing import List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

_SRC = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src"))
if _SRC not in sys.path:
    sys.path.insert(0, _SRC)

from pysat.examples.genhard import PHP  # noqa: E402
from pysat.solvers import Solver  # noqa: E402

from salbpm.sat import (  # noqa: E402
    AMO_ENCODINGS,
    STATUS_FEASIBLE,
    STATUS_INFEASIBLE,
    STATUS_OPTIMAL,
    STATUS_UNKNOWN,
    Instance,
    Solution,
    _solve_with_deadline,
    build_core_feasibility_cnf,
    compute_bounds,
    solve_exhaustive_oracle,
    solve_feasibility_sat,
    solve_iterative_sat_pb,
    solve_maxsat_unary,
    validate_solution,
)


def build_verification_suite() -> List[Instance]:
    """Two literature examples plus eight small instances (n <= 5, c <= 6, m <= 3)."""
    return [
        # Py et al. (2024): OPT = 10
        Instance(4, 3, 5, [5, 2, 3, 3], [4, 4, 2, 4], [(1, 2), (2, 3), (3, 4)], "StdEx1_Py2024_OPT10"),
        # Zheng et al. (2024), Fig. 1: OPT = 9
        Instance(4, 3, 5, [3, 2, 2, 5], [4, 3, 4, 2], [(1, 2), (1, 3), (2, 4), (3, 4)], "StdEx2_Zheng2024_OPT9"),
        # Shifting start times lowers the peak on two stations
        Instance(4, 2, 6, [3, 3, 2, 2], [5, 4, 6, 3], [(1, 2), (3, 4)], "Small3_ShiftPeak"),
        # Tight linear precedence chain on two stations
        Instance(4, 2, 5, [2, 2, 2, 3], [3, 7, 4, 5], [(1, 2), (2, 3), (3, 4)], "Small4_Chain2Stations"),
        # Fork-join precedence graph, 5 tasks, 3 stations
        Instance(5, 3, 6, [2, 3, 2, 2, 3], [6, 5, 4, 7, 3], [(1, 2), (1, 3), (2, 5), (3, 5), (4, 5)],
                 "Small5_ForkJoin5Tasks"),
        # Independent tasks: peaks avoided through idle time
        Instance(4, 3, 6, [2, 2, 2, 2], [8, 7, 6, 5], [], "Small6_NoPrecedence"),
        # Single station: tasks must run sequentially
        Instance(3, 1, 6, [2, 2, 2], [5, 9, 4], [(1, 2), (2, 3)], "Small7_SingleStation"),
        # Optimum requires idle time at the start of the cycle
        Instance(5, 2, 6, [2, 2, 2, 3, 2], [9, 8, 3, 7, 4], [(1, 3), (2, 5)], "Small8_IdleTimeOpt"),
        # Infeasible: total duration exceeds m * c under the precedence chain
        Instance(4, 2, 4, [3, 3, 2, 2], [4, 5, 3, 6], [(1, 2), (2, 3), (3, 4)], "Small9_Infeasible_Capacity"),
        # Infeasible: one task is longer than the cycle
        Instance(3, 2, 4, [2, 5, 2], [3, 6, 4], [(1, 2)], "Small10_Infeasible_DurationExceedsCycle"),
    ]


def test_mandatory_validator_rules() -> None:
    std1 = build_verification_suite()[0]

    # Tasks 1 and 2 start at 0 on different stations: valid, peak 10.
    valid_sol = Solution({1: 1, 2: 2, 3: 2, 4: 3}, {1: 0, 2: 0, 3: 2, 4: 2}, [8, 8, 10, 10, 10], 10)
    ok, errs = validate_solution(std1, valid_sol)
    assert ok, f"Valid schedule rejected: {errs}"

    # Overlap on station 2: task 2 [0,2) and task 3 [1,4).
    overlap_sol = Solution({1: 1, 2: 2, 3: 2, 4: 3}, {1: 0, 2: 0, 3: 1, 4: 2}, [8, 10, 10, 10, 8], 10)
    ok, errs = validate_solution(std1, overlap_sol)
    assert not ok and any("Overlap" in e for e in errs)

    # Reversed precedence 2 < 3 on the same station.
    rev_same = Solution({1: 1, 2: 2, 3: 2, 4: 3}, {1: 0, 2: 3, 3: 0, 4: 2}, [6, 6, 10, 12, 12], 12)
    ok, errs = validate_solution(std1, rev_same)
    assert not ok and any("Precedence" in e for e in errs)

    # Reversed precedence across stations: s_2 = 3 > s_3 = 2.
    rev_diff = Solution({1: 1, 2: 3, 3: 2, 4: 3}, {1: 0, 2: 0, 3: 0, 4: 2}, [10, 10, 10, 8, 8], 10)
    ok, errs = validate_solution(std1, rev_diff)
    assert not ok and any("across stations" in e for e in errs)

    # Task 4 ends at 6 > c = 5.
    exceed = Solution({1: 1, 2: 2, 3: 2, 4: 3}, {1: 0, 2: 0, 3: 2, 4: 3}, [8, 8, 6, 10, 10], 10)
    ok, errs = validate_solution(std1, exceed)
    assert not ok and any("cycle time" in e for e in errs)

    # Correct peak but wrong power profile.
    bad_profile = Solution({1: 1, 2: 2, 3: 2, 4: 3}, {1: 0, 2: 0, 3: 2, 4: 2}, [10, 8, 10, 10, 10], 10)
    ok, errs = validate_solution(std1, bad_profile)
    assert not ok and any("Power profile mismatch" in e for e in errs)

    # Non-integer station / start time.
    bad_type = Solution({1: 1, 2: 2.0, 3: 2, 4: 3}, {1: 0, 2: 0, 3: True, 4: 2}, [8, 8, 10, 10, 10], 10)
    ok, errs = validate_solution(std1, bad_type)
    assert not ok and any("must be an int" in e for e in errs)


def test_instance_input_validation() -> None:
    for bad in (
        lambda: Instance(3, 2, 5, {1: 2, 2: 2}, [1, 1, 1]),            # missing key 3
        lambda: Instance(2, 2, 5, {1: 2, 2: 2, 3: 1}, [1, 1]),         # extra key 3
        lambda: Instance(2, 2, 5, [1, 2], [1, 1], [(1, 3)]),            # precedence out of range
    ):
        try:
            bad()
        except ValueError:
            continue
        raise AssertionError("Invalid instance was accepted")


def test_benchmark_verification() -> None:
    """All methods on the 10 verification instances, cross-checked with the oracle."""
    header = (
        f"{'Instance Name':<40} | {'LB/UB':<7} | {'Oracle':<6} | "
        f"{'MaxSAT-Seq (V/C)':<18} | {'MaxSAT-PW (V/C)':<18} | {'IterSAT-PB (It)':<15}"
    )
    print()
    print(header)
    print("-" * len(header))

    for inst in build_verification_suite():
        lb, ub = compute_bounds(inst)
        oracle_opt, _ = solve_exhaustive_oracle(inst)

        res_feas = solve_feasibility_sat(inst, amo_encoding="seqcounter")
        res_ms_seq = solve_maxsat_unary(inst, amo_encoding="seqcounter")
        res_ms_pw = solve_maxsat_unary(inst, amo_encoding="pairwise")
        res_iter_pb = solve_iterative_sat_pb(inst, amo_encoding="seqcounter")

        for label, res in (("Feasibility", res_feas), ("MaxSAT-Seq", res_ms_seq),
                           ("MaxSAT-PW", res_ms_pw), ("IterSAT-PB", res_iter_pb)):
            if res.solution is not None:
                ok, errs = validate_solution(inst, res.solution)
                assert ok, f"[{inst.name}] {label} produced an invalid schedule: {errs}"

        if oracle_opt is None:
            for res in (res_feas, res_ms_seq, res_ms_pw, res_iter_pb):
                assert res.status == STATUS_INFEASIBLE, (inst.name, res.config_name, res.status)
            oracle_str = "UNSAT"
            ms_seq_str = f"UNSAT ({res_ms_seq.num_vars}/{res_ms_seq.num_clauses})"
            ms_pw_str = f"UNSAT ({res_ms_pw.num_vars}/{res_ms_pw.num_clauses})"
            iter_str = f"UNSAT (it={res_iter_pb.iterations})"
        else:
            for res in (res_ms_seq, res_ms_pw, res_iter_pb):
                assert res.status == STATUS_OPTIMAL and res.objective == oracle_opt, (
                    f"[{inst.name}] {res.config_name}: got {res.objective}, oracle={oracle_opt}"
                )
            oracle_str = f"OPT={oracle_opt}"
            ms_seq_str = f"{res_ms_seq.objective} ({res_ms_seq.num_vars}/{res_ms_seq.num_clauses})"
            ms_pw_str = f"{res_ms_pw.objective} ({res_ms_pw.num_vars}/{res_ms_pw.num_clauses})"
            iter_str = f"{res_iter_pb.objective} (it={res_iter_pb.iterations})"

        print(
            f"{inst.name:<40} | {f'{lb}/{ub}':<7} | {oracle_str:<6} | "
            f"{ms_seq_str:<18} | {ms_pw_str:<18} | {iter_str:<15}"
        )


def test_standard_examples() -> None:
    """Optimal schedules of the two literature examples."""
    expected = {"StdEx1_Py2024_OPT10": (10, 12, 10), "StdEx2_Zheng2024_OPT9": (8, 11, 9)}
    for inst in build_verification_suite()[:2]:
        res_ms = solve_maxsat_unary(inst, amo_encoding="seqcounter")
        res_it = solve_iterative_sat_pb(inst, amo_encoding="seqcounter")
        lb, ub, opt = expected[inst.name]
        assert (res_ms.lower_bound, res_ms.upper_bound) == (lb, ub)
        assert res_ms.objective == opt and res_ms.metadata["rc2_cost"] == opt
        assert res_it.status == STATUS_OPTIMAL and res_it.objective == opt

        sol = res_ms.solution
        print(f"\n{inst.name} (n={inst.n}, m={inst.m}, c={inst.c}): LB={lb}, UB={ub}, peak={sol.peak_power}")
        for i in range(1, inst.n + 1):
            b_i, t_i = sol.start_time[i], inst.durations[i]
            print(f"  task {i}: station {sol.station[i]}, [{b_i}, {b_i + t_i}), w={inst.weights[i]}")
        print(f"  profile: {sol.power_profile}")
        print(f"  iterative SAT PB ({res_it.stop_reason}): {res_it.metadata['history']}")


def test_amo_config_names() -> None:
    inst = build_verification_suite()[0]
    expected = {"seqcounter": "seq", "sequential": "seq", "pairwise": "pw", "bitwise": "bw", "ladder": "ladder"}
    assert set(expected) == set(AMO_ENCODINGS)
    for amo, short in expected.items():
        res_ms = solve_maxsat_unary(inst, amo_encoding=amo)
        res_it = solve_iterative_sat_pb(inst, amo_encoding=amo)
        assert res_ms.config_name == f"maxsat_unary_{short}", res_ms.config_name
        assert res_it.config_name == f"sat_iter_pb_{short}", res_it.config_name
        assert res_ms.objective == 10 and res_it.objective == 10


def test_encoding_size_formulas() -> None:
    """Counted clauses/variables of each core group match the closed-form formulas."""
    for inst in build_verification_suite()[:8]:
        n, m, c = inst.n, inst.m, inst.c
        T = {i: len(inst.feasible_start_times(i)) for i in range(1, n + 1)}
        exp_prim = n * m + sum(T.values()) + n * c
        exp_assign_pw = sum(2 + comb(m, 2) + comb(T[i], 2) for i in range(1, n + 1))
        exp_link = sum(T[i] * inst.durations[i] + c for i in range(1, n + 1))
        exp_overlap = comb(n, 2) * m * c
        exp_prec_st = len(inst.precedences) * comb(m, 2)
        exp_prec_t = sum(
            m * sum(1 for u in inst.feasible_start_times(i) for v in inst.feasible_start_times(j)
                    if v < u + inst.durations[i])
            for i, j in inst.precedences
        )
        for amo in ("pairwise", "seqcounter"):
            cnf, vm = build_core_feasibility_cnf(inst, amo_encoding=amo)
            st = vm.component_clauses
            assert vm.num_primary_vars == exp_prim
            assert st["link"] == exp_link and st["overlap"] == exp_overlap
            assert st["prec_station"] == exp_prec_st and st["prec_time"] == exp_prec_t
            if amo == "pairwise":
                assert st["assign"] == exp_assign_pw, (inst.name, st["assign"], exp_assign_pw)
                assert vm.num_aux_card_vars == 0
            assert sum(st.values()) == len(cnf.clauses)


def test_timeout_semantics() -> None:
    """A timeout is never turned into INFEASIBLE or OPTIMAL-by-UNSAT."""
    inst = build_verification_suite()[4]
    for fn in (solve_feasibility_sat, solve_iterative_sat_pb, solve_maxsat_unary):
        res = fn(inst, timeout_sec=1e-6)
        assert res.stop_reason == "timeout", (fn.__name__, res.stop_reason)
        assert res.status in (STATUS_FEASIBLE, STATUS_UNKNOWN), (fn.__name__, res.status)


def test_cadical_deadline_is_enforced() -> None:
    """CaDiCaL 1.5.3 has no interrupt(); the deadline must still stop the solver."""
    php = PHP(12)
    with Solver(name="cadical153", bootstrap_with=php.clauses) as solver:
        t0 = time.perf_counter()
        result = _solve_with_deadline(solver, t0 + 0.5)
        elapsed = time.perf_counter() - t0
    assert result is None, result
    assert elapsed < 3.0, elapsed


if __name__ == "__main__":
    test_mandatory_validator_rules()
    test_instance_input_validation()
    test_benchmark_verification()
    test_standard_examples()
    test_amo_config_names()
    test_encoding_size_formulas()
    test_timeout_semantics()
    test_cadical_deadline_is_enforced()
    print("\nAll checks passed.")
