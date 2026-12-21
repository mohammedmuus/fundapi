import random
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd

from ml.extract import pseudonym
from ml.features import FEATURES, build_features, features_for_one
from ml.train import main as train_main


def history(rows):
    return pd.DataFrame(rows, columns=["client", "amount", "created_at"])


class FeatureTests(unittest.TestCase):
    def test_first_subscription_has_no_history(self):
        data = build_features(history([["a", 200000, "2026-12-01T08:00:00+00:00"]]))
        self.assertEqual(data.iloc[0]["prior_count"], 0)
        self.assertEqual(data.iloc[0]["amount_vs_usual"], 1.0)

    def test_usual_amount_only_uses_earlier_subscriptions(self):
        data = build_features(
            history(
                [
                    ["a", 100000, "2026-12-01T08:00:00+00:00"],
                    ["a", 300000, "2026-12-02T08:00:00+00:00"],
                    ["a", 4000000, "2026-12-03T08:00:00+00:00"],
                ]
            )
        )
        last = data.iloc[-1]
        self.assertEqual(last["prior_count"], 2)
        self.assertAlmostEqual(last["amount_vs_usual"], 4000000 / 200000)

    def test_batch_and_single_scoring_build_the_same_features(self):
        when = datetime(2026, 12, 5, 21, 30, tzinfo=UTC)
        data = build_features(
            history(
                [
                    ["a", 100000, "2026-12-01T08:00:00+00:00"],
                    ["a", 300000, "2026-12-02T08:00:00+00:00"],
                    ["a", 900000, when.isoformat()],
                ]
            )
        )
        batch = data.iloc[-1][FEATURES].tolist()
        single = features_for_one(900000, when, prior_count=2, prior_median=200000)
        for left, right in zip(batch, single, strict=True):
            self.assertAlmostEqual(float(left), float(right))


class PseudonymTests(unittest.TestCase):
    def test_same_client_same_code_and_key_matters(self):
        key = b"k" * 32
        self.assertEqual(pseudonym(7, key), pseudonym(7, key))
        self.assertNotEqual(pseudonym(7, key), pseudonym(8, key))
        self.assertNotEqual(pseudonym(7, key), pseudonym(7, b"x" * 32))


class TrainTests(unittest.TestCase):
    def write_csv(self, folder, rows):
        path = Path(folder) / "data.csv"
        pd.DataFrame(rows, columns=["client", "fund", "amount", "created_at"]).to_csv(path)
        return path

    def test_refuses_to_train_on_too_little_data(self):
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_csv(folder, [["a", "ICASH", 100000, "2026-12-01T08:00:00+00:00"]])
            self.assertEqual(train_main(["--data", str(path), "--out", folder]), 2)

    def test_trains_and_writes_model_and_metadata(self):
        rng = random.Random(1)  # noqa: S311 # nosec B311
        start = datetime(2026, 9, 1, 8, tzinfo=UTC)
        rows = []
        for number in range(800):
            client = f"c{number % 40}"
            when = start + timedelta(hours=number * 3)
            rows.append([client, "ICASH", 200000 * rng.uniform(0.8, 1.2), when.isoformat()])
        with tempfile.TemporaryDirectory() as folder:
            path = self.write_csv(folder, rows)
            self.assertEqual(train_main(["--data", str(path), "--out", folder]), 0)
            self.assertTrue((Path(folder) / "model.joblib").exists())
            self.assertIn('"model_sha256"', (Path(folder) / "model.json").read_text())


if __name__ == "__main__":
    unittest.main()
