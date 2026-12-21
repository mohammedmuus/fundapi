"""Train the subscription anomaly model from the extracted CSV.

The model (an Isolation Forest) learns what normal subscriptions look like and gives
each new one a score; unusual ones (much larger than the client's habit, at night)
score low. It flags subscriptions for a human to review. It never blocks money by itself.
"""

import argparse
import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

import joblib
import pandas as pd
import sklearn
from sklearn.ensemble import IsolationForest

from ml.features import FEATURES, build_features


def sha256_of(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", default="ml/data/subscriptions.csv")
    parser.add_argument("--out", default="ml/artifacts")
    parser.add_argument("--contamination", type=float, default=0.02)
    args = parser.parse_args(argv)

    raw = pd.read_csv(args.data)
    if len(raw) < 500:
        print(f"Only {len(raw)} rows; at least 500 are needed to train.")
        return 2

    data = build_features(raw)
    model = IsolationForest(
        n_estimators=200, contamination=args.contamination, random_state=42
    ).fit(data[FEATURES])
    # decision_function: below 0 means "looks unusual" at the chosen contamination.
    data["score"] = model.decision_function(data[FEATURES])
    flagged = data[data["score"] < 0]

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    model_path = out / "model.joblib"
    joblib.dump(model, model_path)
    version = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
    metadata = {
        "version": version,
        "trained_at": datetime.now(UTC).isoformat(),
        "rows": len(data),
        "features": FEATURES,
        "contamination": args.contamination,
        "flagged_share": round(len(flagged) / len(data), 4),
        "sklearn_version": sklearn.__version__,
        "data_sha256": sha256_of(args.data),
        "model_sha256": sha256_of(model_path),
    }
    (out / "model.json").write_text(json.dumps(metadata, indent=2) + "\n")

    print(f"Model {version}: trained on {len(data)} rows, flagged {len(flagged)}.")
    print("Most unusual subscriptions (for a human to check):")
    columns = ["fund", "amount", "amount_vs_usual", "hour", "score"]
    print(flagged.sort_values("score")[columns].head(10).round(3).to_string(index=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
