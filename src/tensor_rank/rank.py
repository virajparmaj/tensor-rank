"""Generate Fintech and Quant rankings from a local TensorTonic catalog."""

import argparse
import csv
import json
import os
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from .validate import CATALOG, read_catalog

PROFILES = Path("profiles")
REPORTS = Path("reports/catalog")
TRACKS = ("fintech", "quant")


@dataclass(frozen=True)
class RoleFit:
    value: int
    basis: str
    evidence_level: str = "metadata_only"
    evidence_url: str = ""


@dataclass(frozen=True)
class ScoredProblem:
    problem: dict
    role_fit: float
    foundation: int
    foundation_basis: str
    score: float
    fits: dict[str, RoleFit]
    profile_scores: dict[str, float]


def review_by_profile(problem: dict) -> dict[str, dict]:
    reviews = {}
    for review in problem["role_fit_assessments"]:
        profile_id = review["target_profile"]
        if profile_id in reviews:
            raise ValueError(f"{problem['catalog_id']} has multiple assessments for {profile_id}")
        reviews[profile_id] = review
    return reviews


def estimate_role_fit(title: str, topics: set[str], profile: dict) -> RoleFit:
    for phrase in profile["title_signals"]:
        if f" {phrase} " in title:
            return RoleFit(2, f"title match: {phrase}")
    matches = sorted(topics.intersection(profile["supporting_topics"]))
    if matches:
        return RoleFit(1, f"supporting topics: {', '.join(matches)}")
    return RoleFit(0, "no configured metadata match")


def estimate_foundation(topics: set[str], rubric: dict) -> tuple[int, str]:
    topic_values = rubric["topics"]
    matches = topics.intersection(topic_values)
    if not matches:
        return rubric["default"], "metadata baseline"
    value = max(topic_values[topic] for topic in matches)
    strongest = sorted(topic for topic in matches if topic_values[topic] == value)
    return value, f"topics: {', '.join(strongest)}"


def importance(role_fit: float, foundation: int) -> float:
    # Leet Rank's role-fit and foundation weights, normalized to this rubric.
    return round(100 * (5 * role_fit + 3 * foundation) / 24, 2)


def score_problem(problem: dict, profiles: dict, foundation_rubric: dict) -> ScoredProblem:
    reviews = review_by_profile(problem)
    title = f" {re.sub(r'[^a-z0-9]+', ' ', problem['title'].casefold()).strip()} "
    topics = set(problem["topics"])
    foundation, basis = estimate_foundation(topics, foundation_rubric)
    fits = {}
    for profile_id, profile in profiles.items():
        review = reviews.get(profile_id)
        if review is None:
            fits[profile_id] = estimate_role_fit(title, topics, profile)
        else:
            fits[profile_id] = RoleFit(
                review["role_fit_0_to_3"], "seed assessment",
                review["evidence_level"], review["evidence_url"],
            )
    role_fit = sum(profile["weight"] * fits[key].value for key, profile in profiles.items()) / 100
    return ScoredProblem(
        problem, role_fit, foundation, basis, importance(role_fit, foundation), fits,
        {key: importance(fit.value, foundation) for key, fit in fits.items()},
    )


def ranked(
    problems: list[ScoredProblem], score: Callable[[ScoredProblem], float]
) -> list[tuple[int, ScoredProblem]]:
    result = []
    previous = None
    for position, row in enumerate(
        sorted(problems, key=lambda item: (-score(item), item.problem["catalog_id"])), start=1
    ):
        value = score(row)
        if value != previous:
            rank = position
        result.append((rank, row))
        previous = value
    return result


def write_csv(
    path: Path,
    overall: list[tuple[int, ScoredProblem]],
    by_profile: dict[str, list[tuple[int, ScoredProblem]]],
) -> None:
    columns = [
        "rank", "catalog_id", "title", "url", "difficulty", "access", "score_0_to_100",
        "role_fit_0_to_3", "foundations_0_to_3", "foundations_basis", "profile_reviews",
    ]
    profile_columns = [
        "rank", "score_0_to_100", "role_fit_0_to_3", "role_fit_basis", "evidence_level", "evidence_url",
    ]
    ranks = {
        key: {row.problem["catalog_id"]: rank for rank, row in results}
        for key, results in by_profile.items()
    }
    with path.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output)
        writer.writerow(columns + [f"{key}_{column}" for key in ranks for column in profile_columns])
        for rank, row in overall:
            problem = row.problem
            values = [
                rank, problem["catalog_id"], problem["title"], problem["url"], problem["difficulty"],
                problem["access"], f"{row.score:.2f}", f"{row.role_fit:.2f}", row.foundation,
                row.foundation_basis, sum(bool(fit.evidence_url) for fit in row.fits.values()),
            ]
            for key, fit in row.fits.items():
                values.extend([
                    ranks[key][problem["catalog_id"]], f"{row.profile_scores[key]:.2f}", fit.value,
                    fit.basis, fit.evidence_level, fit.evidence_url,
                ])
            writer.writerow(values)


