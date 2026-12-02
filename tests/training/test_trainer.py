"""Verify that application configuration and collaborators reach the trainer."""

from pathlib import Path
from unittest.mock import Mock

import pandas as pd
import pytest
import skops.io

from src.config import TrainingSettings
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
