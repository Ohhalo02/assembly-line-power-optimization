"""Verification and edge-case tests for Kieu et al.'s CSE_INC implementation."""

from pathlib import Path
import unittest

from salbpm.contracts import load_problem
from salbpm.cse_kieu import build_cse_cnf, solve
from salbpm.exhaustive import solve_exhaustive
from salbpm.validation import validate_schedule

ROOT = Path(__file__).resolve().parents[1]
VERIFICATION_DIR = ROOT / "instances" / "verification"


class TestCSEKieu(unittest.TestCase):
    def test_matches_exhaustive_oracle_on_all_verification_fixtures(self):
        fixtures = sorted(VERIFICATION_DIR.glob("*.json"))
        self.assertEqual(len(fixtures), 10)
        for path in fixtures:
            problem = load_problem(path)
            ref = solve_exhaustive(problem)
            with self.subTest(fixture=path.name):
                res = solve(problem.to_dict(), timeout_sec=10.0)
                self.assertEqual(res["status"], ref["status"])
                self.assertEqual(res["objective"], ref["objective"])
                if ref["status"] == "OPTIMAL":
                    report = validate_schedule(problem, res["solution"], objective=res["objective"])
                    self.assertTrue(report.valid, report.errors)

    def test_core_size_matches_cse_scale_on_mertens_c6_m6(self):
        prob = load_problem(ROOT / "instances" / "salbp3pm_std" / "01_easy_mertens_c6_m6.json")
        cnf, vpool, _, _ = build_cse_cnf(prob.to_dict())
        self.assertIsNotNone(cnf)
        self.assertEqual(vpool.top, 136)
        self.assertEqual(len(cnf.clauses), 811)

    def test_incumbent_and_timeout_semantics(self):
        prob = load_problem(ROOT / "instances" / "main" / "mertens_c8_m5.json")
        res_zero = solve(prob.to_dict(), timeout_sec=0.0)
        self.assertEqual(res_zero["status"], "UNKNOWN")
        self.assertEqual(res_zero["stop_reason"], "timeout")

        checkpoints = []
        res_opt = solve(prob.to_dict(), timeout_sec=10.0, report_incumbent=checkpoints.append)
        self.assertEqual(res_opt["status"], "OPTIMAL")
        self.assertEqual(res_opt["objective"], 147)
        self.assertGreaterEqual(len(checkpoints), 1)
        for cp in checkpoints:
            self.assertEqual(cp["status"], "FEASIBLE")
            self.assertTrue(validate_schedule(prob, cp["solution"], objective=cp["objective"]).valid)

    def test_variants_non_inc_no_win_and_linear_match_verification(self):
        from salbpm.sat_compact import solve as compact_solve

        for fname, expected in (("01_plan_opt10.json", 10), ("02_zheng_opt9.json", 9), ("08_infeasible_capacity.json", None)):
            prob = load_problem(VERIFICATION_DIR / fname)
            for kwargs, exp_cfg in (
                ({"use_windows": False, "incremental": False}, "sat_order_non_inc_no_win"),
                ({"use_windows": True, "incremental": False, "search_mode": "linear"}, "sat_order_lin"),
            ):
                with self.subTest(fixture=fname, variant=exp_cfg):
                    res = compact_solve(prob.to_dict(), timeout_sec=10.0, **kwargs)
                    self.assertEqual(res["config_name"], exp_cfg)
                    if expected is None:
                        self.assertEqual(res["status"], "INFEASIBLE")
                    else:
                        self.assertEqual(res["status"], "OPTIMAL")
                        self.assertEqual(res["objective"], expected)
                        self.assertTrue(validate_schedule(prob, res["solution"], objective=expected).valid)


if __name__ == "__main__":
    unittest.main()
