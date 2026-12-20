from datetime import datetime

from django.core.management.base import BaseCommand, CommandError

from audit.partitions import ensure_partitions


class Command(BaseCommand):
    help = "Create monthly audit partitions ahead of time. Safe to run repeatedly."

    def add_arguments(self, parser):
        parser.add_argument("--months-ahead", type=int, default=2)
        parser.add_argument("--from", dest="start", help="First month as YYYY-MM")

    def handle(self, *args, **options):
        start = None
        if options["start"]:
            try:
                start = datetime.strptime(options["start"], "%Y-%m").date()
            except ValueError as exc:
                raise CommandError("--from must look like 2026-11") from exc
        for name in ensure_partitions(options["months_ahead"], start):
            self.stdout.write(f"ok {name}")
