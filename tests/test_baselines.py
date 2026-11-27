"""Check baseline objectives, schedule semantics and failure statuses."""

import copy
import importlib
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from salbpm.baselines import GurobiMIPSolver, CplexMIPSolver, CPSATSolver, CplexCPSolver
from salbpm.baselines.common import failure_result, power_bounds, prepare_instance


EXAMPLE_1 = {
    'name': 'zheng_fig1', 'n': 4, 'm': 3, 'c': 5,
    'tasks': [
        {'id': 1, 'duration': 3, 'power': 4},
        {'id': 2, 'duration': 2, 'power': 3},
        {'id': 3, 'duration': 2, 'power': 4},
        {'id': 4, 'duration': 5, 'power': 2},
    ],
    'precedences': [[1, 2], [1, 3], [2, 4], [3, 4]],
}
EXAMPLE_2 = {
    'name': 'py_ex2', 'n': 4, 'm': 3, 'c': 5,
    'tasks': [
        {'id': 1, 'duration': 5, 'power': 4},
        {'id': 2, 'duration': 2, 'power': 4},
        {'id': 3, 'duration': 3, 'power': 2},
        {'id': 4, 'duration': 3, 'power': 4},
    ],
    'precedences': [[1, 2], [2, 3], [3, 4]],
}
RESULT_KEYS = {
    'status', 'native_status', 'satisfiable', 'objective', 'best_bound', 'solution',
    'num_vars', 'num_constraints', 'encoding_time', 'solving_time', 'decode_time',
    'total_time', 'wall_total', 'solver_name',
}
SOLVERS = (GurobiMIPSolver, CplexMIPSolver, CPSATSolver, CplexCPSolver)
MODULES = ('gurobi_mip', 'cplex_mip', 'cp_sat', 'cplex_cp')


def tiny_instance(name, m, c, durations, powers, precedences=()):
    return {'name': name, 'n': len(durations), 'm': m, 'c': c,
            'tasks': [{'id': i + 1, 'duration': d, 'power': w} for i, (d, w) in enumerate(zip(durations, powers))],
            'precedences': [list(edge) for edge in precedences]}


def check_schedule(test, instance, result):
    # This check does not call the decoder or reuse its power calculation.
    schedule = result['solution']
    test.assertEqual(set(schedule), {'peak_power', 'assignments'})
    assignments = schedule['assignments']
    test.assertEqual(len(assignments), instance['n'])
    test.assertEqual(sorted(a['task'] for a in assignments), list(range(1, instance['n'] + 1)))
    by_task = {a['task']: a for a in assignments}
    tasks = {t['id']: t for t in instance['tasks']}
    for a in assignments:
        test.assertEqual(set(a), {'task', 'station', 'start'})
        test.assertEqual(type(a['station']), int)
        test.assertEqual(type(a['start']), int)
        test.assertTrue(1 <= a['station'] <= instance['m'])
        test.assertTrue(0 <= a['start'] <= instance['c'] - tasks[a['task']]['duration'])
    for index, a in enumerate(assignments):
        for b in assignments[index + 1:]:
            if a['station'] == b['station']:
                test.assertTrue(a['start'] + tasks[a['task']]['duration'] <= b['start']
                                or b['start'] + tasks[b['task']]['duration'] <= a['start'])
    for i, j in instance['precedences']:
        a, b = by_task[i], by_task[j]
        test.assertTrue(a['station'] < b['station'] or
                        (a['station'] == b['station'] and a['start'] + tasks[i]['duration'] <= b['start']))
    profile = [sum(tasks[a['task']]['power'] for a in assignments
                   if a['start'] <= tau < a['start'] + tasks[a['task']]['duration'])
               for tau in range(instance['c'])]
    test.assertEqual(max(profile), schedule['peak_power'])
    test.assertEqual(max(profile), result['objective'])


CASES = [
    ('example_1', EXAMPLE_1, 9),
    ('example_2', EXAMPLE_2, 10),
    ('cross_station', tiny_instance('cross_station', 2, 2, [2, 2], [3, 4], [(1, 2)]), 7),
    ('same_station', tiny_instance('same_station', 1, 4, [2, 2], [3, 4], [(1, 2)]), 4),
    ('capacity_infeasible', tiny_instance('capacity_infeasible', 1, 3, [2, 2], [3, 4]), None),
    ('duration_infeasible', tiny_instance('duration_infeasible', 2, 2, [3], [4]), None),
    ('cycle_infeasible', tiny_instance('cycle_infeasible', 2, 2, [1, 1], [2, 3], [(1, 2), (2, 1)]), None),
    ('more_stations', tiny_instance('more_stations', 3, 2, [1], [6]), 6),
    ('zero_power', tiny_instance('zero_power', 1, 2, [1, 1], [0, 0]), 0),
]
reordered = copy.deepcopy(EXAMPLE_2)
reordered['tasks'].reverse()
CASES.append(('reordered_tasks', reordered, 10))


