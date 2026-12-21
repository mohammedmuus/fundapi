"""Turn subscriptions into the numbers the anomaly model learns from.

The same rules are used for training (many rows at once) and for scoring one new
subscription, so the model always sees features built the same way.
"""

import math
from zoneinfo import ZoneInfo

import pandas as pd

LOCAL_TIME = ZoneInfo("Africa/Dar_es_Salaam")

# The order matters: the model expects the columns in exactly this order.
FEATURES = ["log_amount", "prior_count", "amount_vs_usual", "hour", "is_weekend"]


def build_features(df):
    """Build features for many subscriptions. Needs columns client, amount, created_at."""
    data = df.sort_values("created_at").copy()
    data["amount"] = data["amount"].astype(float)
    local = pd.to_datetime(data["created_at"], utc=True).dt.tz_convert(LOCAL_TIME)
    by_client = data.groupby("client")["amount"]
    data["prior_count"] = by_client.cumcount()
    usual = by_client.transform(lambda amounts: amounts.shift().expanding().median())
    data["amount_vs_usual"] = (data["amount"] / usual).fillna(1.0)
    data["log_amount"] = data["amount"].map(math.log10)
    data["hour"] = local.dt.hour
    data["is_weekend"] = (local.dt.day_of_week >= 5).astype(int)
    return data


def features_for_one(amount, created_at, prior_count, prior_median):
    """Build features for one new subscription, using the client's earlier history."""
    amount = float(amount)
    local = created_at.astimezone(LOCAL_TIME)
    amount_vs_usual = amount / float(prior_median) if prior_count and prior_median else 1.0
    return [
        math.log10(amount),
        int(prior_count),
        amount_vs_usual,
        local.hour,
        int(local.weekday() >= 5),
    ]
