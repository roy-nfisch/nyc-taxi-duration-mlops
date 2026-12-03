"""Verify that application configuration and collaborators reach the trainer."""

import hashlib
from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pytest
import skops.io

from src.config import PreprocessingSettings, TrainingSettings
from src.preprocess import TaxiPreprocessor
from src.train import TaxiTrainer


@pytest.mark.integration
def test_trainer_uses_injected_configuration_and_tracker(tmp_path):
    pickup = pd.Timestamp("2024-01-01")
    raw = pd.DataFrame({
        "lpep_pickup_datetime": pickup,
        "lpep_dropoff_datetime": pickup + pd.to_timedelta(range(1, 21), unit="min"),
        "PULocationID": 42,
        "DOLocationID": 43,
        "trip_distance": list(range(1, 21)),
    })
    data_path = tmp_path / "trips.parquet"
    raw.to_parquet(data_path)
    settings = TrainingSettings(
        data_path=data_path, model_path=tmp_path / "model.skops",
        test_size=0.25, random_state=7, duration_min=5,
        tracking_uri=None,
    )
    preprocessor = Mock(wraps=TaxiPreprocessor(settings))
    preprocessor.settings = settings
    tracker = Mock()
    tracker.log.return_value = {"run_id": "injected-run", "model_uri": "runs:/injected-run/model"}
    result = TaxiTrainer(settings, preprocessor=preprocessor, tracker=tracker).run()

    assert preprocessor.prepare.call_count == 1
    assert result.prepared_rows == 16
    assert result.train_rows == 12
    assert result.test_rows == 4
    assert result.random_state == 7
    assert result.run_id == "injected-run"
    model, logged_path, metrics, logged_settings = tracker.log.call_args.args
    assert logged_path == data_path
    assert logged_settings is settings
    assert metrics["test_size"] == 0.25
    assert model[-1].__class__.__name__ == "LinearRegression"
    assert Path(result.model_path).exists()
    restored = skops.io.load(settings.model_path)
    rows = [{"PULocationID": "42", "DOLocationID": "43", "trip_distance": 5}]
    assert restored.predict(rows) == pytest.approx(model.predict(rows))


@pytest.mark.unit
@pytest.mark.parametrize("field,value", [
    ("duration_min", 5), ("duration_max", 30),
    ("distance_min", 1), ("distance_max", 50),
])
def test_trainer_rejects_mismatched_preprocessor_filters(field, value):
    settings = TrainingSettings(data_path=Path("unused.parquet"), model_path=Path("unused.skops"))
    preprocessor = TaxiPreprocessor(PreprocessingSettings(**{field: value}))
    with pytest.raises(ValueError, match=f"Preprocessor {field} must match"):
        TaxiTrainer(settings, preprocessor=preprocessor)


@pytest.mark.unit
def test_trainer_accepts_equivalent_preprocessing_settings():
    settings = TrainingSettings(data_path=Path("unused.parquet"), model_path=Path("unused.skops"))
    preprocessor = TaxiPreprocessor(PreprocessingSettings())
    assert TaxiTrainer(settings, preprocessor=preprocessor).preprocessor is preprocessor


@pytest.mark.integration
@pytest.mark.mlflow
def test_tracked_checksum_matches_training_snapshot_when_source_is_replaced(tmp_path):
    from mlflow import MlflowClient
    from src.tracking import MlflowTracker

    data_path = tmp_path / "trips.parquet"
    pickup = pd.Timestamp("2024-01-01")
    raw = pd.DataFrame({
        "lpep_pickup_datetime": pickup,
        "lpep_dropoff_datetime": pickup + pd.to_timedelta(range(1, 21), unit="min"),
        "PULocationID": 42, "DOLocationID": 43, "trip_distance": list(range(1, 21)),
    })
    raw.to_parquet(data_path)
    expected_sha256 = hashlib.sha256(data_path.read_bytes()).hexdigest()
    replacement = tmp_path / "replacement.parquet"
    raw.iloc[:10].to_parquet(replacement)
    settings = TrainingSettings(
        data_path=data_path, model_path=tmp_path / "model.skops",
        tracking_uri=f"sqlite:///{tmp_path}/mlflow.db", experiment_name="snapshot-test",
    )
    client = MlflowClient(tracking_uri=settings.tracking_uri)
    client.create_experiment(settings.experiment_name, artifact_location=(tmp_path / "artifacts").as_uri())

    class ReplacingPreprocessor(TaxiPreprocessor):
        def prepare(self, dataframe):
            replacement.replace(data_path)
            return super().prepare(dataframe)

    result = TaxiTrainer(
        settings, preprocessor=ReplacingPreprocessor(settings),
        tracker=MlflowTracker(settings.tracking_uri, client=client),
    ).run()
    run = client.get_run(result.run_id)
    assert run.info.status == "FINISHED"
    assert result.raw_rows == run.data.metrics["raw_rows"] == 20
    assert len(pd.read_parquet(data_path)) == 10
    assert result.dataset_sha256 == run.data.params["dataset_sha256"] == expected_sha256
    assert hashlib.sha256(data_path.read_bytes()).hexdigest() != expected_sha256


@pytest.mark.unit
def test_trainer_rejects_preprocessor_reconfigured_before_run():
    settings = TrainingSettings(data_path=Path("unused.parquet"), model_path=Path("unused.skops"))
    preprocessor = TaxiPreprocessor(PreprocessingSettings())
    tracker = Mock()
    trainer = TaxiTrainer(settings, preprocessor=preprocessor, tracker=tracker)
    preprocessor.settings = PreprocessingSettings(duration_min=5)

    with pytest.raises(ValueError, match="Preprocessor duration_min must match"):
        trainer.run()
    tracker.log.assert_not_called()
