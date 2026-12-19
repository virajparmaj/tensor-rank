"""Validate the TensorTonic problem catalog offline."""

import argparse
import json
import re
import sys
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

CATALOG = Path("data/processed/tensortonic-problems.jsonl")
PROBLEM_URL = re.compile(r"https://www\.tensortonic\.com/problems/[a-z0-9-]+")
PROBLEM_TEXT_FIELDS = (
    "catalog_id", "title", "url", "difficulty", "category", "access",
    "catalog_summary", "source_updated_at",
)
ASSESSMENT_TEXT_FIELDS = (
    "target_profile", "work_task", "transfer_limit", "evidence_level", "evidence_url",
)


def has_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def require_text_fields(record: dict, fields: tuple[str, ...]) -> None:
    for field in fields:
        if not has_text(record.get(field)):
            raise ValueError(f"{field} must be a nonempty string")


def validate_assessment(assessment: object) -> None:
    if not isinstance(assessment, dict):
        raise ValueError("assessment must be a JSON object")
    require_text_fields(assessment, ASSESSMENT_TEXT_FIELDS)

    score = assessment.get("role_fit_0_to_3")
    if type(score) is not int or not 0 <= score <= 3:
        raise ValueError("role_fit_0_to_3 must be an integer from 0 to 3")

    skills = assessment.get("skills")
    if not isinstance(skills, list) or not skills or not all(map(has_text, skills)):
        raise ValueError("skills must be a nonempty array of nonempty strings")

    url = assessment["evidence_url"]
    try:
        parts = urlsplit(url)
        _ = parts.port  # Accessing the port also checks its syntax and range.
        valid = parts.scheme in ("http", "https") and bool(parts.hostname)
    except ValueError:
        valid = False
    if not valid or any(char.isspace() for char in url) or "\\" in url:
        raise ValueError("evidence_url must be an absolute HTTP(S) URL")


def validate_problem(problem: dict) -> None:
    require_text_fields(problem, PROBLEM_TEXT_FIELDS)

    number = problem.get("number")
    if type(number) is not int or number < 1:
        raise ValueError("number must be a positive integer")
    if not PROBLEM_URL.fullmatch(problem["url"]):
        raise ValueError("url must be a direct TensorTonic problem link")

    topics = problem.get("topics")
    if not isinstance(topics, list) or not all(map(has_text, topics)):
        raise ValueError("topics must be an array of nonempty strings")

    assessments = problem.get("role_fit_assessments")
    if not isinstance(assessments, list):
        raise ValueError("role_fit_assessments must be an array")
    for index, assessment in enumerate(assessments, start=1):
        try:
            validate_assessment(assessment)
        except ValueError as exc:
            raise ValueError(f"role_fit_assessments item {index}: {exc}") from exc


def reject_json_constant(value: str) -> None:
    raise ValueError(f"{value} is not valid JSON")


def read_catalog(path: Path) -> Iterator[dict]:
    """Yield validated records and reject duplicate catalog IDs and URLs."""
    ids: dict[str, int] = {}
    urls: dict[str, int] = {}

    with path.open("rb") as catalog:
        for line_number, line in enumerate(catalog, start=1):
            try:
                problem = json.loads(line.decode("utf-8"), parse_constant=reject_json_constant)
                if not isinstance(problem, dict):
                    raise ValueError("record must be a JSON object")
                validate_problem(problem)
                for field, seen in (("catalog_id", ids), ("url", urls)):
                    first_line = seen.setdefault(problem[field], line_number)
                    if first_line != line_number:
                        raise ValueError(f"duplicate {field} (first seen on line {first_line})")
            except ValueError as exc:
                raise ValueError(f"{path}:{line_number}: {exc}") from exc

            yield problem

    if not ids:
        raise ValueError(f"{path}: catalog is empty")


def validate_catalog(path: Path) -> tuple[int, int, int]:
    problems = reviewed = assessment_count = 0
    for problem in read_catalog(path):
        assessments = problem["role_fit_assessments"]
        problems += 1
        reviewed += bool(assessments)
        assessment_count += len(assessments)
    return problems, reviewed, assessment_count


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "catalog", nargs="?", default=CATALOG, type=Path, help="path to a JSONL catalog"
    )
    args = parser.parse_args()
    try:
        problems, reviewed, assessments = validate_catalog(args.catalog)
    except (OSError, ValueError) as exc:
        print(f"Validation failed: {exc}", file=sys.stderr)
        return 1

    print(
        f"Validated {problems} problems: {assessments} role-fit assessments across "
        f"{reviewed} problems, {problems - reviewed} unreviewed."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