def problem_link(problem: dict) -> str:
    title = re.sub(r"([\[\]|])", r"\\\1", problem["title"])
    return f"[{title}]({problem['url']})"


def score_table(
    ranking: list[tuple[int, ScoredProblem]], limit: int, profile_id: str | None = None
) -> list[str]:
    lines = [
        "| Rank | Problem | Difficulty | Access | Score / 100 | Role fit / 3 | Foundations / 3 | Evidence |",
        "| ---: | --- | --- | --- | ---: | ---: | ---: | --- |",
    ]
    for rank, row in ranking[:limit]:
        if profile_id is None:
            value, role = row.score, f"{row.role_fit:.2f}"
            count = sum(bool(fit.evidence_url) for fit in row.fits.values())
            evidence = f"{count}/{len(row.fits)} assessed" if count else "Metadata only"
        else:
            value = row.profile_scores[profile_id]
            fit = row.fits[profile_id]
            role = str(fit.value)
            evidence = fit.evidence_level.replace("_", " ").capitalize()
            if fit.evidence_url:
                evidence = f"[{evidence}]({fit.evidence_url})"
        lines.append(
            f"| {rank} | {problem_link(row.problem)} | {row.problem['difficulty']} | "
            f"{row.problem['access']} | {value:.2f} | {role} | {row.foundation} | {evidence} |"
        )
    return lines


def write_markdown(
    path: Path,
    config: dict,
    overall: list[tuple[int, ScoredProblem]],
    by_profile: dict[str, list[tuple[int, ScoredProblem]]],
) -> None:
    profiles = config["profiles"]
    mix = " · ".join(f"{profile['name']} {profile['weight']}%" for profile in profiles.values())
    readme = quote(os.path.relpath("README.md", path.parent))
    plan = quote(os.path.relpath("study-plan/solve-order.md", path.parent))
    lines = [
        f"# {config['name']} Rank", "", mix, "",
        f"[Scoring method]({readme}#how-scores-work) · [Reviewed solve order]({plan})", "",
        f"The full local ranking contains {len(overall)} problems in `{path.stem}.csv`. "
        "Role fits without a seed assessment and all foundation ratings are metadata estimates. "
        "Equal scores share a rank. Lists display up to 25 problems overall and 10 per profile.", "",
        "## Overall ranking", "", *score_table(overall, 25), "",
    ]
    for key, profile in profiles.items():
        ranking = by_profile[key]
        reviewed = [(rank, row) for rank, row in ranking if row.fits[key].evidence_url]
        lines.extend([f"## {profile['name']}", "", profile["work"], ""])
        lines.extend([*score_table(ranking, 10, key), ""])
        lines.append(f"### {profile['name']} seed assessments")
        if reviewed:
            lines.extend(["", *score_table(reviewed, len(reviewed), key), ""])
        else:
            lines.extend(["", "This profile has metadata estimates only.", ""])
    path.write_text("\n".join(lines), encoding="utf-8")


def load_config() -> tuple[dict, dict]:
    tracks = {}
    for track in TRACKS:
        path = PROFILES / f"{track}.json"
        config = json.loads(path.read_text(encoding="utf-8"))
        weights = [profile["weight"] for profile in config["profiles"].values()]
        if any(type(weight) is not int or weight < 0 for weight in weights) or sum(weights) != 100:
            raise ValueError(f"{path}: profile weights must be nonnegative integers totaling 100")
        tracks[track] = config
    path = PROFILES / "foundations.json"
    foundations = json.loads(path.read_text(encoding="utf-8"))
    values = [foundations["default"], *foundations["topics"].values()]
    if any(type(value) is not int or not 0 <= value <= 3 for value in values):
        raise ValueError(f"{path}: foundation ratings must be integers from 0 to 3")
    return tracks, foundations


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=CATALOG, help="input JSONL catalog")
    parser.add_argument("--out", type=Path, default=REPORTS, help="output directory")
    args = parser.parse_args()

    try:
        tracks, foundation_rubric = load_config()
        problems = list(read_catalog(args.catalog))
        scores = {
            track: [score_problem(problem, config["profiles"], foundation_rubric) for problem in problems]
            for track, config in tracks.items()
        }
        args.out.mkdir(parents=True, exist_ok=True)
        for track, config in tracks.items():
            overall = ranked(scores[track], lambda row: row.score)
            by_profile = {
                key: ranked(scores[track], lambda row, profile_id=key: row.profile_scores[profile_id])
                for key in config["profiles"]
            }
            write_csv(args.out / f"{track}.csv", overall, by_profile)
            write_markdown(args.out / f"{track}.md", config, overall, by_profile)
            reviewed = sum(bool(fit.evidence_url) for _, row in overall for fit in row.fits.values())
            print(f"{config['name']}: ranked {len(overall)} problems, using {reviewed} seed assessments.")
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(f"Ranking failed: {exc}", file=sys.stderr)
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())
