from unittest import mock

from django.db import DatabaseError
from django.test import TestCase


class HealthEndpointTests(TestCase):
    def test_health_answers_without_touching_the_database(self):
        with self.assertNumQueries(0):
            response = self.client.get("/health/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})

    def test_ready_checks_the_database(self):
        response = self.client.get("/ready/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready"})

    def test_ready_reports_503_when_the_database_is_down(self):
        with mock.patch("config.health.connection.cursor", side_effect=DatabaseError):
            response = self.client.get("/ready/")
        self.assertEqual(response.status_code, 503)
