"""Check MLflow failure handling using a temporary local tracking store."""

import hashlib
from unittest.mock import patch

import pandas as pd
import pytest
from mlflow import MlflowClient
from sklearn.linear_model import LinearRegression
from sklearn.pipeline import make_pipeline

from src.config import TrainingSettings
from src.tracking import MlflowTracker
from src.train import train_model


@pytest.mark.integration
@pytest.mark.mlflow
def test_artifact_failure_marks_run_failed_and_reuses_experiment(tmp_path):
    """Mark artifact logging failures failed while reusing the existing experiment."""
    tracking_uri = f"sqlite:///{tmp_path}/mlflow.db"
    client = MlflowClient(tracking_uri=tracking_uri)
    experiment_id = client.create_experiment(
        "failure-test", artifact_location=(tmp_path / "artifacts").as_uri()
    )
    data_path = tmp_path / "data.parquet"
    data_path.write_bytes(b"dataset identity")
    metrics = {
        "test_size": 0.2,
        "random_state": 42,
        "rmse_minutes": 1,
        "dataset_sha256": hashlib.sha256(b"dataset identity").hexdigest(),
        "raw_rows": 20,
        "prepared_rows": 20,
        "train_rows": 16,
        "test_rows": 4,
    }
    model = make_pipeline(LinearRegression())
    settings = TrainingSettings(
        data_path=data_path,
        model_path=tmp_path / "model.skops",
        tracking_uri=tracking_uri,
        experiment_name="failure-test",
    )
    tracker = MlflowTracker(tracking_uri, client=client)
    with patch(
        "src.tracking.mlflow.sklearn.save_model",
        side_effect=OSError("upload input failed"),
    ):
        for _ in range(2):
            with pytest.raises(OSError, match="upload input failed"):
                tracker.log(model, data_path, metrics, settings)
    runs = client.search_runs([experiment_id])
    assert len(runs) == 2
    assert all((run.info.status == "FAILED" for run in runs))


@pytest.mark.integration
@pytest.mark.mlflow
def test_tracker_records_the_injected_settings_and_client(tmp_path):
    """Record the supplied experiment settings through the injected MLflow client."""
    data_path = tmp_path / "trips.parquet"
    data_path.write_bytes(b"dataset identity")
    settings = TrainingSettings(
        data_path=data_path,
        model_path=tmp_path / "model.skops",
        test_size=0.25,
        random_state=7,
        duration_max=30,
        distance_max=50,
        tracking_uri=f"sqlite:///{tmp_path}/mlflow.db",
        experiment_name="injected-settings",
    )
    client = MlflowClient(tracking_uri=settings.tracking_uri)
    client.create_experiment(
        settings.experiment_name,
        artifact_location=(tmp_path / "artifacts").as_uri(),
    )
    model = train_model(
        pd.DataFrame(
            {
                "PULocationID": ["42", "42"],
                "DOLocationID": ["43", "43"],
                "trip_distance": [1.0, 2.0],
            }
        ),
        pd.Series([5.0, 10.0]),
    )
    metrics = {
        "test_size": 0.25,
        "random_state": 7,
        "rmse_minutes": 1,
        "dataset_sha256": hashlib.sha256(b"dataset identity").hexdigest(),
        "raw_rows": 20,
        "prepared_rows": 20,
        "train_rows": 15,
        "test_rows": 5,
    }
    tracker = MlflowTracker(settings.tracking_uri, client=client)
    result = tracker.log(model, data_path, metrics, settings)
    run = client.get_run(result["run_id"])
    assert tracker.client is client
    assert run.info.status == "FINISHED"
    assert run.data.params["duration_max_minutes"] == "30"
    assert run.data.params["distance_max_miles"] == "50"
    assert run.data.params["random_state"] == "7"
    assert run.data.params["test_size"] == "0.25"


@pytest.mark.integration
@pytest.mark.mlflow
@pytest.mark.parametrize("interruption", [KeyboardInterrupt, SystemExit])
def test_process_interruption_marks_run_killed_and_propagates(tmp_path, interruption):
    """Mark an interrupted tracking run killed and propagate the original interruption."""
    tracking_uri = f"sqlite:///{tmp_path}/mlflow.db"
    client = MlflowClient(tracking_uri=tracking_uri)
    experiment_id = client.create_experiment(
        "interrupted-test",
        artifact_location=(tmp_path / "artifacts").as_uri(),
    )
    settings = TrainingSettings(
        data_path=tmp_path / "trips.parquet",
        model_path=tmp_path / "model.skops",
        tracking_uri=tracking_uri,
        experiment_name="interrupted-test",
    )
    metrics = {
        "dataset_sha256": hashlib.sha256(b"snapshot").hexdigest(),
        "rmse_minutes": 1,
        "raw_rows": 20,
        "prepared_rows": 20,
        "train_rows": 16,
        "test_rows": 4,
    }
    tracker = MlflowTracker(tracking_uri, client=client)
    error = interruption("stop training")
    with patch("src.tracking.mlflow.sklearn.save_model", side_effect=error):
        with pytest.raises(interruption) as caught:
            tracker.log(
                make_pipeline(LinearRegression()), settings.data_path, metrics, settings
            )
    assert caught.value is error
    runs = client.search_runs([experiment_id])
    assert len(runs) == 1
    assert runs[0].info.status == "KILLED"
