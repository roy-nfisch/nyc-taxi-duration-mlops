"""Verify that the browser form sends requests through the real monitored API."""

import json
import shutil
import sqlite3
import subprocess
from pathlib import Path

import pytest
import requests

from src.fastapi.app import create_app
from src.fastapi.schemas import PredictionRequest
from src.predictor import TaxiPredictor

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
def test_form_prediction_reaches_saved_model_metrics_and_storage(
    monitoring_run, recording_settings, http_server
):
    """Run the shipped JavaScript against HTTP and verify model parity, one metric and one stored record."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is needed for the JavaScript boundary harness.")
    training, monitoring = monitoring_run
    trip = PredictionRequest(PULocationID=42, DOLocationID=43, trip_distance=2.5)
    expected = TaxiPredictor.from_artifact(training.model_path).predict(trip)
    with http_server(create_app(recording_settings)) as url:
        assert requests.get(url, timeout=2).status_code == 200
        result = subprocess.run(
            [node, "tests/serving/ui_harness.cjs", "real", url],
            cwd=ROOT,
            text=True,
            capture_output=True,
            timeout=20,
            check=True,
        )
        output = json.loads(result.stdout)
        assert output["errorHidden"] is True
        assert float(output["prediction"].replace(",", "")) == pytest.approx(
            expected, abs=0.005
        )
        metrics = requests.get(url + "/metrics", timeout=2).text
        assert (
            'taxi_http_requests_total{method="POST",route="/predict",status="200"} 1.0'
            in metrics
        )
        assert "taxi_prediction_recording_failures_total 0.0" in metrics
    with sqlite3.connect(monitoring.predictions_db) as connection:
        rows = connection.execute(
            "SELECT pickup, dropoff, distance, prediction, batch_id FROM predictions"
        ).fetchall()
    assert len(rows) == 1
    assert rows[0][:3] == ("42", "43", 2.5)
    assert rows[0][3] == pytest.approx(expected)
    assert rows[0][4] is None
