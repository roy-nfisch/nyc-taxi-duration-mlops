"""Validated inference contracts and a saved taxi pipeline's prediction service."""

import math
import os
from pathlib import Path
import re
from typing import Mapping

from dotenv import dotenv_values
import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import Pipeline
from sklearn.utils.validation import check_is_fitted
import skops.io


class ServingSettings(BaseModel):
    """Required deployment settings, injected once at API startup.

    Paths are relative to the process working directory. Process variables
    override literal dotenv values; loading never mutates the environment.
    Host and port configure the module launcher, not inference behavior.
    """

    model_config = ConfigDict(frozen=True, extra='forbid')
    model_path: Path
    host: str
    port: int = Field(strict=True, ge=1, le=65535)

    @field_validator('model_path', 'host', mode='before')
    @classmethod
    def reject_blank(cls, value):
        """Prevent a blank model path from becoming the current directory."""
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError('A nonblank path or host is required.')
        return value

    @classmethod
    def from_environment(
        cls, env_file: Path | None = Path('.env'),
        environ: Mapping[str, str] | None = None,
    ) -> 'ServingSettings':
        """Load only API settings; unrelated training/MLflow keys are ignored."""
        values = dict(dotenv_values(env_file, interpolate=False)) if env_file is not None else {}
        values.update(os.environ if environ is None else environ)
        names = {'model_path': 'TAXI_MODEL_PATH', 'host': 'TAXI_API_HOST', 'port': 'TAXI_API_PORT'}
        missing = [name for name in names.values() if values.get(name) is None]
        if missing:
            raise ValueError('Missing API settings: ' + ', '.join(missing))
        settings = {field: values[name] for field, name in names.items()}
        try:
            settings['port'] = int(settings['port'])
        except (ValueError, TypeError):
            raise ValueError('TAXI_API_PORT must be an integer.') from None
        return cls(**settings)


class PredictionRequest(BaseModel):
    """One completed trip: positive zone IDs and measured distance in miles."""

    model_config = ConfigDict(extra='forbid', strict=True)
    PULocationID: int = Field(gt=0, description='Pickup zone ID')
    DOLocationID: int = Field(gt=0, description='Drop-off zone ID')
    trip_distance: float = Field(gt=0, allow_inf_nan=False, description='Measured distance in miles')

    def features(self) -> dict[str, str | float]:
        """Match the fitted vectorizer's categorical strings without refitting."""
        return {'PULocationID': str(self.PULocationID), 'DOLocationID': str(self.DOLocationID),
                'trip_distance': self.trip_distance}


class PredictionResponse(BaseModel):
    """Raw linear-regression estimate in minutes; values are never clipped."""

    predicted_duration_minutes: float = Field(allow_inf_nan=False)


class TaxiPredictor:
    """Own one fitted vectorizer/regressor pipeline reused for all requests."""

    def __init__(self, model: Pipeline):
        if not isinstance(model, Pipeline) or len(model.steps) != 2:
            raise ValueError('Expected the saved taxi pipeline.')
        if not isinstance(model[0], DictVectorizer) or not isinstance(model[-1], LinearRegression):
            raise ValueError('Expected DictVectorizer and LinearRegression.')
        check_is_fitted(model)
        names = model[0].get_feature_names_out()
        if 'trip_distance' not in names or not all(
            any(name.startswith(column + '=') for name in names)
            for column in ('PULocationID', 'DOLocationID')
        ):
            raise ValueError('Saved pipeline does not have the taxi feature schema.')
        if any(name != 'trip_distance' and re.fullmatch(r'(?:PULocationID|DOLocationID)=[1-9][0-9]*', name) is None
               for name in names):
            raise ValueError('Saved pipeline has unsupported features.')
        regressor = model[-1]
        if (regressor.n_features_in_ != len(names) or regressor.coef_.shape != (len(names),)
                or np.ndim(regressor.intercept_) != 0):
            raise ValueError('Saved regressor must have matching input width and scalar output.')
        if not np.isfinite(regressor.coef_).all() or not math.isfinite(float(regressor.intercept_)):
            raise ValueError('Saved regressor parameters must be finite.')
        self.model = model

    @classmethod
    def from_artifact(cls, path: Path) -> 'TaxiPredictor':
        """Load a trusted project skops artifact; refuse unknown serialized types.

        Missing, corrupt or incompatible artifacts fail application startup.
        No training, network retrieval or model registration occurs here.
        """
        return cls(skops.io.load(path))

    def predict(self, request: PredictionRequest) -> float:
        """Return one finite prediction in minutes using the existing fitted state."""
        predictions = self.model.predict([request.features()])
        if len(predictions) != 1 or not math.isfinite(float(predictions[0])):
            raise ValueError('Model did not produce one finite prediction.')
        return float(predictions[0])
