"""Validate API settings, inference schemas and fitted pipeline behavior."""

import os
from pathlib import Path

import pandas as pd
import pytest
from pydantic import ValidationError
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import make_pipeline

from src.config import ServingSettings
from src.fastapi.schemas import PredictionRequest
from src.features import FEATURES, TARGET
from src.predictor import TaxiPredictor
from src.preprocess import preprocess
from src.train import train_model


@pytest.mark.unit
def test_settings_require_paths_host_and_a_valid_port():
    """Require nonblank serving paths/host and a strict valid TCP port."""
    with pytest.raises(ValidationError):
        ServingSettings(model_path=" ", host="localhost", port=8000)
    with pytest.raises(ValidationError):
        ServingSettings(model_path="model.skops", host=" ", port=8000)
    for port in (0, 65536, True):
        with pytest.raises(ValidationError):
            ServingSettings(model_path="model.skops", host="localhost", port=port)
    with pytest.raises(ValueError, match="TAXI_MODEL_PATH"):
        ServingSettings.from_environment(env_file=None, environ={})


@pytest.mark.integration
def test_environment_overrides_literal_dotenv_without_mutation(tmp_path):
    """Apply process values over literal dotenv settings without expanding or mutating sources."""
    env_file = tmp_path / "api.env"
    env_file.write_text(
        "TAXI_MODEL_PATH=${UNCHANGED}/model.skops\nTAXI_API_HOST=127.0.0.1\nTAXI_API_PORT=8000\nMLFLOW_TRACKING_URI=ignored\n"
    )
    before = dict(os.environ)
    settings = ServingSettings.from_environment(
        env_file, environ={"TAXI_API_PORT": "8123"}
    )
    assert settings.model_path == Path("${UNCHANGED}/model.skops")
    assert settings.host == "127.0.0.1"
    assert settings.port == 8123
    assert dict(os.environ) == before


@pytest.mark.unit
@pytest.mark.parametrize("port", ["", "invalid", "3.2", "-1", "65536"])
def test_invalid_environment_port_is_rejected(port):
    """Reject an invalid deployment port while loading environment configuration."""
    with pytest.raises(ValueError):
        ServingSettings.from_environment(
            env_file=None,
            environ={
                "TAXI_MODEL_PATH": "model.skops",
                "TAXI_API_HOST": "localhost",
                "TAXI_API_PORT": port,
            },
        )


@pytest.mark.unit
@pytest.mark.parametrize(
    "changes",
    [
        {"PULocationID": True},
        {"PULocationID": "42"},
        {"DOLocationID": 0},
        {"DOLocationID": 1.5},
        {"trip_distance": True},
        {"trip_distance": "2.0"},
        {"trip_distance": 0},
        {"trip_distance": -1},
        {"trip_distance": float("nan")},
        {"trip_distance": float("inf")},
        {"unknown": 1},
    ],
)
def test_request_rejects_invalid_values_and_unknown_fields(changes):
    """Enforce the prediction request's strict types, finite values and allowed fields."""
    with pytest.raises(ValidationError):
        PredictionRequest(
            **{"PULocationID": 42, "DOLocationID": 43, "trip_distance": 2, **changes}
        )


@pytest.mark.unit
def test_prediction_uses_training_feature_encoding_and_existing_model():
    """Match training's categorical encoding and predict with the existing fitted pipeline."""
    features = pd.DataFrame(
        {
            "PULocationID": ["42", "42"],
            "DOLocationID": ["43", "43"],
            "trip_distance": [1.0, 2.0],
        }
    )
    model = train_model(features, pd.Series([5.0, 10.0]))
    request = PredictionRequest(PULocationID=42, DOLocationID=43, trip_distance=1.5)
    before = model[-1].coef_.copy()
    assert request.features() == {
        "PULocationID": "42",
        "DOLocationID": "43",
        "trip_distance": 1.5,
    }
    assert TaxiPredictor(model).predict(request) == pytest.approx(
        model.predict([request.features()])[0]
    )
    assert (model[-1].coef_ == before).all()


@pytest.mark.unit
def test_predictor_rejects_an_incompatible_pipeline():
    """Reject a saved pipeline that does not implement the taxi inference contract."""
    with pytest.raises(ValueError, match="saved taxi pipeline"):
        TaxiPredictor(make_pipeline(LinearRegression()))


@pytest.mark.unit
@pytest.mark.parametrize(
    "incompatibility", ["extra-feature", "multiple-outputs", "wrong-width"]
)
def test_predictor_rejects_artifacts_incompatible_with_the_endpoint(incompatibility):
    """Reject unsupported features, inconsistent widths and non-scalar regression outputs."""
    features = pd.DataFrame(
        {
            "PULocationID": ["42", "42"],
            "DOLocationID": ["43", "43"],
            "trip_distance": [1.0, 2.0],
        }
    )
    target = pd.Series([5.0, 10.0])
    if incompatibility == "extra-feature":
        features["toll"] = [0.0, 10.0]
    if incompatibility == "multiple-outputs":
        target = pd.DataFrame({"duration": [5.0, 10.0], "other": [1.0, 2.0]})
    model = train_model(features, target)
    if incompatibility == "wrong-width":
        model[-1].n_features_in_ += 1
    with pytest.raises(
        ValueError, match="unsupported features|matching input width and scalar output"
    ):
        TaxiPredictor(model)


@pytest.mark.unit
def test_predictor_rejects_float_encoded_zones_from_training_preprocessing():
    """Reject float-form zone categories that cannot match the API's integer category encoding."""
    pickup = pd.Timestamp("2024-01-01")
    raw = pd.DataFrame(
        {
            "lpep_pickup_datetime": pickup,
            "lpep_dropoff_datetime": pickup
            + pd.to_timedelta([5, 10, 15, 20], unit="min"),
            "PULocationID": [42.0, 43.0, 42.0, 43.0],
            "DOLocationID": [43.0, 42.0, 43.0, 42.0],
            "trip_distance": [1.0, 2.0, 3.0, 4.0],
        }
    )
    prepared = preprocess(raw)
    assert prepared["PULocationID"].iloc[0] == "42.0"
    model = train_model(prepared[FEATURES], prepared[TARGET])
    with pytest.raises(ValueError, match="unsupported features"):
        TaxiPredictor(model)
