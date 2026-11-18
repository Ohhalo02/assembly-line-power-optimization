"""Shared input, decoding and failure handling for SALB-3PM baselines."""

import math
import sys
import time
import types

try:
    import six  # noqa: F401
except ModuleNotFoundError:
    _six = types.ModuleType('six')
    _six.moves = types.SimpleNamespace(range=range)
    _six.iteritems = lambda d: iter(d.items())
    _six.itervalues = lambda d: iter(d.values())
    _six.iterkeys = lambda d: iter(d.keys())
    sys.modules['six'] = _six
    sys.modules['six.moves'] = _six.moves


def failure_result(name, instance, started, exc=None):
    message = str(exc).lower() if exc is not None else ''
    status = 'LICENSE_LIMIT' if any(
        token in message for token in ('license', 'licence', 'promotional', 'size limit', 'problem size limit', '1016')
    ) else 'ERROR'
    if exc is None or isinstance(exc, (ImportError, ModuleNotFoundError)):
        status = 'MISSING_DEPENDENCY'
    return {
        'status': status,
        'native_status': str(exc) if exc is not None else 'MissingDependency',
        'satisfiable': None,
        'objective': None,
        'best_bound': None,
        'solution': None,
        'num_vars': None,
        'num_constraints': None,
        'encoding_time': 0.0,
        'solving_time': 0.0,
        'decode_time': 0.0,
        'total_time': 0.0,
        'wall_total': time.perf_counter() - started,
        'solver_name': name,
    }


def prepare_instance(instance):
    if not isinstance(instance, dict):
        raise ValueError('instance must be a parsed dictionary')
    for key in ('n', 'm', 'c'):
        if key not in instance or type(instance[key]) is not int or instance[key] <= 0:
            raise ValueError(f'{key} must be a positive integer')
    n, m, c = instance['n'], instance['m'], instance['c']
    tasks = instance.get('tasks')
    if tasks is None and 'durations' in instance and ('weights' in instance or 'powers' in instance):
        durations = instance['durations']
        weights = instance.get('weights') if 'weights' in instance else instance.get('powers')
        if isinstance(durations, (list, tuple)) and isinstance(weights, (list, tuple)) and len(durations) == n and len(weights) == n:
            tasks = [{'id': i + 1, 'duration': d, 'power': w} for i, (d, w) in enumerate(zip(durations, weights))]
    if not isinstance(tasks, list) or len(tasks) != n:
        raise ValueError('tasks must contain exactly n entries')
    tasks_by_id = {}
    for task in tasks:
        if not isinstance(task, dict):
            raise ValueError('each task must be a dictionary')
        task_id, duration, power = task['id'], task['duration'], task['power']
        if type(task_id) is not int or not 1 <= task_id <= n or task_id in tasks_by_id:
            raise ValueError('task IDs must be unique integers from 1 to n')
        if type(duration) is not int or duration <= 0:
            raise ValueError('task duration must be a positive integer')
        if type(power) is not int or power < 0:
            raise ValueError('task power must be a nonnegative integer')
        tasks_by_id[task_id] = dict(task)
    precedences = []
    raw_precedences = instance.get('precedences') if 'precedences' in instance else instance.get('precedence', [])
    for edge in raw_precedences or []:
        if not isinstance(edge, (tuple, list)) or len(edge) != 2:
            raise ValueError('each precedence must have two task IDs')
        i, j = edge
        if type(i) is not int or type(j) is not int or i not in tasks_by_id or j not in tasks_by_id:
            raise ValueError('precedence endpoints must be task IDs from 1 to n')
        precedences.append((i, j))
    result = dict(instance)
    result['tasks'] = [tasks_by_id[i] for i in range(1, n + 1)]
    result['precedences'] = list(dict.fromkeys(precedences))
    return result


def power_bounds(instance):
    powers = [task['power'] for task in instance['tasks']]
    return max(powers), sum(sorted(powers, reverse=True)[:instance['m']])


