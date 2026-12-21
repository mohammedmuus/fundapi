import random
import secrets
import shutil
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pandas as pd
from fastapi.testclient import TestClient

from ml.train import main as train_main
from mlservice.app import ModelIntegrityError, create_app

API_KEY = secrets.token_hex(32)


def train_small_model(folder):
    """Clients who invest about 200,000 in daytime hours; nothing unusual."""
    rng = random.Random(3)  # noqa: S311 # nosec B311
    start = datetime(2026, 9, 1, 6, tzinfo=UTC)
    rows = []
    for number in range(1200):
        when = start + timedelta(days=number // 12, hours=number % 10)
        rows.append([f"c{number % 60}", "ICASH", 200000 * rng.uniform(0.7, 1.3), when.isoformat()])
    data = Path(folder) / "data.csv"
    pd.DataFrame(rows, columns=["client", "fund", "amount", "created_at"]).to_csv(data)
    assert train_main(["--data", str(data), "--out", folder]) == 0  # noqa: S101


class ModelServiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.mkdtemp()
        train_small_model(cls.folder)
        cls.client = TestClient(create_app(cls.folder, API_KEY))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder)

    def score(self, body, key=API_KEY):
        return self.client.post("/score", json=body, headers={"X-API-Key": key})

    def body(self, **changes):
        body = {
            "amount": "210000.00",
            "created_at": "2026-12-10T08:30:00+03:00",
            "prior_count": 20,
            "prior_median": "200000.00",
        }
        body.update(changes)
        return body

    def test_health_needs_no_key_and_shows_version(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")

    def test_scoring_needs_the_api_key(self):
        self.assertEqual(self.client.post("/score", json=self.body()).status_code, 401)
        self.assertEqual(self.score(self.body(), key="wrong").status_code, 401)

    def test_normal_subscription_is_not_flagged(self):
        response = self.score(self.body())
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()["flagged"])

    def test_huge_amount_at_night_is_flagged(self):
        response = self.score(
            self.body(amount="7000000.00", created_at="2026-12-10T03:10:00+03:00")
        )
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json()["flagged"])

    def test_bad_input_is_rejected(self):
        for bad in (
            self.body(amount="-5"),
            self.body(created_at="2026-12-10T08:30:00"),
            self.body(prior_count=-1),
            self.body(client_name="Amina"),
        ):
            with self.subTest(bad=bad):
                self.assertEqual(self.score(bad).status_code, 422)

    def test_docs_are_hidden(self):
        self.assertEqual(self.client.get("/docs").status_code, 404)


class ModelIntegrityTests(unittest.TestCase):
    def test_tampered_model_file_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            train_small_model(folder)
            with (Path(folder) / "model.joblib").open("ab") as model_file:
                model_file.write(b"tampered")
            with self.assertRaises(ModelIntegrityError):
                create_app(folder, API_KEY)

    def test_short_api_key_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            train_small_model(folder)
            with self.assertRaises(ValueError):
                create_app(folder, "short")


if __name__ == "__main__":
    unittest.main()
