"""Interval-based CPLEX CP Optimizer baseline for SALBP-3PM."""

import time
from .common import failure_result, prepare_instance, power_bounds, check_time_limit, early_result, decode_solution, finite_bound, to_tv3_result

try:
    from docplex.cp.model import CpoModel
except ImportError:
    CpoModel = None


class CplexCPSolver:
    def __init__(self):
        self.name = 'CP-CPLEX'

    def solve(self, instance, time_limit=300):
        t0 = time.perf_counter()
        if CpoModel is None:
            return failure_result(self.name, instance, t0)
        try:
            instance = prepare_instance(instance)
            time_limit = check_time_limit(time_limit)
            result = early_result(self.name, instance, t0, time_limit)
            if result is not None:
                return result
            encoding_start = time.perf_counter()
            model = CpoModel(name='salb3pm')
            n, m, c = instance['n'], instance['m'], instance['c']
            ids = range(1, n + 1)
            durations = {task['id']: task['duration'] for task in instance['tasks']}
            powers = {task['id']: task['power'] for task in instance['tasks']}
            lb, ub = power_bounds(instance)

            task_itv = {
                i: model.interval_var(
                    size=durations[i],
                    start=(0, c - durations[i]),
                    end=(durations[i], c),
                    name=f'task_{i}',
                )
                for i in ids
            }
            station_itv = {
                (i, s): model.interval_var(
                    optional=True,
                    size=durations[i],
                    start=(0, c - durations[i]),
                    end=(durations[i], c),
                    name=f'station_{i}_{s}',
                )
                for i in ids
                for s in range(1, m + 1)
            }

            for i in ids:
                model.add(model.alternative(task_itv[i], [station_itv[i, s] for s in range(1, m + 1)]))

            station_idx = {
                i: model.sum(s * model.presence_of(station_itv[i, s]) for s in range(1, m + 1))
                for i in ids
            }

            for s in range(1, m + 1):
                model.add(model.no_overlap([station_itv[i, s] for i in ids]))
                model.add(model.sum(durations[i] * model.presence_of(station_itv[i, s]) for i in ids) <= c)

            for i, j in instance['precedences']:
                model.add(station_idx[i] <= station_idx[j])
                for s in range(1, m + 1):
                    model.add(model.end_before_start(station_itv[i, s], station_itv[j, s]))

            peak = model.integer_var(lb, ub, 'peak')
            pulses = [model.pulse(task_itv[i], powers[i]) for i in ids if powers[i] > 0]
            if pulses:
                model.add(model.sum(pulses) <= peak)
            model.minimize(peak)

            stats = model.get_statistics()
            num_vars = stats.get_number_of_variables()
            num_constraints = stats.get_number_of_constraints()
            encoding_time = time.perf_counter() - encoding_start

            margin = 1.0 if time_limit > 3.0 else 0.0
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

            solving_start = time.perf_counter()
            sol = model.solve(
                TimeLimit=max(0.05, solve_limit),
                Workers=1,
                LogVerbosity='Quiet',
                OptimalityTolerance=0,
                RelativeOptimalityTolerance=0,
            )
            solving_time = time.perf_counter() - solving_start

            decode_start = time.perf_counter()
            solution = None
            native_status = sol.get_solve_status() if sol is not None else 'NoResult'
            if sol is not None and sol.is_solution():
                assignments = []
                for i in ids:
                    chosen_station = next(
                        s for s in range(1, m + 1)
                        if sol.get_var_solution(station_itv[i, s]).is_present()
                    )
                    start_val = int(sol.get_var_solution(task_itv[i]).get_start())
                    assignments.append({'task': i, 'station': chosen_station, 'start': start_val})
                solution = decode_solution(instance, assignments)
                status = 'OPTIMAL' if sol.is_solution_optimal() else 'FEASIBLE'
            elif native_status == 'Infeasible':
                status = 'INFEASIBLE'
            elif sol is not None and (sol.get_stop_cause() == 'SearchStoppedByLimit' or solving_time >= time_limit):
                status = 'TIMEOUT'
            else:
                status = 'UNKNOWN'

            best_bound = finite_bound(sol.get_objective_bound()) if (sol is not None and status in ('OPTIMAL', 'FEASIBLE', 'TIMEOUT', 'UNKNOWN')) else None
            decode_time = time.perf_counter() - decode_start
            return {
                'status': status,
                'native_status': native_status,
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
    res = CplexCPSolver().solve(instance, time_limit=time_limit)
    return to_tv3_result(res, instance, report_incumbent=report_incumbent)
