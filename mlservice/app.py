"""Model service: scores one subscription with the anomaly model.

- Loads the model only after checking its sha256 against model.json, because a model
  file (joblib/pickle) can run code when loaded.
- Every scoring request needs the X-API-Key header.
- Never touches any database and never logs amounts.
"""

import hashlib
import hmac
import json
import os
from decimal import Decimal
from pathlib import Path
from typing import Annotated

import joblib
import pandas as pd
from fastapi import Depends, FastAPI, Header, HTTPException, status
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from ml.features import FEATURES, features_for_one


class ModelIntegrityError(RuntimeError):
    """The model file does not match the fingerprint in model.json."""


class ScoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    amount: Annotated[Decimal, Field(gt=0, le=Decimal("1000000000000"))]
    created_at: AwareDatetime
    prior_count: Annotated[int, Field(ge=0, le=100000)]
    prior_median: Annotated[Decimal, Field(ge=0, le=Decimal("1000000000000"))] = Decimal("0")


class ScoreResponse(BaseModel):
    score: float
    flagged: bool
    model_version: str


def load_model(model_dir):
    folder = Path(model_dir)
    metadata = json.loads((folder / "model.json").read_text())
    model_path = folder / "model.joblib"
    actual = hashlib.sha256(model_path.read_bytes()).hexdigest()
    if not hmac.compare_digest(actual, metadata["model_sha256"]):
        raise ModelIntegrityError(f"{model_path} does not match model.json; refusing to load it.")
    if metadata["features"] != FEATURES:
        raise ModelIntegrityError("The model was trained with different features.")
    return joblib.load(model_path), metadata


def create_app(model_dir, api_key, show_docs=False):
    if len(api_key) < 32:
        raise ValueError("ML_SERVICE_API_KEY must be at least 32 characters.")
    model, metadata = load_model(model_dir)
    app = FastAPI(
        title="fundapi model service",
        docs_url="/docs" if show_docs else None,
        redoc_url=None,
        openapi_url="/openapi.json" if show_docs else None,
    )

    def require_key(x_api_key: Annotated[str, Header()] = ""):
        if not hmac.compare_digest(x_api_key.encode(), api_key.encode()):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or wrong API key.")

    @app.get("/health")
    def health():
        return {"status": "ok", "model_version": metadata["version"]}

    @app.post("/score", dependencies=[Depends(require_key)])
    def score(request: ScoreRequest) -> ScoreResponse:
        row = features_for_one(
            request.amount, request.created_at, request.prior_count, request.prior_median
        )
        value = float(model.decision_function(pd.DataFrame([row], columns=FEATURES))[0])
        return ScoreResponse(
            score=round(value, 4), flagged=value < 0, model_version=metadata["version"]
        )

    return app


def app_from_environment():
    return create_app(
        model_dir=os.environ.get("MODEL_DIR", "/models"),
        api_key=os.environ.get("ML_SERVICE_API_KEY", ""),
        show_docs=os.environ.get("ML_SERVICE_DOCS") == "1",
    )
