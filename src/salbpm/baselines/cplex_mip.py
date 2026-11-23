"""Time-indexed CPLEX MIP baseline for SALBP-3PM."""

import time
from .common import failure_result, prepare_instance, power_bounds, check_time_limit, early_result, decode_solution, finite_bound, to_tv3_result

try:
    from docplex.mp.model import Model
except ImportError:
    Model = None
try:
    import cplex
except ImportError:
    cplex = None


class CplexMIPSolver:
    def __init__(self):
        self.name = 'MIP-CPLEX'

    def solve(self, instance, time_limit=300):
        t0 = time.perf_counter()
        if Model is None or cplex is None:
            return failure_result(self.name, instance, t0)
        model = None
        result = None
        try:
            instance = prepare_instance(instance)
            time_limit = check_time_limit(time_limit)
            result = early_result(self.name, instance, t0, time_limit)
            if result is not None:
                return result
            encoding_start = time.perf_counter()
            model = Model(name='salb3pm', log_output=False)
            model.set_time_limit(time_limit)
            model.parameters.threads = 1
            model.parameters.mip.tolerances.mipgap = 0
            model.parameters.mip.tolerances.absmipgap = 0
            n, m, c = instance['n'], instance['m'], instance['c']
            ids, stations, times = range(1, n + 1), range(1, m + 1), range(c)
            durations = {task['id']: task['duration'] for task in instance['tasks']}
            powers = {task['id']: task['power'] for task in instance['tasks']}
            starts = {i: range(c - durations[i] + 1) for i in ids}
            lb, ub = power_bounds(instance)

            x = {(i, s): model.binary_var(name=f'x_{i}_{s}') for i in ids for s in stations}
            b = {(i, t): model.binary_var(name=f'b_{i}_{t}') for i in ids for t in starts[i]}
            a = {(i, t): model.continuous_var(lb=0, ub=1, name=f'a_{i}_{t}') for i in ids for t in times}
            y = {(i, s, t): model.binary_var(name=f'y_{i}_{s}_{t}') for i in ids for s in stations for t in times}
            peak = model.integer_var(lb=lb, ub=ub, name='P')

            for i in ids:
                model.add_constraint(model.sum(x[i, s] for s in stations) == 1)
                model.add_constraint(model.sum(b[i, t] for t in starts[i]) == 1)
            for s in stations:
                model.add_constraint(model.sum(durations[i] * x[i, s] for i in ids) <= c)
            for i in ids:
                for t in times:
                    covering = range(max(0, t - durations[i] + 1), min(t, c - durations[i]) + 1)
                    model.add_constraint(a[i, t] == model.sum(b[i, u] for u in covering))
            start_time = {i: model.sum(t * b[i, t] for t in starts[i]) for i in ids}
            for i, j in instance['precedences']:
                model.add_constraint(model.sum(s * x[i, s] for s in stations) <= model.sum(s * x[j, s] for s in stations))
                for s in stations:
                    model.add_constraint(start_time[i] + durations[i] <= start_time[j] + c * (2 - x[i, s] - x[j, s]))
            for i in ids:
                for s in stations:
                    for t in times:
                        model.add_constraint(y[i, s, t] <= x[i, s])
                        model.add_constraint(y[i, s, t] <= a[i, t])
                        model.add_constraint(y[i, s, t] >= x[i, s] + a[i, t] - 1)
            for s in stations:
                for t in times:
                    model.add_constraint(model.sum(y[i, s, t] for i in ids) <= 1)
            for t in times:
                model.add_constraint(model.sum(powers[i] * a[i, t] for i in ids) <= peak)
            model.minimize(peak)
            encoding_time = time.perf_counter() - encoding_start

            solving_start = time.perf_counter()
            answer = model.solve(log_output=False)
            solving_time = time.perf_counter() - solving_start

            decode_start = time.perf_counter()
            solution = None
            if answer is not None:
                assignments = []
                for i in ids:
                    chosen_stations = [s for s in stations if answer.get_value(x[i, s]) > 0.5]
                    chosen_starts = [t for t in starts[i] if answer.get_value(b[i, t]) > 0.5]
                    if len(chosen_stations) != 1 or len(chosen_starts) != 1:
                        raise ValueError('MIP decoding failed exactly-one selection')
                    assignments.append({'task': i, 'station': chosen_stations[0], 'start': chosen_starts[0]})
                solution = decode_solution(instance, assignments)
            native_status = int(model.solve_details.status_code)
            status_text = str(model.solve_details.status).lower()
            if solution is not None:
                status = 'OPTIMAL' if native_status in (101, 102) else 'FEASIBLE'
            elif native_status == 103:
                status = 'INFEASIBLE'
            elif native_status in (107, 108) or 'time limit' in status_text:
                status = 'TIMEOUT'
            else:
                status = 'UNKNOWN'
            best_bound = finite_bound(model.solve_details.best_bound) if status in ('OPTIMAL', 'FEASIBLE', 'TIMEOUT') else None
            decode_time = time.perf_counter() - decode_start
            result = {
                'status': status,
                'native_status': native_status,
                'satisfiable': True if solution is not None else False if status == 'INFEASIBLE' else None,
                'objective': solution['peak_power'] if solution is not None else None,
                'best_bound': best_bound,
                'solution': solution,
                'num_vars': model.number_of_variables,
                'num_constraints': model.number_of_constraints,
                'encoding_time': encoding_time,
                'solving_time': solving_time,
                'decode_time': decode_time,
                'total_time': encoding_time + solving_time,
                'wall_total': time.perf_counter() - t0,
                'solver_name': self.name,
            }
            return result
        except Exception as exc:
            result = failure_result(self.name, instance, t0, exc)
            return result
        finally:
            if model is not None:
                try:
                    model.end()
                except Exception:
                    pass
            if result is not None:
                result['wall_total'] = time.perf_counter() - t0


def solve(instance, timeout_sec=300, seed=None, threads=1, report_incumbent=None, **kwargs):
    time_limit = timeout_sec if timeout_sec is not None else 300
    res = CplexMIPSolver().solve(instance, time_limit=time_limit)
    return to_tv3_result(res, instance, report_incumbent=report_incumbent)
