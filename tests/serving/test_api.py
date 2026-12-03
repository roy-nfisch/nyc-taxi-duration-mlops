"""Exercise startup, HTTP contracts and model reload through the FastAPI app."""

import os
from unittest.mock import Mock, patch
from zipfile import BadZipFile

import pandas as pd
import pytest
import skops.io
from fastapi.testclient import TestClient
from skops.io.exceptions import UntrustedTypesFoundException

from src.config import ServingSettings
from src.fastapi.app import create_app
from src.predictor import TaxiPredictor
from src.train import train_model


@pytest.fixture
def fitted_artifact(tmp_path):
    """Return a small saved pipeline and deployment settings for HTTP tests."""
    features = pd.DataFrame(
        {
            "PULocationID": ["42", "42", "43", "43"],
            "DOLocationID": ["43", "43", "42", "42"],
            "trip_distance": [1.0, 2.0, 3.0, 4.0],
        }
    )
    model = train_model(features, pd.Series([5.0, 10.0, 15.0, 20.0]))
    path = tmp_path / "model.skops"
    skops.io.dump(model, path)
    return ServingSettings(model_path=path, host="127.0.0.1", port=8000), model


@pytest.mark.integration
def test_model_loads_once_and_predictions_match_saved_pipeline(fitted_artifact):
    """Load the artifact once, preserve prediction parity and release the predictor on shutdown."""
    settings, model = fitted_artifact
    app = create_app(settings)
    payload = {"PULocationID": 42, "DOLocationID": 43, "trip_distance": 2.5}
    with patch(
        "src.fastapi.app.TaxiPredictor.from_artifact", wraps=TaxiPredictor.from_artifact
    ) as loader:
        with TestClient(app) as client:
            assert client.get("/health").json() == {"status": "ready"}
            for _ in range(2):
                response = client.post("/predict", json=payload)
                assert response.status_code == 200
                assert response.json()["predicted_duration_minutes"] == pytest.approx(
                    model.predict(
                        [
                            {
                                "PULocationID": "42",
                                "DOLocationID": "43",
                                "trip_distance": 2.5,
                            }
                        ]
                    )[0]
                )
            assert (
                "historical replay"
                in client.get("/openapi.json").json()["info"]["description"]
            )
        assert loader.call_count == 1
    assert not hasattr(app.state, "predictor")


@pytest.mark.integration
@pytest.mark.parametrize(
    "payload",
    [
        {"PULocationID": 42, "DOLocationID": 43},
        {"PULocationID": True, "DOLocationID": 43, "trip_distance": 2},
        {"PULocationID": 42, "DOLocationID": 43, "trip_distance": -1},
        {
            "PULocationID": 42,
            "DOLocationID": 43,
            "trip_distance": 2,
            "extra": "ignored?",
        },
    ],
)
def test_invalid_http_request_returns_422_without_prediction(tmp_path, payload):
    """Reject invalid HTTP inputs before invoking the predictor."""
    settings = ServingSettings(
        model_path=tmp_path / "unused.skops", host="localhost", port=8000
    )
    predictor = Mock()
    with TestClient(create_app(settings, predictor=predictor)) as client:
        assert client.post("/predict", json=payload).status_code == 422
    predictor.predict.assert_not_called()


@pytest.mark.integration
@pytest.mark.parametrize(
    "content,error", [(None, FileNotFoundError), (b"not a model", BadZipFile)]
)
def test_missing_or_corrupt_model_prevents_startup(tmp_path, content, error):
    """Prevent the HTTP application from starting with a missing or corrupt artifact."""
    path = tmp_path / "model.skops"
    if content is not None:
        path.write_bytes(content)
    settings = ServingSettings(model_path=path, host="localhost", port=8000)
    with pytest.raises(error):
        with TestClient(create_app(settings)):
            pytest.fail("Invalid model must not serve requests")


