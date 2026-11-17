"""Compare solver claims against independent enumeration on tiny instances."""
from pathlib import Path
from .contracts import atomic_json, load_json, load_problem
from .exhaustive import solve_exhaustive
from .experiments import run_one
from .validation import validate_schedule


def verify_suite(instance_paths, output, *, configs=(), timeout_sec=30.0, max_nodes=2_000_000):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=False)
    findings = []
    for index, path in enumerate(instance_paths, 1):
        problem = load_problem(path)
        data = load_json(path)
        reference = solve_exhaustive(problem, timeout_sec=timeout_sec, max_nodes=max_nodes)
        issues = []
        if not reference["complete"]:
            issues.append("reference incomplete; no optimality/infeasibility certificate")
        if reference["solution"] is not None:
            report = validate_schedule(problem, reference["solution"], objective=reference["objective"])
            if not report.valid:
                issues.extend(report.errors)
        expected = data.get("expected")
        if expected and reference["complete"]:
            if reference["status"] != expected["status"] or reference["objective"] != expected.get("objective"):
                issues.append("reference differs from fixture's expected result")
        if data.get("witness") is not None:
            report = validate_schedule(problem, data["witness"], objective=(expected or {}).get("objective"))
            if not report.valid:
                issues.extend(report.errors)
        atomic_json(output / f"{index:02d}-instance.json", data)
        atomic_json(output / f"{index:02d}-reference.json", reference)
        checks = []
        for config in configs:
            run = run_one(problem, config, output / f"{index:02d}-{config['name']}", timeout_sec=timeout_sec)
            solver = run["solver_result"]
            errors = list(run["audit_errors"])
            if run["status"] == "ERROR":
                errors.append(f"solver error: {run['stop_reason']}")
            if not reference["complete"]:
                errors.append("cannot certify against an incomplete reference")
            elif run["status"] != reference["status"] or solver.get("objective") != reference["objective"]:
                errors.append(f"expected {reference['status']} / {reference['objective']}; got {run['status']} / {solver.get('objective')}")
            checks.append(dict(config=config["name"], passed=not errors, errors=errors))
        passed = not issues and all(c["passed"] for c in checks)
        findings.append(dict(instance=problem.name, passed=passed, issues=issues,
                             reference_status=reference["status"], reference_objective=reference["objective"], checks=checks))
        print(f"{problem.name}: {'PASS' if passed else 'FAIL'} (reference {reference['status']}, {reference['objective']})", flush=True)
    if not findings:
        raise ValueError("verification suite is empty")
    atomic_json(output / "verification.json", dict(passed=all(f["passed"] for f in findings), findings=findings))
    return all(f["passed"] for f in findings)
