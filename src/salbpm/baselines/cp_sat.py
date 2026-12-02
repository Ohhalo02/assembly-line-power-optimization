"""Interval-based OR-Tools CP-SAT baseline for SALBP-3PM."""

import time
from .common import failure_result, prepare_instance, power_bounds, check_time_limit, early_result, decode_solution, finite_bound, to_tv3_result

try:
    from ortools.sat.python import cp_model
except ImportError:
    cp_model = None


class CPSATSolver:
    def __init__(self):
        self.name = 'CP-SAT'

    def solve(self, instance, time_limit=300):
        t0 = time.perf_counter()
        if cp_model is None:
            return failure_result(self.name, instance, t0)
        try:
            instance = prepare_instance(instance)
            time_limit = check_time_limit(time_limit)
            result = early_result(self.name, instance, t0, time_limit)
            if result is not None:
                return result
            encoding_start = time.perf_counter()
            model = cp_model.CpModel()
            n, m, c = instance['n'], instance['m'], instance['c']
            ids = range(1, n + 1)
            durations = {task['id']: task['duration'] for task in instance['tasks']}
            powers = {task['id']: task['power'] for task in instance['tasks']}
            lb, ub = power_bounds(instance)
            station = {i: model.NewIntVar(1, m, f'station_{i}') for i in ids}
            start = {i: model.NewIntVar(0, c - durations[i], f'start_{i}') for i in ids}
            interval = {i: model.NewFixedSizeIntervalVar(start[i], durations[i], f'interval_{i}') for i in ids}
            peak = model.NewIntVar(lb, ub, 'peak')

            for i, j in instance['precedences']:
                model.Add(station[i] <= station[j])
                same_station = model.NewBoolVar(f'same_{i}_{j}')
                model.Add(station[i] == station[j]).OnlyEnforceIf(same_station)
                model.Add(station[i] != station[j]).OnlyEnforceIf(same_station.Not())
                model.Add(start[i] + durations[i] <= start[j]).OnlyEnforceIf(same_station)
            for s in range(1, m + 1):
                optional_intervals = []
                for i in ids:
                    is_in_s = model.NewBoolVar(f'in_{i}_{s}')
                    # Both implications ensure every task really occupies its selected station.
                    model.Add(station[i] == s).OnlyEnforceIf(is_in_s)
                    model.Add(station[i] != s).OnlyEnforceIf(is_in_s.Not())
                    optional_intervals.append(model.NewOptionalFixedSizeIntervalVar(start[i], durations[i], is_in_s, f'opt_{i}_{s}'))
                model.AddNoOverlap(optional_intervals)
            model.AddCumulative([interval[i] for i in ids], [powers[i] for i in ids], peak)
            model.Minimize(peak)
            num_vars = len(model.Proto().variables)
            num_constraints = len(model.Proto().constraints)
            encoding_time = time.perf_counter() - encoding_start

            margin = 0.8 if time_limit > 2.0 else 0.0
            solve_limit = time_limit - (time.perf_counter() - t0) - margin
            if solve_limit <= 0.05:
                return {
                    'status': 'TIMEOUT',
                    'native_status': 'TIME_LIMIT_DURING_ENCODING',
                    'satisfiable': None,
                    'objective': None,
                    'best_bound': None,
                    'solution': None,
                    'num_vars': num_vars,
                    'num_constraints': num_constraints,
                    'encoding_time': encoding_time,
                    'solving_time': 0.0,
                    'decode_time': 0.0,
                    'total_time': encoding_time,
                    'wall_total': time.perf_counter() - t0,
                    'solver_name': self.name,
                }

            solver = cp_model.CpSolver()
            solver.parameters.max_time_in_seconds = max(0.05, solve_limit)
            solver.parameters.num_search_workers = 1
            solver.parameters.log_search_progress = False
            solver.parameters.relative_gap_limit = 0
            solver.parameters.absolute_gap_limit = 0
            solving_start = time.perf_counter()
            native_status = solver.Solve(model)
            solving_time = time.perf_counter() - solving_start

            decode_start = time.perf_counter()
            solution = None
            if native_status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
                assignments = [{'task': i, 'station': int(solver.Value(station[i])), 'start': int(solver.Value(start[i]))} for i in ids]
                solution = decode_solution(instance, assignments)
                status = 'OPTIMAL' if native_status == cp_model.OPTIMAL else 'FEASIBLE'
            elif native_status == cp_model.INFEASIBLE:
                status = 'INFEASIBLE'
            elif native_status == cp_model.MODEL_INVALID:
                status = 'ERROR'
            elif native_status == cp_model.UNKNOWN and solver.WallTime() >= time_limit:
                status = 'TIMEOUT'
            else:
                status = 'UNKNOWN'
            best_bound = finite_bound(solver.BestObjectiveBound()) if status in ('OPTIMAL', 'FEASIBLE', 'TIMEOUT', 'UNKNOWN') else None
            decode_time = time.perf_counter() - decode_start
            return {
                'status': status,
                'native_status': solver.StatusName(native_status),
                'satisfiable': True if solution is not None else False if status == 'INFEASIBLE' else None,
                'objective': solution['peak_power'] if solution is not None else None,
                'best_bound': best_bound,
                'solution': solution,
                'num_vars': num_vars,
                'num_constraints': num_constraints,
                'encoding_time': encoding_time,
                'solving_time': solving_time,
                'decode_time': decode_time,
                'total_time': encoding_time + solving_time,
                'wall_total': time.perf_counter() - t0,
                'solver_name': self.name,
            }
        except Exception as exc:
            return failure_result(self.name, instance, t0, exc)


def solve(instance, timeout_sec=300, seed=None, threads=1, report_incumbent=None, **kwargs):
    time_limit = timeout_sec if timeout_sec is not None else 300
    res = CPSATSolver().solve(instance, time_limit=time_limit)
    return to_tv3_result(res, instance, report_incumbent=report_incumbent)
