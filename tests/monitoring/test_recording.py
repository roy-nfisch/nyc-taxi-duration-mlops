"""Check recording lifecycle, bounded storage and fail-open monitoring behavior."""

import sqlite3
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from src.config import ServingSettings
from src.fastapi.app import create_app
from src.fastapi.schemas import PredictionRequest
from src.monitoring.store import PredictionStore

TRIP = {"PULocationID": 42, "DOLocationID": 43, "trip_distance": 2.5}


@pytest.mark.integration
def test_concurrent_recording_is_bounded_and_retains_newest_rows(tmp_path):
    """Bound concurrent writes and retain the newest distinct records while evicting old batches."""
    store = PredictionStore(tmp_path / "records.db", 5)
    store.initialize()
    trip = PredictionRequest(**TRIP)
    batch = str(uuid4())
    with ThreadPoolExecutor(max_workers=4) as executor:
        list(
            executor.map(lambda _: store.append(trip, 12.5, "a" * 64, batch), range(20))
        )
    records = store.read_batch(batch)
    assert len(records) == 5
    assert set(records.model_sha256) == {"a" * 64}
    # Distinct later values prove retention order, not just row count. A new
    # batch also checks that old cohorts disappear after eviction.
    recent = str(uuid4())
    for distance in range(20, 27):
        store.append(
            PredictionRequest(**{**TRIP, "trip_distance": float(distance)}),
            12.5,
            "a" * 64,
            recent,
        )
    assert store.read_batch(recent).trip_distance.tolist() == [
        22.0,
        23.0,
        24.0,
        25.0,
        26.0,
    ]
    assert store.read_batch(batch).empty


@pytest.mark.integration
@pytest.mark.security
def test_records_exclude_headers_and_invalid_inputs(monitoring_run):
    """Persist validated predictions without authorization headers or rejected request contents."""
    training, monitoring = monitoring_run
    store = PredictionStore(monitoring.predictions_db, monitoring.retention_rows)
    settings = ServingSettings(
        model_path=training.model_path, host="localhost", port=8000
    )
    batch = str(uuid4())
    with TestClient(create_app(settings, recorder=store)) as client:
        response = client.post(
            "/predict",
            json=TRIP,
            headers={
                "X-Replay-ID": batch,
                "Authorization": "Bearer PRIVATE_CANARY",
            },
        )
        assert response.status_code == 200
        assert (
            client.post(
                "/predict",
                json={"secret": "PRIVATE_CANARY"},
                headers={"X-Replay-ID": batch},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/predict", json=TRIP, headers={"X-Replay-ID": "invalid"}
            ).status_code
            == 422
        )
    records = store.read_batch(batch)
    assert len(records) == 1
    assert (
        records.predicted_duration_minutes.iloc[0]
        == response.json()["predicted_duration_minutes"]
    )
    assert "PRIVATE_CANARY" not in monitoring.predictions_db.read_bytes().decode(
        errors="ignore"
    )


@pytest.mark.integration
@pytest.mark.security
def test_recording_failure_keeps_prediction_and_exposes_only_counter(monitoring_run):
    """Keep successful predictions available and expose a counter instead of storage error details."""
    training, monitoring = monitoring_run
    store = PredictionStore(monitoring.predictions_db, monitoring.retention_rows)
    settings = ServingSettings(
        model_path=training.model_path, host="localhost", port=8000
    )
    with TestClient(create_app(settings, recorder=store)) as client:
        with patch.object(
            store, "append", side_effect=OSError("PRIVATE_DATABASE_PATH")
        ):
            response = client.post("/predict", json=TRIP)
        assert response.status_code == 200
        assert "PRIVATE_DATABASE_PATH" not in response.text
        metrics = client.get("/metrics").text
        assert "taxi_prediction_recording_failures_total 1.0" in metrics
        assert "PRIVATE_DATABASE_PATH" not in metrics