class TestNativeBaselines(unittest.TestCase):
    pass


def native_test(solver_class, instance, expected):
    def test(self):
        original = copy.deepcopy(instance)
        result = solver_class().solve(instance, time_limit=30)
        self.assertEqual(set(result), RESULT_KEYS)
        self.assertEqual(instance, original)
        if result['status'] in ('MISSING_DEPENDENCY', 'LICENSE_LIMIT'):
            self.skipTest(f"{result['solver_name']}: {result['status']}: {result['native_status']}")
        if expected is None:
            self.assertEqual(result['status'], 'INFEASIBLE', result)
            self.assertIs(result['satisfiable'], False)
            self.assertIsNone(result['solution'])
            self.assertIsNone(result['objective'])
        else:
            self.assertEqual(result['status'], 'OPTIMAL', result)
            self.assertEqual(result['objective'], expected)
            self.assertIs(result['satisfiable'], True)
            self.assertAlmostEqual(result['best_bound'], expected, places=5)
            check_schedule(self, instance, result)
            for key in ('encoding_time', 'solving_time', 'decode_time'):
                self.assertGreater(result[key], 0)
            self.assertGreater(result['num_vars'], 0)
            self.assertGreater(result['num_constraints'], 0)
            if solver_class in (GurobiMIPSolver, CplexMIPSolver):
                n, m, c = instance['n'], instance['m'], instance['c']
                start_count = sum(c - t['duration'] + 1 for t in instance['tasks'])
                self.assertEqual(result['num_vars'], n*m + start_count + n*c + n*m*c + 1)
                self.assertEqual(result['num_constraints'], 2*n + m + n*c + len(instance['precedences'])*(m+1) + 3*n*m*c + m*c + c)
        self.assertAlmostEqual(result['total_time'], result['encoding_time'] + result['solving_time'])
        self.assertGreaterEqual(result['wall_total'], result['total_time'] + result['decode_time'])
    return test


for solver_class in SOLVERS:
    for case_name, instance, expected in CASES:
        setattr(TestNativeBaselines, f'test_{solver_class.__name__}_{case_name}', native_test(solver_class, instance, expected))