@pytest.mark.integration
@pytest.mark.security
def test_prediction_exception_does_not_expose_internal_details(tmp_path):
    """Return a generic prediction error without disclosing internal exception details."""
    settings = ServingSettings(
        model_path=tmp_path / "unused.skops", host="localhost", port=8000
    )
    predictor = Mock()
    predictor.predict.side_effect = RuntimeError("PRIVATE_MODEL_PATH")
    with TestClient(create_app(settings, predictor=predictor)) as client:
        response = client.post(
            "/predict",
            json={
                "PULocationID": 42,
                "DOLocationID": 43,
                "trip_distance": 2,
            },
        )
    assert response.status_code == 500
    assert response.json() == {"detail": "Prediction failed."}
    assert "PRIVATE_MODEL_PATH" not in response.text


@pytest.mark.integration
def test_nonfinite_prediction_returns_generic_json_error(tmp_path):
    """Convert a non-finite model output into a generic JSON server error."""
    settings = ServingSettings(
        model_path=tmp_path / "unused.skops", host="localhost", port=8000
    )
    predictor = Mock()
    predictor.predict.return_value = float("nan")
    with TestClient(create_app(settings, predictor=predictor)) as client:
        response = client.post(
            "/predict",
            json={
                "PULocationID": 42,
                "DOLocationID": 43,
                "trip_distance": 2,
            },
        )
    assert response.status_code == 500
    assert response.json() == {"detail": "Prediction failed."}


@pytest.mark.integration
@pytest.mark.parametrize("distance", ["1e309", "NaN", "Infinity", "-Infinity"])
def test_nonfinite_raw_json_returns_422_without_prediction(tmp_path, distance):
    """Reject non-finite JSON numbers with a JSON-safe validation response before inference."""
    settings = ServingSettings(
        model_path=tmp_path / "unused.skops", host="localhost", port=8000
    )
    predictor = Mock()
    body = '{"PULocationID":42,"DOLocationID":43,"trip_distance":' + distance + "}"
    with TestClient(create_app(settings, predictor=predictor)) as client:
        response = client.post(
            "/predict", content=body, headers={"Content-Type": "application/json"}
        )
    assert response.status_code == 422
    assert response.json()["detail"][0]["loc"] == ["body", "trip_distance"]
    assert "input" not in response.json()["detail"][0]
    predictor.predict.assert_not_called()


@pytest.mark.integration
def test_injected_predictor_does_not_require_environment_settings(
    monkeypatch, tmp_path
):
    """Serve an injected predictor without reading deployment settings from the environment."""
    monkeypatch.chdir(tmp_path)
    for key in list(os.environ):
        if key.startswith("TAXI_"):
            monkeypatch.delenv(key)
    predictor = Mock()
    predictor.predict.return_value = 12.5
    with TestClient(create_app(predictor=predictor)) as client:
        response = client.post(
            "/predict",
            json={"PULocationID": 42, "DOLocationID": 43, "trip_distance": 2},
        )
        assert response.status_code == 200
        assert response.json() == {"predicted_duration_minutes": 12.5}
    predictor.predict.assert_called_once()


class UntrustedArtifact:
    """Benign custom type used to exercise skops' explicit trust boundary."""


@pytest.mark.integration
@pytest.mark.security
def test_untrusted_serialized_type_prevents_api_startup(fitted_artifact):
    """Refuse an otherwise compatible artifact containing an untrusted serialized type."""
    settings, model = fitted_artifact
    # Keep an otherwise compatible fitted pipeline, but add an unknown type.
    model.untrusted_component = UntrustedArtifact()
    skops.io.dump(model, settings.model_path)
    type_name = f"{UntrustedArtifact.__module__}.{UntrustedArtifact.__qualname__}"
    assert type_name in skops.io.get_untrusted_types(file=settings.model_path)

    with pytest.raises(UntrustedTypesFoundException, match="UntrustedArtifact"):
        with TestClient(create_app(settings)):
            pytest.fail("An artifact with untrusted types must not start the API")
