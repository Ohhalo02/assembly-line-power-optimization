"""Adversarial checks from scheduling semantics; no imports from TV1."""
import csv
import itertools
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from salbpm.contracts import Problem, load_problem, load_json
from salbpm.exhaustive import solve_exhaustive
from salbpm.validation import validate_schedule
from salbpm.experiments import audit_result, load_configs, run_matrix, run_one
from salbpm.summary import summarize

ROOT = Path(__file__).resolve().parents[1]


class ValidatorTests(unittest.TestCase):
    def setUp(self):
        self.problem = load_problem(ROOT / "instances/verification/01_plan_opt10.json")
        self.schedule = dict(station=[1, 2, 2, 3], start_time=[0, 0, 2, 2])

    def test_plan_profile_and_energy(self):
        report = validate_schedule(self.problem, self.schedule, objective=10)
        self.assertTrue(report.valid, report.errors)
        self.assertEqual(report.power_profile, (8, 8, 10, 10, 10))
        self.assertEqual(report.energy, 46)

    def test_end_is_exclusive(self):
        p = Problem(2, 1, 4, (2, 2), (3, 5), ((1, 2),))
        report = validate_schedule(p, dict(station=[1, 1], start_time=[0, 2]))
        self.assertTrue(report.valid)
        self.assertEqual(report.power_profile, (3, 3, 5, 5))

    def test_prec_different_stations_simultaneous(self):
        p = Problem(2, 2, 3, (3, 3), (4, 5), ((1, 2),))
        self.assertTrue(validate_schedule(p, dict(station=[1, 2], start_time=[0, 0])).valid)
        self.assertFalse(validate_schedule(p, dict(station=[2, 1], start_time=[0, 0])).valid)

    def test_same_station_reversed_precedence(self):
        p = Problem(2, 1, 4, (2, 2), (3, 5), ((1, 2),))
        self.assertFalse(validate_schedule(p, dict(station=[1, 1], start_time=[2, 0])).valid)

    def test_bad_assignments_and_claims(self):
        changes = [dict(station=[1, 1, 2, 3]), dict(start_time=[0, 0, 1, 2]),
                   dict(start_time=[0, 0, 3, 2]), dict(start_time=[0, -1, 2, 2]),
                   dict(station=[0, 2, 2, 3]), dict(station=[4, 2, 2, 3]),
                   dict(station={1: 1, 2: 2, 3: 2}), dict(station={1: 1, 2: 2, 3: 2, 4: 3, 5: 1}),
                   dict(start_time=[False, 0, 2, 2]), dict(start_time=[0.0, 0, 2, 2]),
                   dict(peak_power=9), dict(peak_power=10.0), dict(power_profile=[8, 8, 9, 9, 9])]
        for change in changes:
            with self.subTest(change=change):
                self.assertFalse(validate_schedule(self.problem, {**self.schedule, **change}).valid)
        self.assertFalse(validate_schedule(self.problem, self.schedule, objective=12).valid)

    def test_json_mapping_and_duplicate_keys(self):
        self.assertTrue(validate_schedule(self.problem, json.loads(json.dumps(self.schedule))).valid)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "duplicate.json"
            path.write_text('{"station":{"1":1,"1":2}}')
            with self.assertRaises(ValueError):
                load_json(path)

    def test_bad_problem_data_not_infeasible(self):
        for update in (dict(n=True), dict(durations=[0]), dict(weights=[-1]), dict(precedences=[[1, 2]])):
            with self.subTest(update=update), self.assertRaises(ValueError):
                Problem.from_dict(dict(n=1, m=1, c=3, durations=[1], weights=[1], **{}) | update)

    def test_stdlib_only_import(self):
        code = "import sys; sys.path.insert(0, 'src'); import salbpm.validation, salbpm.exhaustive; assert 'salbpm.sat' not in sys.modules; assert 'pysat' not in sys.modules"
        subprocess.run([sys.executable, "-S", "-c", code], cwd=ROOT, check=True)