def check_time_limit(time_limit):
    if isinstance(time_limit, bool) or not isinstance(time_limit, (int, float)):
        raise ValueError('time_limit must be a nonnegative number of seconds')
    if not math.isfinite(time_limit) or time_limit < 0:
        raise ValueError('time_limit must be finite and nonnegative')
    return float(time_limit)


def early_result(name, instance, started, time_limit):
    too_long = any(task['duration'] > instance['c'] for task in instance['tasks'])
    if not too_long and time_limit != 0:
        return None
    encoding_time = time.perf_counter() - started
    return {
        'status': 'INFEASIBLE' if too_long else 'TIMEOUT',
        'native_status': 'DURATION_EXCEEDS_CYCLE' if too_long else 'TIME_LIMIT_BEFORE_SOLVE',
        'satisfiable': False if too_long else None,
        'objective': None,
        'best_bound': None,
        'solution': None,
        'num_vars': 0,
        'num_constraints': 0,
        'encoding_time': encoding_time,
        'solving_time': 0.0,
        'decode_time': 0.0,
        'total_time': encoding_time,
        'wall_total': time.perf_counter() - started,
        'solver_name': name,
    }


def decode_solution(instance, assignments):
    # Recompute the peak from the decoded schedule, including feasible incumbents.
    tasks = {task['id']: task for task in instance['tasks']}
    profile = [0] * instance['c']
    for assignment in assignments:
        task = tasks[assignment['task']]
        start = assignment['start']
        if not 0 <= start <= instance['c'] - task['duration']:
            raise ValueError('decoded start is outside the cycle')
        for tau in range(start, start + task['duration']):
            profile[tau] += task['power']
    return {'peak_power': max(profile), 'assignments': assignments}


def finite_bound(value):
    if value is None:
        return None
    value = float(value)
    return value if math.isfinite(value) else None


def to_tv3_result(base_result, instance, report_incumbent=None):
    if not isinstance(base_result, dict):
        return base_result
    status = base_result.get('status', 'ERROR')
    if status == 'TIMEOUT':
        status = 'UNKNOWN'
    elif status in ('LICENSE_LIMIT', 'MISSING_DEPENDENCY'):
        status = 'ERROR'

    stop_reason = 'optimal' if status == 'OPTIMAL' else (
        'timeout' if base_result.get('status') == 'TIMEOUT' else (
            'infeasible' if status == 'INFEASIBLE' else (
                'missing_license' if base_result.get('status') == 'LICENSE_LIMIT' else (
                    'missing_dependency' if base_result.get('status') == 'MISSING_DEPENDENCY' else 'unknown'
                )
            )
        )
    )

    sol_dict = None
    if base_result.get('solution') is not None:
        assignments = base_result['solution'].get('assignments', [])
        n = instance.get('n', len(assignments))
        station_list = [0] * n
        start_list = [0] * n
        for a in assignments:
            task_idx = a['task'] - 1
            if 0 <= task_idx < n:
                station_list[task_idx] = a['station']
                start_list[task_idx] = a['start']
        sol_dict = {
            'station': station_list,
            'start_time': start_list,
            'peak_power': base_result['solution'].get('peak_power'),
        }

    lb = base_result.get('best_bound')
    lower_bound = int(round(lb)) if lb is not None and math.isfinite(lb) else None
    obj = base_result.get('objective')
    upper_bound = int(round(obj)) if obj is not None and math.isfinite(obj) else None

    out = {
        'status': status,
        'stop_reason': stop_reason,
        'objective': base_result.get('objective'),
        'lower_bound': lower_bound,
        'upper_bound': upper_bound,
        'solution': sol_dict,
        'num_vars': base_result.get('num_vars'),
        'num_clauses': base_result.get('num_constraints'),
        'build_time_sec': base_result.get('encoding_time'),
        'solve_time_sec': base_result.get('solving_time'),
        'total_time_sec': base_result.get('total_time'),
        'wall_time_sec': base_result.get('wall_total'),
    }
    if report_incumbent is not None and sol_dict is not None:
        try:
            report_incumbent(out)
        except Exception:
            pass
    return out
