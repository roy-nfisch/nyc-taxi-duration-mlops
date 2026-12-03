"""Regression checks for notebook preprocessing and the training entry point."""

import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import Mock, patch

import mlflow.sklearn
import numpy as np
import pytest
import skops.io
from mlflow import MlflowClient
from sklearn.model_selection import train_test_split

from src.features import FEATURES, TARGET
from src.preprocess import preprocess
from src.train import RANDOM_STATE, TEST_SIZE, evaluate_model, main, train

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
@pytest.mark.mlflow
def test_command_artifact_reload_and_metrics(tmp_path, make_trips):
    """Train through the command, reload the saved artifact and verify reported metrics."""
    raw = make_trips(list(range(1, 21)), list(range(1, 21)))
    data_path = tmp_path / "trips.parquet"
    model_path = tmp_path / "models" / "taxi.skops"
    raw.to_parquet(data_path)
    client = MlflowClient(tracking_uri=f"sqlite:///{tmp_path}/mlflow.db")
    artifact_root = tmp_path / "artifacts"
    client.create_experiment(
        "taxi-duration-training", artifact_location=artifact_root.as_uri()
    )
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "src.train",
            "--data-path",
            str(data_path),
            "--model-path",
            str(model_path),
            "--tracking-uri",
            f"sqlite:///{tmp_path}/mlflow.db",
            "--env-file",
            str(tmp_path / "missing.env"),
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
        timeout=120,
        env={
            key: value
            for key, value in os.environ.items()
            if not key.startswith(("TAXI_", "MLFLOW_"))
        },
    )
    metrics = json.loads(completed.stdout)
    assert metrics["raw_rows"] == 20
    assert metrics["train_rows"] == 16
    assert metrics["test_rows"] == 4
    assert metrics["model_path"] == str(model_path)
    model = skops.io.load(model_path)
    run = client.get_run(metrics["run_id"])
    assert run.info.status == "FINISHED"
    assert run.data.params["random_state"] == "42"
    assert run.data.metrics["rmse_minutes"] == metrics["rmse_minutes"]
    assert run.info.artifact_uri.startswith(artifact_root.as_uri() + "/")
    download_root = tmp_path / "downloads"
    download_root.mkdir()
    artifact = client.download_artifacts(
        metrics["run_id"], "model", dst_path=str(download_root)
    )
    tracked_model = mlflow.sklearn.load_model(artifact)
    prepared = preprocess(raw)
    _, test_features, _, test_target = train_test_split(
        prepared[FEATURES],
        prepared[TARGET],
        random_state=RANDOM_STATE,
        test_size=TEST_SIZE,
    )
    assert evaluate_model(model, test_features, test_target) == pytest.approx(
        metrics["rmse_minutes"], abs=1e-07
    )
    records = test_features.to_dict(orient="records")
    np.testing.assert_array_equal(
        model.predict(records), tracked_model.predict(records)
    )
    assert metrics["rmse_minutes"] < 1e-08
    names = model[0].get_feature_names_out()
    assert "PULocationID=42" in names
    assert "DOLocationID=43" in names
    assert np.isfinite(
        model.predict(
            [{"PULocationID": "999", "DOLocationID": "998", "trip_distance": 2}]
        )
    ).all()


@pytest.mark.integration
def test_empty_filtered_data_does_not_create_a_model(tmp_path, make_trips):
    """Refuse training when no valid trips remain without creating an artifact."""
    data_path = tmp_path / "trips.parquet"
    model_path = tmp_path / "taxi.skops"
    make_trips([0], [1]).to_parquet(data_path)
    with pytest.raises(ValueError, match="At least two trips"):
        train(data_path, model_path)
    assert not model_path.exists()


@pytest.mark.integration
def test_serialization_failure_preserves_existing_artifact(tmp_path, make_trips):
    """Preserve the previous model when replacement artifact serialization fails."""
    data_path = tmp_path / "trips.parquet"
    model_path = tmp_path / "taxi.skops"
    make_trips(list(range(1, 21)), list(range(1, 21))).to_parquet(data_path)
    model_path.write_bytes(b"previous model")

    def fail_dump(model, path):
        path.write_bytes(b"partial output")
        raise OSError("Interrupted save")

    with patch("src.train.skops.io.dump", side_effect=fail_dump):
        with pytest.raises(OSError, match="Interrupted save"):
            train(data_path, model_path)
    assert model_path.read_bytes() == b"previous model"
    assert sorted((p.name for p in tmp_path.iterdir())) == [
        "taxi.skops",
        "trips.parquet",
    ]


@pytest.mark.integration
def test_input_data_cannot_be_overwritten_by_model(tmp_path, make_trips):
    """Reject training output paths that could overwrite the input dataset."""
    data_path = tmp_path / "trips.parquet"
    make_trips([1, 2], [1, 2]).to_parquet(data_path)
    before = data_path.read_bytes()
    with pytest.raises(ValueError, match="different path"):
        train(data_path, data_path)
    assert data_path.read_bytes() == before


@pytest.mark.integration
def test_command_keeps_library_diagnostics_out_of_json_stdout(
    monkeypatch, tmp_path, capsys
):
    """Keep CLI stdout parseable as JSON while sending library diagnostics to stderr."""
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "train",
            "--env-file",
            str(tmp_path / "missing.env"),
            "--no-tracking",
            "--data-path",
            str(tmp_path / "trips.parquet"),
            "--model-path",
            str(tmp_path / "model.skops"),
        ],
    )
    result = Mock()
    result.to_dict.return_value = {"rmse_minutes": 1.0}

    def run():
        print("MLflow run diagnostics")
        return result

    with patch("src.train.TaxiTrainer.run", side_effect=run):
        main()
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {"rmse_minutes": 1.0}
    assert "MLflow run diagnostics" in captured.err
