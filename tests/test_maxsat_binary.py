"""Verification and edge-case tests for Direct and Compact Binary MaxSAT solvers."""

from pathlib import Path
import unittest

from salbpm.contracts import load_problem
from salbpm.exhaustive import solve_exhaustive
from salbpm.maxsat_binary import solve_compact_binary_maxsat, solve_direct_binary_maxsat
from salbpm.validation import validate_schedule

ROOT = Path(__file__).resolve().parents[1]
VERIFICATION_DIR = ROOT / "instances" / "verification"


class TestBinaryMaxSAT(unittest.TestCase):
    def test_matches_exhaustive_oracle_on_all_verification_fixtures(self):
        fixtures = sorted(VERIFICATION_DIR.glob("*.json"))
        self.assertEqual(len(fixtures), 10)
        for solver_fn, cfg_name in (
            (solve_direct_binary_maxsat, "maxsat_bin_direct"),
            (solve_compact_binary_maxsat, "maxsat_bin_compact"),
        ):
            for path in fixtures:
                problem = load_problem(path)
                ref = solve_exhaustive(problem)
                with self.subTest(solver=cfg_name, fixture=path.name):
                    res = solver_fn(problem.to_dict(), timeout_sec=10.0)
                    self.assertEqual(res["config_name"], cfg_name)
                    self.assertEqual(res["status"], ref["status"])
                    self.assertEqual(res["objective"], ref["objective"])
                    if ref["status"] == "OPTIMAL":
                        report = validate_schedule(problem, res["solution"], objective=res["objective"])
                        self.assertTrue(report.valid, report.errors)
                        self.assertEqual(res["metadata"]["rc2_cost"], res["objective"])
                        self.assertEqual(res["metadata"]["binary_sum"], res["objective"])

    def test_power_of_two_ub_and_zero_weights(self):
        # UB = 8 is an exact power of 2, exercising bit_length=4 (UB'=15) and UB cap clamping.
        pow2_inst = {
            "name": "pow2_ub8",
            "n": 3,
            "m": 2,
            "c": 4,
            "durations": [2, 2, 2],
            "weights": [4, 4, 2],
            "precedences": [[1, 2]],
        }
        ref = solve_exhaustive(load_problem_from_dict(pow2_inst))
        for solver_fn in (solve_direct_binary_maxsat, solve_compact_binary_maxsat):
            res = solver_fn(pow2_inst, timeout_sec=5.0)
            self.assertEqual(res["status"], "OPTIMAL")
            self.assertEqual(res["objective"], ref["objective"])

        zero_inst = {
            "name": "all_zero_weights",
            "n": 2,
            "m": 2,
            "c": 3,
            "durations": [2, 2],
            "weights": [0, 0],
            "precedences": [[1, 2]],
        }
        for solver_fn in (solve_direct_binary_maxsat, solve_compact_binary_maxsat):
            res = solver_fn(zero_inst, timeout_sec=5.0)
            self.assertEqual(res["status"], "OPTIMAL")
            self.assertEqual(res["objective"], 0)

    def test_infeasible_and_zero_timeout_handling(self):
        infeas = {
            "name": "duration_exceeds_cycle",
            "n": 1,
            "m": 1,
            "c": 3,
            "durations": [4],
            "weights": [5],
            "precedences": [],
        }
        sample = load_problem(VERIFICATION_DIR / "01_plan_opt10.json").to_dict()
        for solver_fn in (solve_direct_binary_maxsat, solve_compact_binary_maxsat):
            self.assertEqual(solver_fn(infeas, timeout_sec=5.0)["status"], "INFEASIBLE")
            zero_res = solver_fn(sample, timeout_sec=0.0)
            self.assertEqual(zero_res["status"], "UNKNOWN")
            self.assertEqual(zero_res["stop_reason"], "timeout")

        with self.assertRaises(ValueError):
            solve_direct_binary_maxsat(sample, timeout_sec=5.0, solver_name="cadical195")


def load_problem_from_dict(data: dict):
    from salbpm.contracts import Problem
    return Problem.from_dict(data)


if __name__ == "__main__":
    unittest.main()
