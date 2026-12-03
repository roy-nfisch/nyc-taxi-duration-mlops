"""Verify required monitoring settings and literal environment precedence."""

import os
from unittest.mock import patch

import pytest

from src.config import (
    MonitoringSettings,
    ServingSettings,
    TrainingSettings,
    load_replay_settings,
)

VALUES = {
    "TAXI_PREDICTIONS_DB": "records.db",
    "TAXI_REPORT_DIR": "reports",
    "TAXI_REPLAY_MANIFEST": "replay.json",
    "TAXI_REPLAY_URL": "http://localhost:8000",
    "TAXI_REPLAY_ROWS": "10",
    "TAXI_PREDICTION_RETENTION_ROWS": "20",
    "TAXI_REPLAY_TIMEOUT_SECONDS": "5",
}


@pytest.mark.unit
def test_monitoring_settings_require_paths_limits_and_capacity():
    """Require every monitoring setting and reject a replay larger than storage retention."""
    settings = MonitoringSettings.from_environment(None, VALUES)
    assert settings.replay_rows == 10
    for name in VALUES:
        with pytest.raises(ValueError):
            MonitoringSettings.from_environment(
                None, {k: v for k, v in VALUES.items() if k != name}
            )
    with pytest.raises(ValueError, match="retention"):
        MonitoringSettings.from_environment(None, {**VALUES, "TAXI_REPLAY_ROWS": "21"})


@pytest.mark.unit
@pytest.mark.parametrize(
    "key,value",
    [
        ("TAXI_PREDICTIONS_DB", ""),
        ("TAXI_REPORT_DIR", " "),
        ("TAXI_REPLAY_MANIFEST", ""),
        ("TAXI_REPLAY_ROWS", "0"),
        ("TAXI_REPLAY_TIMEOUT_SECONDS", "NaN"),
        ("TAXI_REPLAY_URL", "http://name:password@localhost"),
    ],
)
def test_invalid_monitoring_settings_fail_before_io(key, value):
    """Reject blank paths, invalid limits and credential-bearing URLs during configuration."""
    with pytest.raises(ValueError):
        MonitoringSettings.from_environment(None, {**VALUES, key: value})


@pytest.mark.integration
def test_shared_settings_use_one_literal_snapshot_when_dotenv_changes(
    tmp_path, monkeypatch
):
    """Keep training and monitoring settings coherent when dotenv changes during construction."""
    for name in list(os.environ):
        if name.startswith("TAXI_") or name in (
            "MLFLOW_TRACKING_URI",
            "MLFLOW_EXPERIMENT_NAME",
        ):
            monkeypatch.delenv(name)
    env = tmp_path / ".env"
    values = {
        **VALUES,
        "TAXI_MODEL_PATH": "before.skops",
        "TAXI_DATA_PATH": "trips.parquet",
        "TAXI_REPORT_DIR": "${HOME}/reports",
    }
    env.write_text("\n".join(f"{key}={value}" for key, value in values.items()))
    monkeypatch.setenv("TAXI_REPLAY_ROWS", "5")
    before = dict(os.environ)
    original_builder = TrainingSettings.from_environment

    def change_file_before_validation(*args, **kwargs):
        env.write_text("TAXI_MODEL_PATH=after.skops\nTAXI_PREDICTIONS_DB=after.db\n")
        return original_builder(*args, **kwargs)

    with patch.object(
        TrainingSettings, "from_environment", side_effect=change_file_before_validation
    ):
        training, monitoring = load_replay_settings(env)
    assert str(training.model_path) == "before.skops"
    assert str(monitoring.predictions_db) == "records.db"
    assert str(monitoring.report_dir) == "${HOME}/reports"
    assert monitoring.replay_rows == 5
    assert dict(os.environ) == before


@pytest.mark.unit
def test_shared_settings_explicit_mapping_replaces_ambient_environment(monkeypatch):
    """Use only the supplied mapping, including when a missing key exists in process variables."""
    monkeypatch.setenv("TAXI_REPLAY_ROWS", "9999")
    values = {
        **VALUES,
        "TAXI_MODEL_PATH": "model.skops",
        "TAXI_DATA_PATH": "trips.parquet",
    }
    before = values.copy()
    _, monitoring = load_replay_settings(None, values)
    assert monitoring.replay_rows == 10
    assert values == before
    monkeypatch.setenv("TAXI_REPLAY_TIMEOUT_SECONDS", "9")
    explicit = {
        key: value
        for key, value in values.items()
        if key != "TAXI_REPLAY_TIMEOUT_SECONDS"
    }
    with pytest.raises(
        ValueError, match="Missing monitoring settings: TAXI_REPLAY_TIMEOUT_SECONDS"
    ):
        load_replay_settings(None, explicit)


@pytest.mark.unit
def test_api_recording_is_optional_but_requires_capacity_when_enabled():
    """Allow serving without recording and require a row limit when storage is enabled."""
    values = {
        "TAXI_MODEL_PATH": "model.skops",
        "TAXI_API_HOST": "localhost",
        "TAXI_API_PORT": "8000",
    }
    assert ServingSettings.from_environment(None, values).predictions_db is None
    with pytest.raises(ValueError, match="RETENTION"):
        ServingSettings.from_environment(
            None, {**values, "TAXI_PREDICTIONS_DB": "records.db"}
        )


@pytest.mark.unit
def test_api_refuses_to_store_predictions_in_model_path():
    """Reject prediction storage that would use the saved model's path."""
    with pytest.raises(ValueError, match="differ"):
        ServingSettings(
            model_path="same.file",
            host="localhost",
            port=8000,
            predictions_db="same.file",
            prediction_retention_rows=10,
        )
