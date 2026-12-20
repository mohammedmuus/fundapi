from django.db import models
from django.utils import timezone


class AuditEvent(models.Model):
    """Append-only record of who did what. Stored in a table partitioned by month.

    The database table is created by migration 0001 with raw SQL, because Django cannot
    declare partitioned tables. Its real primary key is (id, created_at), which PostgreSQL
    requires for partitioned tables; id alone is still unique because it comes from one
    identity sequence.
    """

    id = models.BigAutoField(primary_key=True)
    created_at = models.DateTimeField(default=timezone.now)
    actor = models.CharField(max_length=150)
    action = models.CharField(max_length=50)
    target = models.CharField(max_length=100)
    details = models.JSONField(default=dict, blank=True)

    class Meta:
        db_table = "audit_auditevent"
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.created_at:%Y-%m-%d %H:%M} {self.actor} {self.action} {self.target}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValueError("Audit events are append-only and cannot be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValueError("Audit events are append-only and cannot be deleted.")
