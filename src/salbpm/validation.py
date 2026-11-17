"""Independent schedule checker, derived from PLAN's scheduling semantics.

No solver imports, Boolean encodings, solver bounds, or solver validators.
Checks intervals directly and reconstructs power using a difference array.
This certifies feasibility/objective, never optimality on its own.
"""
from dataclasses import asdict, dataclass
from typing import Any, Mapping
from .contracts import Problem, integer, task_map


@dataclass(frozen=True)
class ValidationReport:
    valid: bool
    errors: tuple[str, ...]
    power_profile: tuple[int, ...] | None = None
    peak_power: int | None = None
    energy: int | None = None

    def to_dict(self):
        return asdict(self)


def validate_schedule(problem: Problem, schedule: Any, *, objective: Any = None) -> ValidationReport:
    errors = []
    if not isinstance(schedule, Mapping):
        return ValidationReport(False, ("schedule must be a mapping",))
    try:
        station = task_map(schedule.get("station"), problem.n, "station")
        start = task_map(schedule.get("start_time"), problem.n, "start_time")
    except ValueError as exc:
        return ValidationReport(False, (str(exc),))
    for i in range(1, problem.n + 1):
        if not 1 <= station[i] <= problem.m:
            errors.append(f"task {i}: station outside 1..{problem.m}")
        if not 0 <= start[i] <= problem.c - problem.durations[i - 1]:
            errors.append(f"task {i}: interval outside [0, {problem.c})")
    if errors:
        return ValidationReport(False, tuple(errors))

    for i in range(1, problem.n + 1):
        for j in range(i + 1, problem.n + 1):
            if station[i] == station[j] and max(start[i], start[j]) < min(
                start[i] + problem.durations[i - 1], start[j] + problem.durations[j - 1]
            ):
                errors.append(f"tasks {i},{j}: overlapping on station {station[i]}")
    for i, j in problem.precedences:
        if station[i] > station[j] or (station[i] == station[j] and start[i] + problem.durations[i - 1] > start[j]):
            errors.append(f"precedence {i}->{j}: station order or same-station finish violated")

    delta = [0] * (problem.c + 1)
    for i in range(1, problem.n + 1):
        delta[start[i]] += problem.weights[i - 1]
        delta[start[i] + problem.durations[i - 1]] -= problem.weights[i - 1]
    profile, running = [], 0
    for change in delta[:-1]:
        running += change
        profile.append(running)
    peak = max(profile)
    for label, claimed in (("objective", objective), ("peak_power", schedule.get("peak_power"))):
        if claimed is not None:
            try:
                integer(claimed, label, 0)
                if claimed != peak:
                    errors.append(f"{label}: claimed {claimed}, recomputed {peak}")
            except ValueError as exc:
                errors.append(str(exc))
    if "power_profile" in schedule:
        claimed = schedule["power_profile"]
        if not isinstance(claimed, (list, tuple)) or any(type(v) is not int for v in claimed) or list(claimed) != profile:
            errors.append("power_profile differs from recomputed profile")
    return ValidationReport(not errors, tuple(errors), tuple(profile), peak, sum(profile))
