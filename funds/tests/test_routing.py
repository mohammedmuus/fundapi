from django.test import SimpleTestCase

from config.routers import PrimaryReplicaRouter
from funds.models import Fund, FundNav
from investments.models import Holding, Subscription


class PrimaryReplicaRouterTests(SimpleTestCase):
    def setUp(self):
        self.router = PrimaryReplicaRouter()

    def test_public_fund_reads_use_replica(self):
        self.assertEqual(self.router.db_for_read(Fund), "replica")
        self.assertEqual(self.router.db_for_read(FundNav), "replica")

    def test_money_reads_stay_on_primary(self):
        self.assertEqual(self.router.db_for_read(Subscription), "default")
        self.assertEqual(self.router.db_for_read(Holding), "default")

    def test_all_writes_go_to_primary(self):
        self.assertEqual(self.router.db_for_write(Fund), "default")
        self.assertEqual(self.router.db_for_write(Subscription), "default")

    def test_migrations_run_only_on_primary(self):
        self.assertTrue(self.router.allow_migrate("default", "funds"))
        self.assertFalse(self.router.allow_migrate("replica", "funds"))
