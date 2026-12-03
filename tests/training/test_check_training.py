"""Exercise CI data identity and model verification using isolated local stores."""

import hashlib
import json
import sqlite3
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import skops.io
import yaml
from mlflow import MlflowClient

from src.check_training import (
    main,
    verify_dataset,
    verify_retained_run,
    verify_training,
)
from src.config import TrainingSettings
from src.tracking import MlflowTracker
from src.train import TaxiTrainer


@pytest.fixture
def tracked_training(tmp_path, make_trips):
    """Produce a real fitted model and MLflow run with temporary DVC metadata."""
    raw = make_trips(range(1, 21), range(1, 21))
    data_path = tmp_path / "trips.parquet"
    raw.to_parquet(data_path)
    data = data_path.read_bytes()
    dvc_file = tmp_path / "trips.parquet.dvc"
    dvc_file.write_text(
        yaml.safe_dump(
            {
                "outs": [
                    {
                        "path": data_path.name,
                        "size": len(data),
                        "md5": hashlib.md5(data, usedforsecurity=False).hexdigest(),
                    }
                ]
            }
        )
    )
    settings = TrainingSettings(
        data_path=data_path,
        model_path=tmp_path / "model.skops",
        tracking_uri=f"sqlite:///{tmp_path}/mlflow.db",
        experiment_name="ci-check",
    )
    client = MlflowClient(tracking_uri=settings.tracking_uri)
    client.create_experiment(
        "ci-check", artifact_location=(tmp_path / "artifacts").as_uri()
    )
    result = TaxiTrainer(
        settings, tracker=MlflowTracker(settings.tracking_uri, client=client)
    ).run()
    return settings, result.to_dict(), dvc_file


@pytest.mark.integration
@pytest.mark.mlflow
def test_verification_reloads_both_models_and_checks_every_held_out_prediction(
    tracked_training,
):
    """Reload standalone and tracked artifacts and verify every held-out prediction against evidence."""
    settings, metrics, dvc_file = tracked_training
    result = verify_training(
        settings,
        metrics,
        dvc_file,
        retained_database=settings.model_path.parent / "mlflow.db",
    )
    assert result["status"] == "FINISHED"
    assert result["matching_predictions"] == result["test_rows"] == 4
    assert result["dataset_sha256"] == metrics["dataset_sha256"]
    assert result["rmse_minutes"] == pytest.approx(metrics["rmse_minutes"])


@pytest.mark.integration
@pytest.mark.mlflow
@pytest.mark.parametrize(
    "field,value,message",
    [
        ("dataset_sha256", "incorrect", "identify the verified dataset"),
        ("test_rows", 999, "Recorded test_rows"),
        ("rmse_minutes", 999, "Saved-model RMSE"),
    ],
)
def test_verification_rejects_incorrect_recorded_evidence(
    tracked_training, field, value, message
):
    """Reject recorded training evidence that disagrees with independently verified results."""
    settings, metrics, dvc_file = tracked_training
    metrics[field] = value
    with pytest.raises(ValueError, match=message):
        verify_training(
            settings,
            metrics,
            dvc_file,
            retained_database=settings.model_path.parent / "mlflow.db",
        )


@pytest.mark.integration
@pytest.mark.mlflow
def test_verification_rejects_an_unfinished_tracking_response(
    tracked_training, monkeypatch
):
    """Reject an unfinished tracking response even when the retained database contains a finished run."""
    settings, metrics, dvc_file = tracked_training
    real_client = MlflowClient(tracking_uri=settings.tracking_uri)
    completed_run = real_client.get_run(metrics["run_id"])
    assert completed_run.info.status == "FINISHED"
    tracking_client = Mock(wraps=real_client)
    tracking_client.get_run.return_value = SimpleNamespace(
        info=SimpleNamespace(status="KILLED", run_id=metrics["run_id"]),
        data=completed_run.data,
    )
    monkeypatch.setattr(
        "src.check_training.MlflowClient", Mock(return_value=tracking_client)
    )

    with pytest.raises(ValueError, match="MLflow run did not finish successfully"):
        verify_training(
            settings,
            metrics,
            dvc_file,
            retained_database=settings.model_path.parent / "mlflow.db",
        )


@pytest.mark.integration
@pytest.mark.mlflow
def test_verification_rejects_different_standalone_model_predictions(tracked_training):
    """Reject a standalone model whose predictions differ from the tracked model."""
    settings, metrics, dvc_file = tracked_training
    model = skops.io.load(settings.model_path)
    model[-1].intercept_ += 5
    skops.io.dump(model, settings.model_path)
    with pytest.raises(AssertionError):
        verify_training(
            settings,
            metrics,
            dvc_file,
            retained_database=settings.model_path.parent / "mlflow.db",
        )


