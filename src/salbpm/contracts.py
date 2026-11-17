"""Solver independent data contract; task/station IDs start at 1.

Only integers are accepted: coercing 1.5 to 1 could hide a solver/decoder bug.
Instances that are well formed but impossible (e.g. duration > c) are allowed.
"""
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping
import json


def integer(value: Any, label: str, minimum: int | None = None) -> int:
    if type(value) is not int or (minimum is not None and value < minimum):
        raise ValueError(f"{label} must be an integer" + (f" >= {minimum}" if minimum is not None else ""))
    return value


def task_map(value: Any, n: int, label: str) -> dict[int, int]:
    if isinstance(value, list):
        if len(value) != n:
            raise ValueError(f"{label}: expected {n} values")
        return {i: integer(v, f"{label}[{i}]") for i, v in enumerate(value, 1)}
    if not isinstance(value, Mapping):
        raise ValueError(f"{label} must be a list or task-ID mapping")
    result = {}
    for key, val in value.items():
        if type(key) is int:
            i = key
        elif isinstance(key, str) and key.isascii() and key.isdecimal() and str(int(key)) == key:
            i = int(key)
        else:
            raise ValueError(f"{label}: invalid task ID {key!r}")
        if i in result:
            raise ValueError(f"{label}: duplicate task ID {i}")
        result[i] = integer(val, f"{label}[{i}]")
    expected = set(range(1, n + 1))
    if set(result) != expected:
        raise ValueError(f"{label}: missing IDs {sorted(expected - result.keys())}, extra IDs {sorted(result.keys() - expected)}")
    return result


@dataclass(frozen=True)
class Problem:
    n: int
    m: int
    c: int
    durations: tuple[int, ...]
    weights: tuple[int, ...]
    precedences: tuple[tuple[int, int], ...] = ()
    name: str = "unnamed"

    def __post_init__(self):
        for k in ("n", "m", "c"):
            integer(getattr(self, k), k, 1)
        for k in ("durations", "weights"):
            values = tuple(getattr(self, k))
            if len(values) != self.n:
                raise ValueError(f"{k}: expected {self.n} values")
            for v in values:
                integer(v, k, 1)
            object.__setattr__(self, k, values)
        edges = []
        for edge in self.precedences:
            if not isinstance(edge, (tuple, list)) or len(edge) != 2:
                raise ValueError("precedences must contain pairs")
            u, v = edge
            integer(u, "precedence source", 1)
            integer(v, "precedence target", 1)
            if u > self.n or v > self.n:
                raise ValueError("precedence ID outside 1..n")
            edges.append((u, v))
        object.__setattr__(self, "precedences", tuple(sorted(set(edges))))
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("name must be a nonempty string")

    @classmethod
    def from_dict(cls, data: Mapping) -> "Problem":
        n = integer(data["n"], "n", 1)
        ds = task_map(data["durations"], n, "durations")
        weights_data = data["weights"] if "weights" in data else data.get("powers")
        if weights_data is None:
            raise KeyError("instance must contain 'weights' or 'powers'")
        ws = task_map(weights_data, n, "weights")
        precs = data.get("precedences") if "precedences" in data else data.get("precedence", ())
        name = data.get("name") or data.get("id", "unnamed")
        return cls(n, data["m"], data["c"], tuple(ds[i] for i in range(1, n + 1)),
                   tuple(ws[i] for i in range(1, n + 1)), precs, name)

    def to_dict(self) -> dict:
        return dict(name=self.name, n=self.n, m=self.m, c=self.c,
                    durations=list(self.durations), weights=list(self.weights),
                    precedences=[list(e) for e in self.precedences])


def load_json(path: str | Path) -> Any:
    # Reject duplicate keys, including duplicate task IDs, before json loses them.
    def pairs(items):
        result = {}
        for k, v in items:
            if k in result:
                raise ValueError(f"duplicate JSON key: {k}")
            result[k] = v
        return result
    return json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=pairs)


def load_problem(path: str | Path) -> Problem:
    return Problem.from_dict(load_json(path))


def atomic_json(path: str | Path, data: Any) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(target)