class TestFailureHandling(unittest.TestCase):
    def test_missing_optional_dependencies(self):
        for solver_class, module_name, dependency in zip(SOLVERS, MODULES, ('gp', 'Model', 'cp_model', 'CpoModel')):
            module = importlib.import_module(f'salbpm.baselines.{module_name}')
            with self.subTest(solver=solver_class.__name__), patch.object(module, dependency, None):
                result = solver_class().solve(EXAMPLE_1)
                self.assertEqual(set(result), RESULT_KEYS)
                self.assertEqual(result['status'], 'MISSING_DEPENDENCY')
                self.assertIsNone(result['satisfiable'])
                self.assertIsNone(result['solution'])

    def test_missing_cplex_native_runtime(self):
        module = importlib.import_module('salbpm.baselines.cplex_mip')
        with patch.object(module, 'cplex', None):
            self.assertEqual(CplexMIPSolver().solve(EXAMPLE_1)['status'], 'MISSING_DEPENDENCY')

    def test_license_errors_are_not_infeasibility(self):
        messages = ('Gurobi license expired', 'CPLEX Error 1016: promotional version problem size limits exceeded', 'licence unavailable')
        for message in messages:
            with self.subTest(message=message):
                result = failure_result('test', EXAMPLE_1, time.perf_counter(), RuntimeError(message))
                self.assertEqual(set(result), RESULT_KEYS)
                self.assertEqual(result['status'], 'LICENSE_LIMIT')
                self.assertIsNone(result['satisfiable'])

    def test_exceptions_return_results(self):
        for solver_class, module_name in zip(SOLVERS, MODULES):
            module = importlib.import_module(f'salbpm.baselines.{module_name}')
            with self.subTest(solver=solver_class.__name__), patch.object(module, 'prepare_instance', side_effect=ValueError('invalid input')):
                result = solver_class().solve(EXAMPLE_1)
                self.assertEqual(set(result), RESULT_KEYS)
                self.assertEqual(result['status'], 'ERROR')
                self.assertIsNone(result['satisfiable'])

    def test_zero_limit_has_no_optimality_claim(self):
        for solver_class in SOLVERS:
            with self.subTest(solver=solver_class.__name__):
                result = solver_class().solve(EXAMPLE_1, time_limit=0)
                self.assertEqual(result['status'], 'TIMEOUT')
                self.assertIsNone(result['satisfiable'])
                self.assertIsNone(result['solution'])

    def test_negative_limit_is_error(self):
        for solver_class in SOLVERS:
            with self.subTest(solver=solver_class.__name__):
                self.assertEqual(solver_class().solve(EXAMPLE_1, time_limit=-1)['status'], 'ERROR')

    def test_gurobi_cleanup_is_in_wall_total(self):
        module = importlib.import_module('salbpm.baselines.gurobi_mip')
        clock = [0.0]
        class Environment:
            def setParam(self, *args):
                pass
            def start(self):
                raise RuntimeError('environment setup failed')
            def dispose(self):
                clock[0] += 3.0
        with patch.object(module, 'gp', SimpleNamespace(Env=lambda **kwargs: Environment())), patch('time.perf_counter', side_effect=lambda: clock[0]):
            result = GurobiMIPSolver().solve(EXAMPLE_1)
        self.assertEqual(result['status'], 'ERROR')
        self.assertEqual(result['wall_total'], 3.0)

    def test_cplex_cleanup_is_in_wall_total(self):
        module = importlib.import_module('salbpm.baselines.cplex_mip')
        clock = [0.0]
        class Model:
            def __init__(self, **kwargs):
                pass
            def set_time_limit(self, value):
                raise RuntimeError('license unavailable')
            def end(self):
                clock[0] += 2.0
        with patch.object(module, 'Model', Model), patch.object(module, 'cplex', object()), patch('time.perf_counter', side_effect=lambda: clock[0]):
            result = CplexMIPSolver().solve(EXAMPLE_1)
        self.assertEqual(result['status'], 'LICENSE_LIMIT')
        self.assertEqual(result['wall_total'], 2.0)

    def test_cplex_cp_feasible_incumbent_status(self):
        module = importlib.import_module('salbpm.baselines.cplex_cp')
        class MockVarSol:
            def __init__(self, present, start=0):
                self._present = present
                self._start = start
            def is_present(self):
                return self._present
            def get_start(self):
                return self._start

        mock_sol = SimpleNamespace(
            is_solution=lambda: True,
            is_solution_optimal=lambda: False,
            get_solve_status=lambda: 'Feasible',
            get_stop_cause=lambda: 'SearchStoppedByLimit',
            get_objective_bound=lambda: 5.0,
            get_var_solution=lambda var: MockVarSol('_1' in getattr(var, 'name', '') if 'station' in getattr(var, 'name', '') else True, 0),
        )
        if module.CpoModel is not None:
            with patch.object(module.CpoModel, 'solve', return_value=mock_sol):
                result = CplexCPSolver().solve(EXAMPLE_1)
            self.assertEqual(result['status'], 'FEASIBLE')
            self.assertIs(result['satisfiable'], True)
            self.assertEqual(result['best_bound'], 5.0)
            self.assertIsNotNone(result['solution'])

    def test_cplex_cp_timeout_without_solution(self):
        module = importlib.import_module('salbpm.baselines.cplex_cp')
        mock_sol = SimpleNamespace(
            is_solution=lambda: False,
            is_solution_optimal=lambda: False,
            get_solve_status=lambda: 'Unknown',
            get_stop_cause=lambda: 'SearchStoppedByLimit',
            get_objective_bound=lambda: 4.0,
        )
        if module.CpoModel is not None:
            with patch.object(module.CpoModel, 'solve', return_value=mock_sol):
                result = CplexCPSolver().solve(EXAMPLE_1)
            self.assertEqual(result['status'], 'TIMEOUT')
            self.assertIsNone(result['satisfiable'])
            self.assertEqual(result['best_bound'], 4.0)
            self.assertIsNone(result['solution'])

    def test_invalid_task_ids_rejected(self):
        instance = copy.deepcopy(EXAMPLE_1)
        instance['tasks'][1]['id'] = 1
        with self.assertRaises(ValueError):
            prepare_instance(instance)

    def test_unknown_precedence_endpoint_rejected(self):
        instance = copy.deepcopy(EXAMPLE_1)
        instance['precedences'].append([1, 5])
        with self.assertRaises(ValueError):
            prepare_instance(instance)

    def test_boolean_station_count_rejected(self):
        instance = copy.deepcopy(EXAMPLE_1)
        instance['m'] = True
        with self.assertRaises(ValueError):
            prepare_instance(instance)

    def test_power_bounds_and_precedence_alias(self):
        self.assertEqual(power_bounds(EXAMPLE_2), (4, 12))
        self.assertEqual(power_bounds(tiny_instance('more_stations', 3, 2, [1], [6])), (6, 6))
        singular = {'n': 2, 'm': 1, 'c': 4, 'durations': [2, 2], 'powers': [3, 5], 'precedence': [[1, 2]]}
        self.assertEqual(prepare_instance(singular)['precedences'], [(1, 2)])

    def test_module_solve_tv3_adapter(self):
        inst_tv3 = {
            'name': 'tv3_adapter_test',
            'n': 4, 'm': 3, 'c': 5,
            'durations': [3, 2, 2, 5],
            'weights': [4, 3, 4, 2],
            'precedences': [[1, 2], [1, 3], [2, 4], [3, 4]],
        }
        for mod_name in ('cp_sat', 'cplex_cp', 'cplex_mip', 'gurobi_mip', 'gurobi'):
            with self.subTest(module=mod_name):
                mod = importlib.import_module(f'salbpm.baselines.{mod_name}')
                res = mod.solve(inst_tv3, timeout_sec=10)
                if res.get('stop_reason') in ('missing_dependency', 'missing_license'):
                    self.skipTest(f"{mod_name}: {res.get('stop_reason')}")
                self.assertEqual(res['status'], 'OPTIMAL')
                self.assertEqual(res['objective'], 9)
                self.assertIn('station', res['solution'])
                self.assertIn('start_time', res['solution'])
                self.assertEqual(len(res['solution']['station']), 4)
                self.assertEqual(len(res['solution']['start_time']), 4)

    def test_cplex_mip_solves_above_ce_limit_with_studio(self):
        import json
        from pathlib import Path
        from salbpm.baselines.cplex_mip import _find_cplex_executable

        if _find_cplex_executable() is None:
            self.skipTest('CPLEX Studio CLI executable not available')
        pilot_path = Path(__file__).resolve().parents[1] / 'instances' / 'pilot' / 'jackson_c9_m6.json'
        with open(pilot_path, encoding='utf-8') as f:
            inst = json.load(f)
        res = CplexMIPSolver().solve(inst, time_limit=30)
        self.assertEqual(res['status'], 'OPTIMAL', res)
        self.assertEqual(res['objective'], 166)
        self.assertGreater(res['num_constraints'], 950)

    def test_classify_cplex_cli_status_cases(self):
        from salbpm.baselines.cplex_mip import _classify_cplex_cli_status

        dummy_sol = {'peak_power': 286}
        feasible_timeout_out = (
            'New value for mixed integer optimality gap tolerance: 0\n'
            'MIP - Time limit exceeded, integer feasible:  Objective =  2.8600000000e+02\n'
        )
        self.assertEqual(
            _classify_cplex_cli_status(feasible_timeout_out, dummy_sol, 107, False),
            ('FEASIBLE', 107),
        )

        no_sol_timeout_out = (
            '     133    24    infeasible            243.0000      183.4681    15003\n'
            'MIP - Time limit exceeded, no integer solution.\n'
        )
        self.assertEqual(
            _classify_cplex_cli_status(no_sol_timeout_out, None, 108, False),
            ('TIMEOUT', 108),
        )

        optimal_out = 'MIP - Integer optimal solution:  Objective =  2.4300000000e+02\n'
        self.assertEqual(
            _classify_cplex_cli_status(optimal_out, {'peak_power': 243}, 101, False),
            ('OPTIMAL', 101),
        )

        infeasible_out = 'MIP - Integer infeasible.\n'
        self.assertEqual(
            _classify_cplex_cli_status(infeasible_out, None, 0, False),
            ('INFEASIBLE', 103),
        )


if __name__ == '__main__':
    unittest.main()
