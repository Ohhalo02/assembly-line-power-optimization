"""Validate a schedule JSON (or result JSON with a solution field)."""
import argparse
import json
import _bootstrap
from salbpm.contracts import load_json, load_problem
from salbpm.validation import validate_schedule


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("instance")
    parser.add_argument("schedule")
    args = parser.parse_args()
    try:
        problem, data = load_problem(args.instance), load_json(args.schedule)
        if not isinstance(data, dict):
            raise ValueError("schedule/result must be a JSON object")
        if "solver_result" in data:
            data = data["solver_result"]
        if not isinstance(data, dict):
            raise ValueError("solver_result must be a JSON object")
        report = validate_schedule(problem, data.get("solution", data), objective=data.get("objective"))
        print(json.dumps(report.to_dict(), ensure_ascii=False, indent=2))
        return 0 if report.valid else 1
    except (ValueError, KeyError, TypeError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    raise SystemExit(main())
