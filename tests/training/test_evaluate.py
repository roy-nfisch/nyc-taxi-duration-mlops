"""Checks for paired model/baseline evaluation without changing training rules."""

import json
import sys

import pandas as pd
import pytest
from sklearn.model_selection import train_test_split

from src.config import TrainingSettings
from src.evaluate import analyze, main, prediction_metrics
from src.features import FEATURES, TARGET
from src.preprocess import TaxiPreprocessor


@pytest.mark.unit
def test_metrics_distinguish_absolute_and_squared_error():
    """A large miss increases RMSE more than MAE, in the same minute units."""
    assert prediction_metrics([0, 0], [2, 10]) == pytest.approx(
        {
            "mae_minutes": 6,
            "rmse_minutes": 52**0.5,
        }
    )


@pytest.mark.unit
def test_comparison_uses_training_mean_and_preserves_input(tmp_path, make_trips):
    """Use training-only baseline and keep every held-out prediction in the report."""
    raw = make_trips(list(range(1, 21)), list(range(1, 21)))
    before = raw.copy(deep=True)
    settings = TrainingSettings(
        data_path=tmp_path / "unused.parquet", model_path=tmp_path / "untouched.skops"
    )
    report, errors = analyze(raw, settings)
    prepared = TaxiPreprocessor(settings).prepare(raw)
    _, test_x, train_y, test_y = train_test_split(
        prepared[FEATURES],
        prepared[TARGET],
        random_state=settings.random_state,
        test_size=settings.test_size,
    )
    pd.testing.assert_frame_equal(raw, before)
    assert not settings.model_path.exists()
    assert report["baseline_constant_minutes"] == pytest.approx(train_y.mean())
    assert report["training_mean_baseline"] == pytest.approx(
        prediction_metrics(test_y, [train_y.mean()] * len(test_y)),
    )
    assert set(errors["source_row"]) == set(test_x.index)
    assert errors["absolute_error_minutes"].is_monotonic_decreasing
    assert report["train_rows"] + report["test_rows"] == report["prepared_rows"]
    assert report["model"]["mae_minutes"] < 1e-8


@pytest.mark.unit
def test_empty_prepared_data_fails_explicitly(tmp_path, make_trips):
    """Reject insufficient valid data before fitting or writing anything."""
    settings = TrainingSettings(
        data_path=tmp_path / "input", model_path=tmp_path / "output"
    )
    with pytest.raises(ValueError, match="At least two trips"):
        analyze(make_trips([0], [0]), settings)


@pytest.mark.integration
def test_command_writes_reports_without_replacing_model(
    tmp_path,
    make_trips,
    monkeypatch,
    capsys,
):
    """Publish diagnostic files, preserve inputs/artifact, and refuse overwrites."""
    data = tmp_path / "input.parquet"
    model = tmp_path / "model.skops"
    output = tmp_path / "evaluation"
    make_trips(list(range(1, 21)), list(range(1, 21))).to_parquet(data)
    original = data.read_bytes()
    model.write_bytes(b"preserve served model")
    monkeypatch.setenv("TAXI_MODEL_PATH", str(model))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "evaluate",
            "--env-file",
            str(tmp_path / "absent.env"),
            "--data-path",
            str(data),
            "--output-dir",
            str(output),
        ],
    )
    main()
    report = json.loads(capsys.readouterr().out)
    assert json.loads((output / "metrics.json").read_text()) == report
    assert len(pd.read_csv(output / "test_errors.csv")) == report["test_rows"]
    assert (output / "largest_errors.csv").exists()
    assert model.read_bytes() == b"preserve served model"
    assert data.read_bytes() == original
    with pytest.raises(SystemExit) as failure:
        main()
    assert failure.value.code == 2
