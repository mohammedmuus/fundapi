"""Create monthly partitions for the audit table ahead of time."""

from datetime import date

from django.db import connections
from django.utils import timezone

PARENT_TABLE = "audit_auditevent"


def add_months(month_start: date, months: int) -> date:
    index = month_start.month - 1 + months
    return date(month_start.year + index // 12, index % 12 + 1, 1)


def partition_name(month_start: date) -> str:
    return f"{PARENT_TABLE}_{month_start:%Y_%m}"


def ensure_partitions(months_ahead: int = 2, start: date | None = None, using: str = "default"):
    """Create the partition for the start month and the next months_ahead months.

    Safe to run any number of times: existing partitions are left alone.
    Month boundaries are in UTC, the time zone PostgreSQL stores timestamps in.
    Returns the names of the partitions checked.
    """
    first = (start or timezone.now().date()).replace(day=1)
    names = []
    with connections[using].cursor() as cursor:
        for offset in range(months_ahead + 1):
            month = add_months(first, offset)
            name = partition_name(month)
            cursor.execute(
                f"CREATE TABLE IF NOT EXISTS {name} PARTITION OF {PARENT_TABLE} "
                "FOR VALUES FROM (%s) TO (%s)",
                [f"{month} 00:00:00+00", f"{add_months(month, 1)} 00:00:00+00"],
            )
            names.append(name)
    return names
