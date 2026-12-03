"""One actual HTTP → SQLite → metrics → Evidently handoff, including cohort identity."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
import requests
from sklearn.model_selection import train_test_split

from src.fastapi.app import create_app
from src.features import FEATURES, LOCATION_COLUMNS
from src.monitoring.data import ReplayManifest, read_recorded_batch
from src.monitoring.store import PredictionStore

ROOT = Path(__file__).resolve().parents[2]


def run_monitoring_command(command, env_file):
    """Exercise the documented CLI with only the test's explicit dotenv settings."""
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("TAXI_")
        and key not in ("MLFLOW_TRACKING_URI", "MLFLOW_EXPERIMENT_NAME")
    }
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.monitoring.cli",
            command,
            "--env-file",
            str(env_file),
        ],
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


@pytest.mark.integration
def test_real_http_batch_produces_metrics_records_and_evidently_report(
    monitoring_run, http_server, recording_settings
):
    """Run the actual replay/report CLIs through HTTP, recorded rows, counters and Evidently exports."""
    training, monitoring = monitoring_run
    with http_server(create_app(recording_settings)) as url:
        monitoring = monitoring.model_copy(update={"api_url": url})
        env_file = monitoring.replay_manifest.parent / "monitoring.env"
        values = {
            "TAXI_DATA_PATH": training.data_path,
            "TAXI_MODEL_PATH": training.model_path,
            "TAXI_TEST_SIZE": training.test_size,
            "TAXI_RANDOM_STATE": training.random_state,
            "TAXI_PREDICTIONS_DB": monitoring.predictions_db,
            "TAXI_REPORT_DIR": monitoring.report_dir,
            "TAXI_REPLAY_MANIFEST": monitoring.replay_manifest,
            "TAXI_REPLAY_URL": url,
            "TAXI_REPLAY_ROWS": monitoring.replay_rows,
            "TAXI_PREDICTION_RETENTION_ROWS": monitoring.retention_rows,
            "TAXI_REPLAY_TIMEOUT_SECONDS": monitoring.timeout_seconds,
        }
        env_file.write_text(
            "\n".join(f"{key}={value}" for key, value in values.items())
        )
        manifest = ReplayManifest.model_validate(
            run_monitoring_command("replay", env_file)
        )
        metrics = requests.get(url + "/metrics", timeout=2).text
        assert (
            'taxi_http_requests_total{method="POST",route="/predict",status="200"} 8.0'
            in metrics
        )
        assert "taxi_prediction_recording_failures_total 0.0" in metrics
    # Independent oracle: all fixture rows pass filters; derive the configured
    # replay partition directly from raw rows, not from the monitoring helper.
    raw = pd.read_parquet(training.data_path)
    _, expected = train_test_split(
        raw, test_size=training.test_size, random_state=training.random_state
    )
    recorded = read_recorded_batch(
        PredictionStore(monitoring.predictions_db, monitoring.retention_rows),
        manifest,
    )
    expected = expected.head(monitoring.replay_rows)[FEATURES].copy()
    expected[LOCATION_COLUMNS] = expected[LOCATION_COLUMNS].astype(str)
    pd.testing.assert_frame_equal(
        recorded[FEATURES].reset_index(drop=True), expected.reset_index(drop=True)
    )
    summary = run_monitoring_command("report", env_file)
    assert summary["current_rows"] == 8
    assert summary["reference_rows"] == 64
    assert summary["model_sha256"] == manifest.model_sha256
    assert monitoring.replay_manifest.exists()
    assert (monitoring.report_dir / f"{manifest.batch_id}.html").stat().st_size > 1000
    report = json.loads(
        (monitoring.report_dir / f"{manifest.batch_id}.json").read_text()
    )
    metrics = report["metrics"]
    row_count = next(
        metric["value"]
        for metric in metrics
        if metric["config"]["type"].endswith(":RowCount")
    )
    assert row_count == 8
    assert any(
        metric["config"]["type"].endswith(":MissingValueCount") for metric in metrics
    )
    drift_columns = {
        metric["config"]["column"]
        for metric in metrics
        if metric["config"]["type"].endswith(":ValueDrift")
    }
    assert drift_columns == {
        "PULocationID",
        "DOLocationID",
        "trip_distance",
        "predicted_duration_minutes",
    }