@pytest.mark.integration
def test_dataset_verification_rejects_changed_bytes_even_with_same_size(tmp_path):
    """Detect changed dataset bytes even when file size remains unchanged."""
    data_path = tmp_path / "trips.parquet"
    data_path.write_bytes(b"changed")
    dvc_file = tmp_path / "trips.parquet.dvc"
    dvc_file.write_text(
        yaml.safe_dump(
            {
                "outs": [
                    {
                        "path": data_path.name,
                        "size": 7,
                        "md5": hashlib.md5(
                            b"initial", usedforsecurity=False
                        ).hexdigest(),
                    }
                ]
            }
        )
    )
    with pytest.raises(ValueError, match="committed DVC metadata"):
        verify_dataset(data_path, dvc_file)


@pytest.mark.integration
def test_data_only_command_checks_identity_without_contacting_tracking_server(
    monkeypatch,
    tmp_path,
    capsys,
):
    """Verify dataset identity without constructing a training run or contacting MLflow."""
    data_path = tmp_path / "trips.parquet"
    data_path.write_bytes(b"dataset identity")
    digest = hashlib.md5(data_path.read_bytes(), usedforsecurity=False).hexdigest()
    dvc_file = tmp_path / "trips.parquet.dvc"
    dvc_file.write_text(
        yaml.safe_dump(
            {
                "outs": [
                    {
                        "path": data_path.name,
                        "size": data_path.stat().st_size,
                        "md5": digest,
                    }
                ]
            }
        )
    )
    monkeypatch.setenv("TAXI_DATA_PATH", str(data_path))
    monkeypatch.setenv("TAXI_MODEL_PATH", str(tmp_path / "unused.skops"))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_training",
            "--env-file",
            str(tmp_path / "missing.env"),
            "--dvc-file",
            str(dvc_file),
            "--data-only",
        ],
    )
    client = Mock(side_effect=AssertionError("Data validation must not contact MLflow"))
    monkeypatch.setattr("src.check_training.MlflowClient", client)

    main()

    assert json.loads(capsys.readouterr().out) == {
        "dataset_sha256": hashlib.sha256(data_path.read_bytes()).hexdigest(),
    }
    client.assert_not_called()


@pytest.mark.integration
@pytest.mark.mlflow
def test_successful_tracking_run_cannot_validate_another_retained_database(
    tracked_training,
    monkeypatch,
    tmp_path,
):
    """Reject a retained database that does not contain the completed tracked run."""
    settings, metrics, dvc_file = tracked_training
    assert (
        MlflowClient(tracking_uri=settings.tracking_uri)
        .get_run(metrics["run_id"])
        .info.status
        == "FINISHED"
    )
    other_database = tmp_path / "other.db"
    MlflowClient(tracking_uri=f"sqlite:///{other_database}").search_experiments()
    metrics_path = tmp_path / "metrics.json"
    metrics_path.write_text(json.dumps(metrics))
    output = tmp_path / "verification.json"
    monkeypatch.setenv("TAXI_DATA_PATH", str(settings.data_path))
    monkeypatch.setenv("TAXI_MODEL_PATH", str(settings.model_path))
    monkeypatch.setenv("MLFLOW_TRACKING_URI", settings.tracking_uri)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "check_training",
            "--env-file",
            str(tmp_path / "missing.env"),
            "--dvc-file",
            str(dvc_file),
            "--metrics",
            str(metrics_path),
            "--retained-database",
            str(other_database),
            "--output",
            str(output),
        ],
    )
    with pytest.raises(ValueError, match="finished training run"):
        main()
    assert not output.exists()
    with sqlite3.connect(other_database) as connection:
        assert connection.execute("SELECT COUNT(*) FROM runs").fetchone()[0] == 0


@pytest.mark.integration
@pytest.mark.parametrize("existing_content", [None, b"not a SQLite database"])
def test_retained_run_check_never_creates_or_modifies_an_unusable_database(
    tmp_path, existing_content
):
    """Leave missing or unusable retained tracking databases untouched during verification."""
    database = tmp_path / "mlflow.db"
    if existing_content is not None:
        database.write_bytes(existing_content)
    with pytest.raises(ValueError, match="Cannot read the retained MLflow database"):
        verify_retained_run(database, "unrelated-run")
    if existing_content is None:
        assert not database.exists()
    else:
        assert database.read_bytes() == existing_content


@pytest.mark.integration
def test_retained_run_check_rejects_an_existing_unfinished_run(tmp_path):
    """Reject an existing KILLED retained run independently of the tracking client."""
    database = tmp_path / "mlflow.db"
    with sqlite3.connect(database) as connection:
        connection.execute("CREATE TABLE runs (run_uuid TEXT, status TEXT)")
        connection.execute("INSERT INTO runs VALUES (?, ?)", ("unfinished", "KILLED"))

    with pytest.raises(ValueError, match="does not contain the finished training run"):
        verify_retained_run(database, "unfinished")
