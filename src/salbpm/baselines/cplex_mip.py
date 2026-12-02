"""Time-indexed CPLEX MIP baseline for SALBP-3PM."""

import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import xml.etree.ElementTree as ET

from .common import (
    check_time_limit,
    decode_solution,
    early_result,
    failure_result,
    finite_bound,
    power_bounds,
    prepare_instance,
    to_tv3_result,
)

try:
    from docplex.mp.model import Model
except ImportError:
    Model = None
try:
    import cplex
except ImportError:
    cplex = None

_CE_LIMIT = 950


def _find_cplex_executable():
    found = shutil.which('cplex')
    if found:
        return found
    for env_key, env_val in sorted(os.environ.items(), reverse=True):
        if env_key.startswith('CPLEX_STUDIO_DIR'):
            candidate = Path(env_val) / 'cplex' / 'bin' / 'x64_win64' / 'cplex.exe'
            if candidate.is_file():
                return str(candidate)
            posix_cand = Path(env_val) / 'cplex' / 'bin' / 'x86-64_linux' / 'cplex'
            if posix_cand.is_file():
                return str(posix_cand)
        if env_key.startswith('CPLEX_STUDIO_BINARIES'):
            for entry in env_val.split(os.pathsep):
                for name in ('cplex.exe', 'cplex'):
                    candidate = Path(entry) / name
                    if candidate.is_file():
                        return str(candidate)
    return None


def _classify_cplex_cli_status(stdout, solution, native_status, timed_out_proc):
    """Map CPLEX Interactive Optimizer output and XML status to a normalized status."""
    matches = re.findall(r'^MIP\s*-\s*(.+)$', stdout, flags=re.MULTILINE)
    mip_summary = matches[-1].strip().lower() if matches else ''
    if solution is not None:
        is_optimal = native_status in (101, 102) or (
            native_status == 0 and mip_summary.startswith('integer optimal')
        )
        if is_optimal:
            return 'OPTIMAL', (native_status or 101)
        return 'FEASIBLE', native_status
    if native_status == 103 or mip_summary.startswith('integer infeasible'):
        return 'INFEASIBLE', 103
    if timed_out_proc or native_status in (107, 108) or 'time limit exceeded' in mip_summary:
        return 'TIMEOUT', (native_status or 108)
    return 'UNKNOWN', native_status


def _solve_via_cplex_exe(model, cplex_exe, t0, total_time_limit, ids, stations, starts, instance):
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        lp_name = 'model.lp'
        sol_name = 'model.sol'
        model.export_as_lp(str(tmp_path / lp_name))
        margin = 1.5 if total_time_limit > 5.0 else 0.0
        remaining_limit = total_time_limit - (time.perf_counter() - t0) - margin
        if remaining_limit <= 0.05:
            return 'TIMEOUT', 108, None, None, 0.0, 0.0
        script = (
            f'read {lp_name}\n'
            'set threads 1\n'
            'set mip tolerances mipgap 0\n'
            'set mip tolerances absmipgap 0\n'
            f'set timelimit {max(0.05, float(remaining_limit))}\n'
            'mipopt\n'
            f'write {sol_name}\n'
            'quit\n'
        )
        solving_start = time.perf_counter()
        timed_out_proc = False
        try:
            proc = subprocess.run(
                [cplex_exe],
                input=script,
                text=True,
                capture_output=True,
                cwd=tmpdir,
                timeout=max(5.0, float(remaining_limit) + 5.0),
                check=False,
            )
            stdout = (proc.stdout or '') + '\n' + (proc.stderr or '')
        except subprocess.TimeoutExpired as exc:
            timed_out_proc = True
            stdout = ((exc.stdout or b'') if isinstance(exc.stdout, bytes) else (exc.stdout or ''))
            if isinstance(stdout, bytes):
                stdout = stdout.decode('utf-8', errors='replace')
        solving_time = time.perf_counter() - solving_start

        decode_start = time.perf_counter()
        sol_file = tmp_path / sol_name
        solution = None
        native_status = 0
        best_bound = None

        bound_match = re.findall(r'Current MIP best bound\s*=\s*([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)', stdout)
        if bound_match:
            best_bound = finite_bound(float(bound_match[-1]))

        if sol_file.is_file():
            root = ET.parse(sol_file).getroot()
            header = root.find('header')
            if header is not None:
                native_status = int(header.attrib.get('solutionStatusValue', 0))
            values = {}
            vars_node = root.find('variables')
            if vars_node is not None:
                for var in vars_node.findall('variable'):
                    val = float(var.attrib['value'])
                    if val > 0.5:
                        values[var.attrib['name']] = val
            assignments = []
            for i in ids:
                chosen_stations = [s for s in stations if values.get(f'x_{i}_{s}', 0.0) > 0.5]
                chosen_starts = [t for t in starts[i] if values.get(f'b_{i}_{t}', 0.0) > 0.5]
                if len(chosen_stations) != 1 or len(chosen_starts) != 1:
                    raise ValueError('CPLEX CLI decoding failed exactly-one selection')
                assignments.append({'task': i, 'station': chosen_stations[0], 'start': chosen_starts[0]})
            solution = decode_solution(instance, assignments)

        status, native_status = _classify_cplex_cli_status(stdout, solution, native_status, timed_out_proc)
        if status == 'OPTIMAL' and solution is not None:
            best_bound = float(solution['peak_power'])
        decode_time = time.perf_counter() - decode_start
        return status, native_status, solution, best_bound, solving_time, decode_time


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
            num_vars = model.number_of_variables
            num_constraints = model.number_of_constraints
            encoding_time = time.perf_counter() - encoding_start

            cplex_exe = _find_cplex_executable()
            use_cli = cplex_exe is not None and (num_vars > _CE_LIMIT or num_constraints > _CE_LIMIT)

            if not use_cli:
                margin = 1.0 if time_limit > 3.0 else 0.0
                solve_limit = time_limit - (time.perf_counter() - t0) - margin
                if solve_limit <= 0.05:
                    result = {
                        'status': 'TIMEOUT',
                        'native_status': 108,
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
                    return result
                model.set_time_limit(max(0.05, solve_limit))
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
            else:
                status, native_status, solution, best_bound, solving_time, decode_time = _solve_via_cplex_exe(
                    model, cplex_exe, t0, time_limit, ids, stations, starts, instance
                )

            result = {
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
