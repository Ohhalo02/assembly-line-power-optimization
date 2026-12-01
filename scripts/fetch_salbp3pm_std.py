"""Fetch and validate the 89 standard SALBP-3PM benchmark instances from salbp-3pm/cse."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import urllib.request

import _bootstrap  # noqa: F401
from salbpm.contracts import atomic_json, load_problem
from salbpm.sat_compact import compute_station_windows

BASE_URL = "https://raw.githubusercontent.com/salbp-3pm/cse/main"

# Mapping from canonical family name to (IN2 filename, task_power filename) in salbp-3pm/cse.
FAMILY_FILES = {
    "MERTENS": ("MERTENS.IN2", "MERTENS.txt"),
    "BOWMAN": ("BOWMAN.IN2", "BOWMAN.txt"),
    "JAESCHKE": ("JAESCHKE.IN2", "JAESCHKE.txt"),
    "JACKSON": ("JACKSON.IN2", "JACKSON.txt"),
    "MANSOOR": ("MANSOOR.IN2", "MANSOOR.txt"),
    "MITCHELL": ("MITCHELL.IN2", "MITCHELL.txt"),
    "ROSZIEG": ("ROSZIEG.IN2", "ROSZIEG.txt"),
    "HESKIA": ("HESKIA.IN2", "HESKIA.txt"),
    "BUXEY": ("BUXEY.IN2", "BUXEY.txt"),
    "SAWYER": ("SAWYER.IN2", "SAWYER2.txt"),
    "GUNTHER": ("GUNTHER.IN2", "GUNTHER.txt"),
    "WARNECKE": ("WARNECKE.IN2", "WARNECKER.txt"),
    "LUTZ2": ("Lutz2.IN2", "Lutz2.txt"),
}

# Exact 89-instance suite matching salbp-3pm/cse/results/ORG_Eval.xlsx (39 Easy + 50 Hard).
STANDARD_INSTANCES: list[tuple[str, str, int, int]] = [
    # Easy (39)
    ("easy", "MERTENS", 6, 6),
    ("easy", "MERTENS", 2, 18),
    ("easy", "MERTENS", 5, 7),
    ("easy", "MERTENS", 5, 8),
    ("easy", "MERTENS", 3, 10),
    ("easy", "MERTENS", 2, 15),
    ("easy", "BOWMAN", 5, 20),
    ("easy", "JAESCHKE", 8, 6),
    ("easy", "JAESCHKE", 7, 7),
    ("easy", "JAESCHKE", 6, 8),
    ("easy", "JAESCHKE", 4, 10),
    ("easy", "JAESCHKE", 3, 18),
    ("easy", "JACKSON", 8, 7),
    ("easy", "JACKSON", 3, 21),
    ("easy", "JACKSON", 6, 9),
    ("easy", "JACKSON", 5, 10),
    ("easy", "JACKSON", 4, 13),
    ("easy", "JACKSON", 4, 14),
    ("easy", "MANSOOR", 4, 48),
    ("easy", "MANSOOR", 2, 94),
    ("easy", "MANSOOR", 3, 62),
    ("easy", "MITCHELL", 8, 14),
    ("easy", "MITCHELL", 3, 39),
    ("easy", "MITCHELL", 8, 15),
    ("easy", "MITCHELL", 5, 21),
    ("easy", "MITCHELL", 5, 26),
    ("easy", "MITCHELL", 3, 35),
    ("easy", "ROSZIEG", 10, 14),
    ("easy", "ROSZIEG", 4, 32),
    ("easy", "ROSZIEG", 6, 25),
    ("easy", "ROSZIEG", 8, 16),
    ("easy", "ROSZIEG", 8, 18),
    ("easy", "ROSZIEG", 6, 21),
    ("easy", "HESKIA", 8, 138),
    ("easy", "HESKIA", 3, 342),
    ("easy", "HESKIA", 5, 205),
    ("easy", "HESKIA", 5, 216),
    ("easy", "HESKIA", 4, 256),
    ("easy", "HESKIA", 4, 324),
    # Hard (50)
    ("hard", "BUXEY", 7, 47),
    ("hard", "BUXEY", 8, 41),
    ("hard", "BUXEY", 11, 33),
    ("hard", "BUXEY", 13, 27),
    ("hard", "BUXEY", 12, 30),
    ("hard", "BUXEY", 7, 54),
    ("hard", "BUXEY", 10, 36),
    ("hard", "SAWYER", 14, 25),
    ("hard", "SAWYER", 7, 47),
    ("hard", "SAWYER", 8, 41),
    ("hard", "SAWYER", 12, 30),
    ("hard", "SAWYER", 13, 27),
    ("hard", "SAWYER", 11, 33),
    ("hard", "SAWYER", 10, 36),
    ("hard", "SAWYER", 7, 54),
    ("hard", "SAWYER", 5, 75),
    ("hard", "GUNTHER", 9, 54),
    ("hard", "GUNTHER", 9, 61),
    ("hard", "GUNTHER", 14, 41),
    ("hard", "GUNTHER", 12, 44),
    ("hard", "GUNTHER", 11, 49),
    ("hard", "GUNTHER", 8, 69),
    ("hard", "GUNTHER", 7, 81),
    ("hard", "WARNECKE", 25, 65),
    ("hard", "WARNECKE", 31, 54),
    ("hard", "WARNECKE", 29, 56),
    ("hard", "WARNECKE", 29, 58),
    ("hard", "WARNECKE", 27, 60),
    ("hard", "WARNECKE", 27, 62),
    ("hard", "WARNECKE", 24, 68),
    ("hard", "WARNECKE", 23, 71),
    ("hard", "WARNECKE", 22, 74),
    ("hard", "WARNECKE", 21, 78),
    ("hard", "WARNECKE", 20, 82),
    ("hard", "WARNECKE", 19, 86),
    ("hard", "WARNECKE", 17, 92),
    ("hard", "WARNECKE", 17, 97),
    ("hard", "WARNECKE", 15, 104),
    ("hard", "WARNECKE", 14, 111),
    ("hard", "LUTZ2", 49, 11),
    ("hard", "LUTZ2", 44, 12),
    ("hard", "LUTZ2", 40, 13),
    ("hard", "LUTZ2", 37, 14),
    ("hard", "LUTZ2", 34, 15),
    ("hard", "LUTZ2", 31, 16),
    ("hard", "LUTZ2", 29, 17),
    ("hard", "LUTZ2", 28, 18),
    ("hard", "LUTZ2", 26, 19),
    ("hard", "LUTZ2", 25, 20),
    ("hard", "LUTZ2", 24, 21),
]


def _fetch_bytes(rel_path: str) -> bytes:
    url = f"{BASE_URL}/{rel_path}"
    req = urllib.request.Request(url, headers={"User-Agent": "python-salbpm"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def _parse_in2(text: str) -> tuple[int, list[int], list[list[int]]]:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    n = int(lines[0])
    durations = [int(lines[i]) for i in range(1, n + 1)]
    edges: list[list[int]] = []
    for ln in lines[n + 1 :]:
        if ln.startswith("-1"):
            break
        u_str, v_str = ln.split(",")
        edges.append([int(u_str), int(v_str)])
    return n, durations, edges


def _parse_weights(text: str, n: int) -> list[int]:
    weights = [int(ln.strip()) for ln in text.splitlines() if ln.strip()]
    if len(weights) != n:
        raise ValueError(f"Expected {n} task weights, got {len(weights)}")
    return weights


def main() -> int:
    root = _bootstrap.ROOT
    out_dir = root / "instances" / "salbp3pm_std"
    manifest_path = root / "instances" / "salbp3pm_std_manifest.json"
    out_dir.mkdir(parents=True, exist_ok=True)

    family_cache: dict[str, dict] = {}
    for fam, (in2_name, pow_name) in FAMILY_FILES.items():
        in2_raw = _fetch_bytes(f"presedent_graph/{in2_name}")
        pow_raw = _fetch_bytes(f"task_power/{pow_name}")
        n, durations, edges = _parse_in2(in2_raw.decode("utf-8", errors="replace"))
        weights = _parse_weights(pow_raw.decode("utf-8", errors="replace"), n)
        family_cache[fam] = {
            "n": n,
            "durations": durations,
            "weights": weights,
            "precedences": edges,
            "in2_url": f"{BASE_URL}/presedent_graph/{in2_name}",
            "power_url": f"{BASE_URL}/task_power/{pow_name}",
            "in2_sha256": hashlib.sha256(in2_raw).hexdigest(),
            "power_sha256": hashlib.sha256(pow_raw).hexdigest(),
        }

    manifest_entries = []
    seen_names: set[str] = set()
    for idx, (tier, fam, m, c) in enumerate(STANDARD_INSTANCES, 1):
        base = family_cache[fam]
        n = base["n"]
        durations = base["durations"]
        weights = base["weights"]
        edges = base["precedences"]
        name = f"{fam.lower()}_c{c}_m{m}"
        if name in seen_names:
            raise ValueError(f"Duplicate instance name: {name}")
        seen_names.add(name)

        earliest, latest, _ = compute_station_windows(
            n,
            m,
            c,
            {i + 1: durations[i] for i in range(n)},
            [(u, v) for u, v in edges],
        )
        if earliest is None or latest is None:
            raise ValueError(f"Instance {name} failed station-window feasibility validation")

        total_energy = sum(d * w for d, w in zip(durations, weights))
        lb = max(max(weights), math.ceil(total_energy / c))
        ub = sum(sorted(weights, reverse=True)[: min(m, n)])

        filename = f"{idx:02d}_{tier}_{name}.json"
        file_path = out_dir / filename
        payload = {
            "name": name,
            "n": n,
            "m": m,
            "c": c,
            "durations": durations,
            "weights": weights,
            "precedences": edges,
            "source": {
                "repository": "https://github.com/salbp-3pm/cse",
                "in2_url": base["in2_url"],
                "power_url": base["power_url"],
                "in2_sha256": base["in2_sha256"],
                "power_sha256": base["power_sha256"],
                "tier": tier,
                "family": fam,
            },
        }
        atomic_json(file_path, payload)
        problem = load_problem(file_path)
        file_sha = hashlib.sha256(file_path.read_bytes()).hexdigest()
        manifest_entries.append(
            {
                "index": idx,
                "filename": filename,
                "name": problem.name,
                "tier": tier,
                "family": fam,
                "n": n,
                "m": m,
                "c": c,
                "edges": len(edges),
                "lb": lb,
                "ub": ub,
                "sha256": file_sha,
                "in2_url": base["in2_url"],
                "power_url": base["power_url"],
            }
        )

    atomic_json(
        manifest_path,
        {
            "source_repository": "https://github.com/salbp-3pm/cse",
            "total_instances": len(manifest_entries),
            "easy_count": sum(1 for e in manifest_entries if e["tier"] == "easy"),
            "hard_count": sum(1 for e in manifest_entries if e["tier"] == "hard"),
            "instances": manifest_entries,
        },
    )
    print(f"Generated and validated {len(manifest_entries)} instances in {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
