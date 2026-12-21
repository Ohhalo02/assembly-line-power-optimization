"""Verification and edge-case tests for the compact order-encoded incremental SAT solver."""

from pathlib import Path
import unittest

from salbpm.contracts import load_problem
from salbpm.exhaustive import solve_exhaustive
from salbpm.sat import Instance as SatInstance
from salbpm.sat import build_core_feasibility_cnf
from salbpm.sat_compact import build_compact_cnf, solve
from salbpm.validation import validate_schedule

ROOT = Path(__file__).resolve().parents[1]
VERIFICATION_DIR = ROOT / "instances" / "verification"


class TestCompactOrderSAT(unittest.TestCase):
    def test_matches_exhaustive_oracle_on_all_verification_fixtures(self):
        fixtures = sorted(VERIFICATION_DIR.glob("*.json"))
        self.assertEqual(len(fixtures), 10)
        for backend in ("cadical195", "g42"):
            for path in fixtures:
                problem = load_problem(path)
                ref = solve_exhaustive(problem)
                with self.subTest(backend=backend, fixture=path.name):
                    res = solve(problem.to_dict(), timeout_sec=10.0, solver_name=backend)
                    self.assertEqual(res["status"], ref["status"])
                    self.assertEqual(res["objective"], ref["objective"])
                    if ref["status"] == "OPTIMAL":
                        report = validate_schedule(problem, res["solution"], objective=res["objective"])
                        self.assertTrue(report.valid, report.errors)

    def test_supports_zero_power_and_extra_stations(self):
        all_zero = {
            "name": "zero_weights",
            "n": 2,
            "m": 3,
            "c": 4,
            "durations": [2, 2],
            "weights": [0, 0],
            "precedences": [[1, 2]],
        }
        res_zero = solve(all_zero, timeout_sec=5.0)
        self.assertEqual(res_zero["status"], "OPTIMAL")
        self.assertEqual(res_zero["objective"], 0)

        mixed_zero = {
            "name": "mixed_zero_and_station_slack",
            "n": 3,
            "m": 4,
            "c": 3,
            "durations": [2, 1, 2],
            "weights": [0, 5, 4],
            "precedences": [[1, 2]],
        }
        res_mixed = solve(mixed_zero, timeout_sec=5.0)
        self.assertEqual(res_mixed["status"], "OPTIMAL")
        self.assertEqual(res_mixed["objective"], 5)

    def test_detects_infeasible_edge_cases(self):
        long_task = {"name": "long", "n": 1, "m": 2, "c": 3, "durations": [4], "weights": [2], "precedences": []}
        self.assertEqual(solve(long_task, timeout_sec=5.0)["status"], "INFEASIBLE")

        cycle = {"name": "cycle", "n": 2, "m": 2, "c": 4, "durations": [1, 1], "weights": [2, 3], "precedences": [[1, 2], [2, 1]]}
        self.assertEqual(solve(cycle, timeout_sec=5.0)["status"], "INFEASIBLE")

        window_conflict = {
            "name": "chain_too_deep_for_stations",
            "n": 3,
            "m": 2,
            "c": 3,
            "durations": [2, 2, 2],
            "weights": [1, 1, 1],
            "precedences": [[1, 2], [2, 3]],
        }
        self.assertEqual(solve(window_conflict, timeout_sec=5.0)["status"], "INFEASIBLE")

        tight_packing_infeas = {
            "name": "unlinked_capacity_violation",
            "n": 3,
            "m": 2,
            "c": 3,
            "durations": [2, 2, 2],
            "weights": [1, 2, 3],
            "precedences": [],
        }
        self.assertEqual(solve(tight_packing_infeas, timeout_sec=5.0)["status"], "INFEASIBLE")
        self.assertEqual(solve(tight_packing_infeas, timeout_sec=5.0, incremental=False)["status"], "INFEASIBLE")

    def test_timeout_and_incumbent_checkpoints(self):
        inst = load_problem(ROOT / "instances" / "main" / "mertens_c8_m5.json")
        res_zero = solve(inst.to_dict(), timeout_sec=0.0)
        self.assertEqual(res_zero["status"], "UNKNOWN")
        self.assertEqual(res_zero["stop_reason"], "timeout")

        checkpoints = []
        res_mertens = solve(inst.to_dict(), timeout_sec=10.0, report_incumbent=checkpoints.append)
        self.assertEqual(res_mertens["status"], "OPTIMAL")
        self.assertEqual(res_mertens["objective"], 147)
        self.assertGreaterEqual(len(checkpoints), 1)
        peaks = [cp["objective"] for cp in checkpoints]
        self.assertEqual(peaks, sorted(peaks, reverse=True))
        for cp in checkpoints:
            self.assertEqual(cp["status"], "FEASIBLE")
            self.assertTrue(validate_schedule(inst, cp["solution"], objective=cp["objective"]).valid)

    def test_interruptible_timeout_never_claims_infeasible_or_optimal(self):
        large = load_problem(ROOT / "instances" / "main" / "warnecke_c111_m14.json")
        res = solve(large.to_dict(), timeout_sec=0.05, solver_name="g42")
        self.assertIn(res["status"], ("UNKNOWN", "FEASIBLE"))
        self.assertEqual(res["stop_reason"], "timeout")

    def test_compact_encoding_reduces_core_clauses_on_mitchell(self):
        prob = load_problem(ROOT / "instances" / "pilot" / "mitchell_c15_m8.json")
        compact_cnf, _, _, _ = build_compact_cnf(prob.to_dict())
        baseline_inst = SatInstance(
            n=prob.n,
            m=prob.m,
            c=prob.c,
            durations=list(prob.durations),
            weights=list(prob.weights),
            precedences=list(prob.precedences),
            name=prob.name,
        )
        baseline_cnf, _ = build_core_feasibility_cnf(baseline_inst, amo_encoding="seqcounter")
        self.assertLess(len(compact_cnf.clauses) * 4, len(baseline_cnf.clauses))

    def test_ablation_variants_match_reference_optima(self):
        for fname, expected in (("01_plan_opt10.json", 10), ("02_zheng_opt9.json", 9)):
            prob = load_problem(VERIFICATION_DIR / fname)
            for kwargs, exp_cfg in (
                ({"use_windows": False}, "sat_order_no_win"),
                ({"use_windows": False, "incremental": False}, "sat_order_non_inc_no_win"),
                ({"incremental": False}, "sat_order_non_inc"),
                ({"incremental": False, "search_mode": "linear"}, "sat_order_lin"),
            ):
                with self.subTest(fixture=fname, variant=exp_cfg):
                    res = solve(prob.to_dict(), timeout_sec=10.0, **kwargs)
                    self.assertEqual(res["config_name"], exp_cfg)
                    self.assertEqual(res["status"], "OPTIMAL")
                    self.assertEqual(res["objective"], expected)
                    report = validate_schedule(prob, res["solution"], objective=res["objective"])
                    self.assertTrue(report.valid, report.errors)


if __name__ == "__main__":
    unittest.main()
