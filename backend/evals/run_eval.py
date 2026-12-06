"""Evaluate synthetic, offline cases using the same regression paths as the app."""
import argparse
from collections import Counter, defaultdict
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

import pytest


class Results:
    def __init__(self, root):
        self.root = root
        self.outcomes = {}

    def pytest_runtest_logreport(self, report):
        file, *parts = report.nodeid.split("::")
        path = Path(file)
        if path.is_absolute():
            file = path.relative_to(self.root.parent).as_posix()
        else:
            file = path.as_posix()
        key = "::".join([file.removeprefix("backend/"), *parts])
        if report.failed:
            self.outcomes[key] = "failed"
        elif report.skipped and self.outcomes.get(key) != "failed":
            self.outcomes[key] = "skipped"
        elif report.when == "call" and report.passed:
            self.outcomes[key] = "passed"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", required=True)
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    sys.path.insert(0, str(root))
    cases = json.loads(Path(__file__).with_name("cases.json").read_text(encoding="utf-8"))
    keys = {case["id"]: case.get("test", f"evals/test_cases.py::test_routing[{case['id']}]")
            for case in cases}
    if len(cases) < 40 or len(keys) != len(cases):
        parser.error("expected at least 40 cases with unique IDs")
    for key in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE"):
        os.environ[key] = "1"
    for key in ("QNAI_API_KEY", "DASHSCOPE_API_KEY", "BAIDU_MAPS_API_KEY", "MIAOBAN_MEMORY_EMBEDDING_MODEL"):
        os.environ.pop(key, None)

    results = Results(root)
    with TemporaryDirectory(prefix="miaoban-eval-") as data:
        os.environ["MIAOBAN_DATA_DIR"] = data
        targets = [str(root / "evals" / "test_cases.py")]
        targets += [str(root / case["test"]) for case in cases if "test" in case]
        status = pytest.main(["-q", *targets], plugins=[results])

    by_category = defaultdict(Counter)
    report_cases = []
    for case in cases:
        outcome = results.outcomes.get(keys[case["id"]], "missing")
        by_category[case["category"]][outcome] += 1
        report_cases.append({"id": case["id"], "category": case["category"], "status": outcome})
    passed = sum(item["status"] == "passed" for item in report_cases)
    report = {"offline": True, "total": len(cases), "passed": passed,
              "pass_rate": round(passed / len(cases), 4), "categories": dict(by_category),
              "cases": report_cases}
    print(json.dumps(report, indent=2))
    if args.output:
        args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return int(status != pytest.ExitCode.OK or passed != len(cases))


if __name__ == "__main__":
    raise SystemExit(main())
