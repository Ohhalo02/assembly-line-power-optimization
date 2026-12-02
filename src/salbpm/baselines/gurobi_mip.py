"""Time-indexed Gurobi MIP baseline for SALBP-3PM."""

import time
from .common import failure_result, prepare_instance, power_bounds, check_time_limit, early_result, decode_solution, finite_bound, to_tv3_result

try:
    import gurobipy as gp
    from gurobipy import GRB
except ImportError:
    gp = None


class GurobiMIPSolver:
    def __init__(self):
        self.name = 'MIP-Gurobi'

    def solve(self, instance, time_limit=300):
        t0 = time.perf_counter()
        if gp is None:
            return failure_result(self.name, instance, t0)
        env = None
        model = None
        result = None
        try:
            instance = prepare_instance(instance)
            time_limit = check_time_limit(time_limit)
            result = early_result(self.name, instance, t0, time_limit)
            if result is not None:
                return result
            env = gp.Env(empty=True)
            env.setParam('OutputFlag', 0)
            env.start()

            encoding_start = time.perf_counter()
            model = gp.Model('salb3pm', env=env)
            model.setParam('Threads', 1)
            # A zero gap prevents a tolerance-based stop from being reported as an exact optimum.
            model.setParam('MIPGap', 0)
            model.setParam('MIPGapAbs', 0)
            n, m, c = instance['n'], instance['m'], instance['c']
            ids, stations, times = range(1, n + 1), range(1, m + 1), range(c)
            durations = {task['id']: task['duration'] for task in instance['tasks']}
            powers = {task['id']: task['power'] for task in instance['tasks']}
            starts = {i: range(c - durations[i] + 1) for i in ids}
            lb, ub = power_bounds(instance)

            x = model.addVars(ids, stations, vtype=GRB.BINARY, name='x')
            b = model.addVars([(i, t) for i in ids for t in starts[i]], vtype=GRB.BINARY, name='b')
            a = model.addVars(ids, times, lb=0, ub=1, vtype=GRB.CONTINUOUS, name='a')
            y = model.addVars(ids, stations, times, vtype=GRB.BINARY, name='y')
            peak = model.addVar(lb=lb, ub=ub, vtype=GRB.INTEGER, name='P')

            for i in ids:
                model.addConstr(gp.quicksum(x[i, s] for s in stations) == 1)
                model.addConstr(gp.quicksum(b[i, t] for t in starts[i]) == 1)
            for s in stations:
                model.addConstr(gp.quicksum(durations[i] * x[i, s] for i in ids) <= c)
            for i in ids:
                for t in times:
                    covering = range(max(0, t - durations[i] + 1), min(t, c - durations[i]) + 1)
                    model.addConstr(a[i, t] == gp.quicksum(b[i, u] for u in covering))
            start_time = {i: gp.quicksum(t * b[i, t] for t in starts[i]) for i in ids}
            for i, j in instance['precedences']:
                model.addConstr(gp.quicksum(s * x[i, s] for s in stations) <= gp.quicksum(s * x[j, s] for s in stations))
                for s in stations:
                    model.addConstr(start_time[i] + durations[i] <= start_time[j] + c * (2 - x[i, s] - x[j, s]))
            for i in ids:
                for s in stations:
                    for t in times:
                        model.addConstr(y[i, s, t] <= x[i, s])
                        model.addConstr(y[i, s, t] <= a[i, t])
                        model.addConstr(y[i, s, t] >= x[i, s] + a[i, t] - 1)
            for s in stations:
                for t in times:
                    model.addConstr(gp.quicksum(y[i, s, t] for i in ids) <= 1)
            for t in times:
                model.addConstr(gp.quicksum(powers[i] * a[i, t] for i in ids) <= peak)
            model.setObjective(peak, GRB.MINIMIZE)
            model.update()
            encoding_time = time.perf_counter() - encoding_start

            margin = 1.0 if time_limit > 3.0 else 0.0
            solve_limit = time_limit - (time.perf_counter() - t0) - margin
            if solve_limit <= 0.05:
                result = {
                    'status': 'TIMEOUT',
                    'native_status': GRB.TIME_LIMIT,
                    'satisfiable': None,
                    'objective': None,
                    'best_bound': None,
                    'solution': None,
                    'num_vars': model.NumVars,
                    'num_constraints': model.NumConstrs,
                    'encoding_time': encoding_time,
                    'solving_time': 0.0,
                    'decode_time': 0.0,
                    'total_time': encoding_time,
                    'wall_total': time.perf_counter() - t0,
                    'solver_name': self.name,
                }
                return result
            model.setParam('TimeLimit', max(0.05, solve_limit))

            solving_start = time.perf_counter()
            model.optimize()
            solving_time = time.perf_counter() - solving_start

            decode_start = time.perf_counter()
            solution = None
            if model.SolCount > 0:
                assignments = []
                for i in ids:
                    chosen_stations = [s for s in stations if x[i, s].X > 0.5]
                    chosen_starts = [t for t in starts[i] if b[i, t].X > 0.5]
                    if len(chosen_stations) != 1 or len(chosen_starts) != 1:
                        raise ValueError('MIP decoding failed exactly-one selection')
                    assignments.append({'task': i, 'station': chosen_stations[0], 'start': chosen_starts[0]})
                solution = decode_solution(instance, assignments)
            native_status = int(model.Status)
            if solution is not None:
                status = 'OPTIMAL' if native_status == GRB.OPTIMAL else 'FEASIBLE'
            elif native_status == GRB.INFEASIBLE:
                status = 'INFEASIBLE'
            elif native_status == GRB.TIME_LIMIT:
                status = 'TIMEOUT'
            elif native_status == GRB.NUMERIC:
                status = 'ERROR'
            else:
                status = 'UNKNOWN'
            best_bound = finite_bound(model.ObjBound) if native_status in (GRB.OPTIMAL, GRB.TIME_LIMIT) or solution is not None else None
            decode_time = time.perf_counter() - decode_start
            result = {
                'status': status,
                'native_status': native_status,
                'satisfiable': True if solution is not None else False if status == 'INFEASIBLE' else None,
                'objective': solution['peak_power'] if solution is not None else None,
                'best_bound': best_bound,
                'solution': solution,
                'num_vars': model.NumVars,
                'num_constraints': model.NumConstrs,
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
            # Cleanup must not hide the solve result or leave a license checked out.
            if model is not None:
                try:
                    model.dispose()
                except Exception:
                    pass
            if env is not None:
                try:
                    env.dispose()
                except Exception:
                    pass
            if result is not None:
                result['wall_total'] = time.perf_counter() - t0


def solve(instance, timeout_sec=300, seed=None, threads=1, report_incumbent=None, **kwargs):
    time_limit = timeout_sec if timeout_sec is not None else 300
    res = GurobiMIPSolver().solve(instance, time_limit=time_limit)
    return to_tv3_result(res, instance, report_incumbent=report_incumbent)
