"""Copy the columns the model needs from the READ REPLICA into a local CSV file.

Safety rules:
- connects as the read-only ml_reader role (ML_DATABASE_URL in .env);
- refuses to run against the primary database, so training never slows down clients;
- replaces client ids with a keyed hash (ML_PSEUDONYM_KEY), so the file cannot be
  linked back to a person without the key.
"""

import argparse
import csv
import hashlib
import hmac
import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

QUERY = """
    SELECT s.id, s.client_id, f.code, s.amount, s.status, s.created_at
    FROM investments_subscription AS s
    JOIN funds_fund AS f ON f.id = s.fund_id
    WHERE s.created_at >= now() - make_interval(days => %(days)s)
    ORDER BY s.created_at
"""
COLUMNS = ["subscription_id", "client", "fund", "amount", "status", "created_at"]


def pseudonym(client_id, key):
    """Same client gives the same code; without the key nobody can reverse it."""
    return hmac.new(key, str(client_id).encode(), hashlib.sha256).hexdigest()[:16]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=365)
    parser.add_argument("--output", default="ml/data/subscriptions.csv")
    parser.add_argument(
        "--allow-primary",
        action="store_true",
        help="Only for automated tests against a throwaway database.",
    )
    args = parser.parse_args(argv)

    load_dotenv()
    url = os.environ.get("ML_DATABASE_URL")
    key = os.environ.get("ML_PSEUDONYM_KEY", "").encode()
    if not url or len(key) < 32:
        print("Set ML_DATABASE_URL and a ML_PSEUDONYM_KEY of at least 32 characters.")
        return 2

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with psycopg.connect(url) as connection:
        is_replica = connection.execute("SELECT pg_is_in_recovery()").fetchone()[0]
        if not is_replica and not args.allow_primary:
            print(
                "Refusing to read from the primary database. Point ML_DATABASE_URL at the replica."
            )
            return 3
        # A named cursor streams rows from the server instead of loading them all at once.
        with connection.cursor(name="ml_extract") as cursor, output.open("w", newline="") as f:
            cursor.execute(QUERY, {"days": args.days})
            writer = csv.writer(f)
            writer.writerow(COLUMNS)
            for sub_id, client_id, fund, amount, status, created_at in cursor:
                writer.writerow(
                    [
                        sub_id,
                        pseudonym(client_id, key),
                        fund,
                        amount,
                        status,
                        created_at.isoformat(),
                    ]
                )
                count += 1
    print(f"Wrote {count} rows to {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
