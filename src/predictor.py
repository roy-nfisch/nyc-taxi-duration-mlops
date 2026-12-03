"""Load, validate and reuse the saved taxi duration pipeline."""

import hashlib
import math
from pathlib import Path
from typing import Protocol

import numpy as np
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import Pipeline
from sklearn.utils.validation import check_is_fitted
import skops.io

from src.features import DISTANCE_COLUMN, LOCATION_COLUMNS, is_supported_feature
from src.fastapi.schemas import PredictionRequest


class Predictor(Protocol):
    """Inference dependency accepted by the HTTP application.

    Implementations receive a validated trip and return one duration in minutes.
    Artifact loading and server configuration are outside this interface.
    """

    def predict(self, request: PredictionRequest) -> float:
        """Estimate one completed trip without mutating fitted state."""
        ...


class TaxiPredictor:
    """Own one fitted vectorizer/regressor pipeline reused for all requests."""

    def __init__(self, model: Pipeline):
        if not isinstance(model, Pipeline) or len(model.steps) != 2:
            raise ValueError('Expected the saved taxi pipeline.')
        if not isinstance(model[0], DictVectorizer) or not isinstance(model[-1], LinearRegression):
            raise ValueError('Expected DictVectorizer and LinearRegression.')
        check_is_fitted(model)
        names = model[0].get_feature_names_out()
        if DISTANCE_COLUMN not in names or not all(
            any(name.startswith(column + '=') for name in names)
            for column in LOCATION_COLUMNS
        ):
            raise ValueError('Saved pipeline does not have the taxi feature schema.')
        if not all(is_supported_feature(name) for name in names):
            raise ValueError('Saved pipeline has unsupported features.')
        regressor = model[-1]
        if (regressor.n_features_in_ != len(names) or regressor.coef_.shape != (len(names),)
                or np.ndim(regressor.intercept_) != 0):
            raise ValueError('Saved regressor must have matching input width and scalar output.')
        if not np.isfinite(regressor.coef_).all() or not math.isfinite(float(regressor.intercept_)):
            raise ValueError('Saved regressor parameters must be finite.')
        self.model = model
        self.model_sha256: str | None = None

    @classmethod
    def from_artifact(cls, path: Path) -> 'TaxiPredictor':
        """Load a trusted project skops artifact; refuse unknown serialized types.

        Missing, corrupt or incompatible artifacts fail application startup.
        No training, network retrieval or model registration occurs here.
        """
        payload = path.read_bytes()
        predictor = cls(skops.io.loads(payload))
        predictor.model_sha256 = hashlib.sha256(payload).hexdigest()
        return predictor

    def predict(self, request: PredictionRequest) -> float:
        """Return one finite prediction in minutes using the existing fitted state."""
        predictions = self.model.predict([request.features()])
        if len(predictions) != 1 or not math.isfinite(float(predictions[0])):
            raise ValueError('Model did not produce one finite prediction.')
        return float(predictions[0])
