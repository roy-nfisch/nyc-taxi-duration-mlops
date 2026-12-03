"""Small real artifacts and an HTTP server for monitoring handoff checks."""

import socket
import threading
import time
from contextlib import contextmanager
from uuid import uuid4

import pandas as pd
import pytest
import requests
import uvicorn

from src.config import MonitoringSettings, ServingSettings, TrainingSettings
from src.fastapi.schemas import PredictionRequest
from src.monitoring.data import (
    ReplayManifest,
    records_digest,
    selection_settings,
    split_snapshot,
)
from src.monitoring.store import PredictionStore
from src.predictor import TaxiPredictor
from src.train import TaxiTrainer


@pytest.fixture
def monitoring_run(tmp_path):
    """Fit varied synthetic trips and provide isolated replay/report paths."""
    start = pd.Timestamp("2024-01-01")
    distances = [float(index % 10 + 1) for index in range(80)]
    data = pd.DataFrame(
        {
            "lpep_pickup_datetime": [start] * 80,
            "lpep_dropoff_datetime": [
                start + pd.Timedelta(minutes=2 + 3 * d) for d in distances
            ],
            "PULocationID": [42 + index % 3 for index in range(80)],
            "DOLocationID": [43 + index % 4 for index in range(80)],
            "trip_distance": distances,
        }
    )
    path = tmp_path / "trips.parquet"
    data.to_parquet(path)
    training = TrainingSettings(data_path=path, model_path=tmp_path / "model.skops")
    TaxiTrainer(training).run()
    monitoring = MonitoringSettings(
        predictions_db=tmp_path / "predictions.db",
        report_dir=tmp_path / "reports",
        replay_manifest=tmp_path / "replay.json",
        api_url="http://127.0.0.1:8000",
        replay_rows=8,
        retention_rows=20,
        timeout_seconds=5,
    )
    return training, monitoring


@contextmanager
def live_api(app):
    """Run the actual ASGI application over loopback on a reserved ephemeral port."""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{listener.getsockname()[1]}"
        server = uvicorn.Server(
            uvicorn.Config(app, log_level="error", access_log=False)
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [listener]}, daemon=True
        )
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                if not thread.is_alive() or time.monotonic() > deadline:
                    raise RuntimeError("Test HTTP server failed to start.")
                time.sleep(0.01)
            assert requests.get(url + "/health", timeout=2).status_code == 200
            yield url
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            if thread.is_alive():
                raise RuntimeError("Test HTTP server failed to stop.")


@pytest.fixture
def http_server():
    """Inject the real loopback server context manager."""
    return live_api


@pytest.fixture
def recording_settings(monitoring_run):
    """Use the production API recording configuration with temporary outputs."""
    training, monitoring = monitoring_run
    return ServingSettings(
        model_path=training.model_path,
        host="127.0.0.1",
        port=8000,
        predictions_db=monitoring.predictions_db,
        prediction_retention_rows=monitoring.retention_rows,
    )


@pytest.fixture
def recorded_batch(monitoring_run):
    """Seed a valid report cohort through real storage, independently of HTTP.

    This is a report-boundary fixture, not evidence that replay works. The
    separate end-to-end test exercises HTTP and independently checks row choice.
    """
    training, monitoring = monitoring_run
    _, current, dataset_sha256 = split_snapshot(training)
    predictor = TaxiPredictor.from_artifact(training.model_path)
    batch_id = uuid4()
    store = PredictionStore(monitoring.predictions_db, monitoring.retention_rows)
    store.initialize()
    records = []
    for row in current.head(monitoring.replay_rows).to_dict("records"):
        trip = PredictionRequest(
            PULocationID=int(row["PULocationID"]),
            DOLocationID=int(row["DOLocationID"]),
            trip_distance=float(row["trip_distance"]),
        )
        prediction = predictor.predict(trip)
        store.append(trip, prediction, predictor.model_sha256, str(batch_id))
        records.append({**trip.model_dump(), "predicted_duration_minutes": prediction})
    manifest = ReplayManifest(
        batch_id=batch_id,
        rows=len(records),
        model_sha256=predictor.model_sha256,
        dataset_sha256=dataset_sha256,
        records_sha256=records_digest(pd.DataFrame(records)),
        selection=selection_settings(training),
    )
    monitoring.replay_manifest.write_text(manifest.model_dump_json())
    return manifest