@pytest.mark.integration
def test_recording_requires_artifact_identity(tmp_path):
    """Refuse recording at startup when the predictor cannot identify its saved artifact."""

    class UnidentifiedPredictor:
        def predict(self, request):
            return 12.5

    with pytest.raises(ValueError, match="artifact-identified"):
        with TestClient(
            create_app(
                predictor=UnidentifiedPredictor(),
                recorder=PredictionStore(tmp_path / "records.db", 5),
            )
        ):
            pytest.fail("Recording must identify the served artifact")


@pytest.mark.integration
def test_large_valid_zone_ids_round_trip_without_numeric_coercion(monitoring_run):
    """Preserve accepted large zone IDs as exact categories rather than SQLite numeric approximations."""
    training, monitoring = monitoring_run
    store = PredictionStore(monitoring.predictions_db, monitoring.retention_rows)
    settings = ServingSettings(
        model_path=training.model_path, host="localhost", port=8000
    )
    batch = str(uuid4())
    payload = {**TRIP, "PULocationID": 2**80, "DOLocationID": 2**80 + 1}
    with TestClient(create_app(settings, recorder=store)) as client:
        assert (
            client.post(
                "/predict", json=payload, headers={"X-Replay-ID": batch}
            ).status_code
            == 200
        )
        assert (
            "taxi_prediction_recording_failures_total 0.0"
            in client.get("/metrics").text
        )
    records = store.read_batch(batch)
    assert records.PULocationID.iloc[0] == str(2**80)
    assert records.DOLocationID.iloc[0] == str(2**80 + 1)


@pytest.mark.integration
def test_legacy_integer_affinity_is_refused_before_serving(tmp_path):
    """Reject legacy numeric zone columns before they can lose categorical precision."""
    path = tmp_path / "legacy.db"
    with sqlite3.connect(path) as connection:
        connection.execute("CREATE TABLE predictions (pickup INTEGER, dropoff INTEGER)")
    with pytest.raises(ValueError, match="migration"):
        PredictionStore(path, 5).initialize()


@pytest.mark.integration
def test_failed_prediction_is_not_persisted(tmp_path):
    """Keep failed inference out of prediction storage without recording a storage failure."""

    class FailingPredictor:
        model_sha256 = "a" * 64

        def predict(self, request):
            raise RuntimeError("prediction failed")

    store = PredictionStore(tmp_path / "records.db", 5)
    batch = str(uuid4())
    with TestClient(create_app(predictor=FailingPredictor(), recorder=store)) as client:
        assert (
            client.post(
                "/predict", json=TRIP, headers={"X-Replay-ID": batch}
            ).status_code
            == 500
        )
        assert store.read_batch(batch).empty
        assert (
            "taxi_prediction_recording_failures_total 0.0"
            in client.get("/metrics").text
        )


@pytest.mark.integration
@pytest.mark.parametrize("estimate", [-5.23, 0.0])
def test_nonpositive_estimate_returns_json_error_without_recording(tmp_path, estimate):
    """Reject impossible estimates, count the HTTP error and leave prediction storage empty."""

    class NonpositivePredictor:
        model_sha256 = "a" * 64

        def predict(self, request):
            return estimate

    store = PredictionStore(tmp_path / "records.db", 5)
    batch = str(uuid4())
    with TestClient(
        create_app(predictor=NonpositivePredictor(), recorder=store)
    ) as client:
        response = client.post("/predict", json=TRIP, headers={"X-Replay-ID": batch})
        assert response.status_code == 422
        assert response.json() == {
            "detail": {
                "code": "nonpositive_duration",
                "message": "The model could not estimate a positive duration for this trip.",
            }
        }
        assert store.read_batch(batch).empty
        metrics = client.get("/metrics").text
        assert (
            'taxi_http_requests_total{method="POST",route="/predict",status="422"} 1.0'
            in metrics
        )
        assert "taxi_prediction_recording_failures_total 0.0" in metrics