class ReferenceTests(unittest.TestCase):
    def test_fixtures(self):
        for path in sorted((ROOT / "instances/verification").glob("*.json")):
            with self.subTest(instance=path.name):
                p, data = load_problem(path), load_json(path)
                reference = solve_exhaustive(p)
                self.assertTrue(reference["complete"])
                self.assertEqual(reference["status"], data["expected"]["status"])
                self.assertEqual(reference["objective"], data["expected"]["objective"])
                if reference["solution"]:
                    self.assertTrue(validate_schedule(p, reference["solution"], objective=reference["objective"]).valid)

    def test_oracle_vs_full_unpruned_cartesian_product(self):
        # Enumerate every schedule using the interval checker as a second route;
        # exercise both precedence directions, cycles, and all 2-task durations.
        for ds, edges in itertools.product(itertools.product((1, 2), repeat=2),
                                           ((), ((1, 2),), ((2, 1),), ((1, 2), (2, 1)))):
            p = Problem(2, 2, 3, ds, (2, 3), edges)
            objectives = []
            for stations in itertools.product((1, 2), repeat=2):
                for starts in itertools.product(*(range(4-d) for d in ds)):
                    report = validate_schedule(p, dict(station=list(stations), start_time=list(starts)))
                    if report.valid:
                        objectives.append(report.peak_power)
            reference = solve_exhaustive(p)
            self.assertEqual(reference["objective"], min(objectives) if objectives else None)
            self.assertEqual(reference["status"], "OPTIMAL" if objectives else "INFEASIBLE")

    def test_reference_limit_never_proves_infeasible(self):
        p = Problem(2, 2, 3, (1, 1), (2, 3))
        result = solve_exhaustive(p, max_nodes=1)
        self.assertFalse(result["complete"])
        self.assertEqual(result["status"], "UNKNOWN")
        with self.assertRaises(ValueError):
            solve_exhaustive(Problem(6, 1, 6, (1,)*6, (1,)*6))


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.problem = Problem(1, 1, 4, (2,), (7,))
        self.previous = os.environ.get("PYTHONPATH")
        os.environ["PYTHONPATH"] = str(ROOT) + os.pathsep + (self.previous or "")
        self.addCleanup(self.restore_environment)

    def restore_environment(self):
        if self.previous is None:
            os.environ.pop("PYTHONPATH", None)
        else:
            os.environ["PYTHONPATH"] = self.previous

    def run_fake(self, function, **kwargs):
        config = dict(name=function, callable=f"tests.runner_fixtures:{function}")
        return run_one(self.problem, config, self.root / function, **kwargs)

    def test_schedule_audit_and_configuration_passthrough(self):
        run = self.run_fake("good", seed=123, threads=2)
        self.assertEqual(run["status"], "OPTIMAL")
        self.assertTrue(run["validation"]["valid"])
        self.assertEqual(run["solver_result"]["metadata"], dict(seed_received=123, threads_received=2))
        self.assertTrue((self.root / "good/stdout.log").exists())
        self.assertEqual(self.run_fake("invalid")["status"], "ERROR")

    def test_hard_timeout_and_incumbent(self):
        unknown = self.run_fake("hang", timeout_sec=0.5)
        self.assertEqual(unknown["status"], "UNKNOWN")
        self.assertTrue(unknown["timed_out"])
        feasible = self.run_fake("incumbent_then_hang", timeout_sec=0.5)
        self.assertEqual(feasible["status"], "FEASIBLE")
        self.assertTrue(feasible["validation"]["valid"])
        self.assertLess(feasible["wall_time_sec"], 5)

    def test_crash_and_missing_dependency_are_errors(self):
        self.assertEqual(self.run_fake("crash")["stop_reason"], "worker_failed")
        result = run_one(self.problem, dict(name="missing", callable="nonexistent_salbpm_module:solve"), self.root / "missing")
        self.assertEqual(result["status"], "ERROR")
        self.assertEqual(result["stop_reason"], "missing_dependency")

    def test_invalid_optimality_and_bound_claims(self):
        good = dict(status="OPTIMAL", objective=7, solution=dict(station=[1], start_time=[0]))
        for change in (dict(solution=None), dict(objective=8), dict(lower_bound=8), dict(upper_bound=6),
                       dict(metadata={"rc2_cost": 9}), dict(metadata={"unary_sum": 9}),
                       dict(stop_reason="timeout"), dict(status="INFEASIBLE")):
            self.assertEqual(audit_result(self.problem, good | change)["status"], "ERROR")
        self.assertEqual(audit_result(self.problem, dict(status="INFEASIBLE", stop_reason="timeout"))["status"], "ERROR")

    def test_matrix_and_summary(self):
        config = [dict(name="good", callable="tests.runner_fixtures:good")]
        fixture = ROOT / "instances/verification/03_single_task.json"
        self.assertEqual(run_matrix([fixture], config, self.root / "matrix", repeats=2), 0)
        rows, conflicts = summarize(self.root / "matrix/results.csv", self.root / "summary")
        self.assertEqual(len(rows), 2)
        self.assertFalse(conflicts)
        with self.assertRaises(FileExistsError):
            run_matrix([fixture], config, self.root / "matrix")
        with (self.root / "summary/summary.csv").open() as stream:
            self.assertEqual(next(csv.DictReader(stream))["OPTIMAL"], "2")


class SummaryTests(unittest.TestCase):
    def test_conflicting_claims_and_errors_do_not_count_as_proved(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            rows = [dict(config="a", instance="case", instance_sha256="same", status=status,
                         objective=objective, wall_time_sec=0.2, valid=valid, result_path=str(index))
                    for index, (status, objective, valid) in enumerate([
                        ("OPTIMAL", 7, True), ("FEASIBLE", 6, True), ("ERROR", 0, False), ("UNKNOWN", "", "")])]
            with (root / "raw.csv").open("w", newline="") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
            _, conflicts = summarize(root / "raw.csv", root / "out")
            self.assertEqual(len(conflicts), 1)
            with (root / "out/summary.csv").open() as stream:
                row = next(csv.DictReader(stream))
                self.assertEqual((row["OPTIMAL"], row["UNKNOWN"], row["ERROR"]), ("1", "1", "1"))
            with (root / "out/by_instance.csv").open() as stream:
                row = next(csv.DictReader(stream))
                self.assertEqual(row["best_valid_objective"], "6")


if __name__ == "__main__":
    unittest.main()
