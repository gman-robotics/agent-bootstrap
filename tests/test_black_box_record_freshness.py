"""C1: committed black-box-run.json records must match their fixture case.json.

Report-only freshness check. It compares the recorded case_name, description,
input, and expected against the fixture; it does not rerun fixtures. In the
committed records "cwd" lives inside "input", so the input comparison covers
it. All synthetic test data uses fake commands only.
"""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def stale_fields(record: dict, case: dict) -> list[str]:
    """Names of the fields where the record differs from the fixture case."""
    pairs = (
        ("case_name", record.get("case_name"), case.get("name")),
        ("description", record.get("description"), case.get("description")),
        ("input", record.get("input"), case.get("input")),
        ("expected", record.get("expected"), case.get("expected")),
    )
    return [name for name, got, want in pairs if got != want]


def _record_reasons(root: Path, record_path: Path) -> list[str]:
    record = json.loads(record_path.read_text(encoding="utf-8"))
    rel = record_path.relative_to(root).as_posix()
    fixture = record.get("fixture")
    if not isinstance(fixture, str) or not fixture:
        return [rel + ": missing fixture key"]
    if Path(fixture).is_absolute():
        return [rel + ": absolute fixture path"]
    case_path = root / fixture / "case.json"
    if not case_path.is_file():
        return [rel + ": missing case.json"]
    case = json.loads(case_path.read_text(encoding="utf-8"))
    return [rel + ": differs in " + field for field in stale_fields(record, case)]


def stale_records(root: Path) -> list[str]:
    """One reason line per stale skills/*/black-box-run.json under root."""
    problems: list[str] = []
    for record_path in sorted(root.glob("skills/*/black-box-run.json")):
        problems.extend(_record_reasons(root, record_path))
    return problems


def _case(with_cwd: bool = True) -> dict:
    command_input: dict = {"command": ["echo", "ok"]}
    if with_cwd:
        command_input["cwd"] = "."
    return {
        "name": "synthetic-check",
        "description": "Synthetic fixture for the freshness test.",
        "input": command_input,
        "expected": {"exit_code": 0, "stdout_contains": ["ok"]},
    }


def _record(case: dict, fixture: str = "skills/synthetic/fixtures/synthetic-check") -> dict:
    return {
        "case_name": copy.deepcopy(case["name"]),
        "description": copy.deepcopy(case["description"]),
        "input": copy.deepcopy(case["input"]),
        "expected": copy.deepcopy(case["expected"]),
        "fixture": fixture,
    }


def _write_record(root: Path, skill: str, record: dict) -> None:
    directory = root / "skills" / skill
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "black-box-run.json").write_text(
        json.dumps(record), encoding="utf-8")


class CommittedRecordFreshnessTests(unittest.TestCase):
    def test_committed_records_match_their_fixtures(self) -> None:
        self.assertTrue(list(REPO_ROOT.glob("skills/*/black-box-run.json")))
        problems = stale_records(REPO_ROOT)
        self.assertEqual(
            problems, [],
            "stale black-box records (recapture with "
            "scripts/run_black_box_fixture.py):\n" + "\n".join(problems))


class StaleFieldsTests(unittest.TestCase):
    def test_stale_fields_detects_added_cwd(self) -> None:
        case = _case(with_cwd=True)
        record = _record(_case(with_cwd=False))
        self.assertEqual(stale_fields(record, case), ["input"])

    def test_stale_fields_accepts_matching_record(self) -> None:
        case = _case()
        self.assertEqual(stale_fields(_record(case), case), [])


class StaleRecordsTests(unittest.TestCase):
    def test_missing_or_absolute_fixture_is_stale(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            case = _case()
            no_key = _record(case)
            del no_key["fixture"]
            _write_record(root, "no-key", no_key)
            _write_record(root, "abs-path", _record(
                case, fixture=str(root / "skills" / "abs-path" / "fixtures" / "x")))
            _write_record(root, "absent-case", _record(
                case, fixture="skills/absent-case/fixtures/synthetic-check"))
            fresh_dir = root / "skills" / "fresh" / "fixtures" / "synthetic-check"
            fresh_dir.mkdir(parents=True)
            (fresh_dir / "case.json").write_text(json.dumps(case), encoding="utf-8")
            _write_record(root, "fresh", _record(
                case, fixture="skills/fresh/fixtures/synthetic-check"))
            problems = stale_records(root)
            self.assertEqual(len(problems), 3, problems)
            joined = "\n".join(problems)
            self.assertIn("skills/no-key/black-box-run.json: missing fixture key", joined)
            self.assertIn("skills/abs-path/black-box-run.json: absolute fixture path", joined)
            self.assertIn("skills/absent-case/black-box-run.json: missing case.json", joined)


if __name__ == "__main__":
    unittest.main()
