from datetime import UTC, date, datetime

from django.db import IntegrityError, connection, transaction
from django.test import TestCase
from django.utils import timezone

from audit.models import AuditEvent
from audit.partitions import add_months, ensure_partitions, partition_name


def partition_of(event):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT tableoid::regclass::text FROM audit_auditevent WHERE id = %s", [event.id]
        )
        return cursor.fetchone()[0]


class AuditPartitionTests(TestCase):
    def setUp(self):
        self.this_month = timezone.now().date().replace(day=1)
        ensure_partitions(months_ahead=2)

    def record(self, created_at=None):
        return AuditEvent.objects.create(
            created_at=created_at or timezone.now(),
            actor="root",
            action="nav_published",
            target="ICASH",
            details={"nav_per_unit": "1.4823"},
        )

    def test_add_months_rolls_over_the_year(self):
        self.assertEqual(add_months(date(2026, 12, 1), 1), date(2027, 1, 1))
        self.assertEqual(add_months(date(2026, 11, 1), 14), date(2028, 1, 1))

    def test_event_is_stored_in_its_month_partition(self):
        event = self.record()
        self.assertEqual(partition_of(event), partition_name(self.this_month))

    def test_event_next_month_goes_to_next_partition(self):
        next_month = add_months(self.this_month, 1)
        when = datetime(next_month.year, next_month.month, 15, tzinfo=UTC)
        event = self.record(created_at=when)
        self.assertEqual(partition_of(event), partition_name(next_month))

    def test_insert_without_a_partition_is_refused(self):
        far_future = datetime(2099, 1, 1, tzinfo=UTC)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.record(created_at=far_future)

    def test_ensure_partitions_can_run_twice(self):
        first = ensure_partitions(months_ahead=2)
        second = ensure_partitions(months_ahead=2)
        self.assertEqual(first, second)

    def test_query_for_one_month_scans_only_that_partition(self):
        start = datetime(self.this_month.year, self.this_month.month, 1, tzinfo=UTC)
        end_month = add_months(self.this_month, 1)
        end = datetime(end_month.year, end_month.month, 1, tzinfo=UTC)
        query = AuditEvent.objects.filter(created_at__gte=start, created_at__lt=end)
        plan = query.explain()
        self.assertIn(partition_name(self.this_month), plan)
        self.assertNotIn(partition_name(end_month), plan)

    def test_events_cannot_be_changed_or_deleted(self):
        event = self.record()
        event.action = "edited"
        with self.assertRaises(ValueError):
            event.save()
        with self.assertRaises(ValueError):
            event.delete()
