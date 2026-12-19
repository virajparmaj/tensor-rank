import csv
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tensor_rank.rank import importance, ranked, score_problem
from tensor_rank.validate import CATALOG, read_catalog

PROFILES = {
    "fraud_ml": {"weight": 40, "title_signals": ["point in time"], "supporting_topics": []},
    "credit_risk": {"weight": 60, "title_signals": [], "supporting_topics": ["Data Processing"]},
}
FOUNDATIONS = {"default": 1, "topics": {"Data Processing": 2, "Time Series": 3}}


def problem(catalog_id="free:example", reviews=()):
    return {
        "catalog_id": catalog_id,
        "title": "Point-in-Time Example",
        "topics": ["Data Processing", "Time Series"],
        "role_fit_assessments": list(reviews),
    }


class ScoreTests(unittest.TestCase):
    def test_reviewed_zero_overrides_metadata_for_its_profile_only(self):
        review = {
            "target_profile": "fraud_ml",
            "role_fit_0_to_3": 0,
            "evidence_level": "prompt_reviewed",
            "evidence_url": "https://www.tensortonic.com/problems/example",
        }
        provisional = score_problem(problem(), PROFILES, FOUNDATIONS)
        reviewed = score_problem(problem(reviews=[review]), PROFILES, FOUNDATIONS)
        self.assertEqual(provisional.fits["fraud_ml"].value, 2)
        self.assertEqual(reviewed.fits["fraud_ml"].value, 0)
        self.assertEqual(reviewed.fits["fraud_ml"].evidence_url, review["evidence_url"])
        self.assertEqual(reviewed.fits["credit_risk"], provisional.fits["credit_risk"])
        self.assertEqual(reviewed.fits["credit_risk"].evidence_level, "metadata_only")
        self.assertEqual(reviewed.foundation, provisional.foundation)
        self.assertEqual(reviewed.foundation, 3)
        self.assertEqual(reviewed.role_fit, 0.60)
        self.assertEqual(reviewed.score, 50.00)

    def test_importance_endpoints_and_weight_ratio(self):
        self.assertEqual(importance(0, 0), 0)
        self.assertEqual(importance(3, 3), 100)
        self.assertEqual(importance(3, 0), 62.5)
        self.assertEqual(importance(0, 3), 37.5)

    def test_ties_share_a_rank_in_catalog_id_order(self):
        first = score_problem(problem("free:a"), PROFILES, FOUNDATIONS)
        second = score_problem(problem("free:b"), PROFILES, FOUNDATIONS)
        last = score_problem(dict(problem("free:c"), title="Other", topics=[]), PROFILES, FOUNDATIONS)
        self.assertEqual(ranked([last, second, first], lambda row: row.score), [
            (1, first), (1, second), (3, last),
        ])


class RankingExportTests(unittest.TestCase):
    def test_both_rankings_cover_the_seed_and_preserve_review_evidence(self):
        seed = CATALOG.read_bytes()
        catalog = {row["catalog_id"]: row for row in read_catalog(CATALOG)}
        true_reviews = {
            (catalog_id, review["target_profile"]): (
                str(review["role_fit_0_to_3"]), review["evidence_level"], review["evidence_url"],
            )
            for catalog_id, problem in catalog.items()
            for review in problem["role_fit_assessments"]
        }
        exports = {}
        with tempfile.TemporaryDirectory() as folder:
            command = [sys.executable, "-m", "tensor_rank.rank", "--out", folder]
            subprocess.run(command, check=True, capture_output=True, text=True)
            output = Path(folder)
            first_run = {path.name: path.read_bytes() for path in output.iterdir()}
            subprocess.run(command, check=True, capture_output=True, text=True)
            self.assertEqual(first_run, {path.name: path.read_bytes() for path in output.iterdir()})

            for track in ("fintech", "quant"):
                with (output / f"{track}.csv").open(newline="", encoding="utf-8") as file:
                    rows = list(csv.DictReader(file))
                self.assertEqual(len(rows), len(catalog))
                self.assertEqual({row["catalog_id"] for row in rows}, catalog.keys())
                exports[track] = {row["catalog_id"]: row["foundations_0_to_3"] for row in rows}
                for row in rows:
                    catalog_id = row["catalog_id"]
                    self.assertEqual(row["url"], catalog[catalog_id]["url"])
                    for column in row:
                        if not column.endswith("_evidence_url"):
                            continue
                        profile = column.removesuffix("_evidence_url")
                        key = (catalog_id, profile)
                        if key in true_reviews:
                            self.assertEqual(
                                (row[f"{profile}_role_fit_0_to_3"], row[f"{profile}_evidence_level"],
                                 row[column]),
                                true_reviews.pop(key),
                            )
                        else:
                            self.assertEqual(row[f"{profile}_evidence_level"], "metadata_only")
                            self.assertEqual(row[column], "")
        self.assertEqual(true_reviews, {})
        self.assertEqual(exports["fintech"], exports["quant"])
        self.assertEqual(CATALOG.read_bytes(), seed)
