"""Regression checks for notebook preprocessing and the training entry point."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from mlflow import MlflowClient
import mlflow.sklearn
import numpy as np
import pandas as pd
import pytest
import skops.io
from pandas.testing import assert_frame_equal
from sklearn.model_selection import train_test_split

from src.features import FEATURES, TARGET
from src.preprocess import preprocess
from src.train import RANDOM_STATE, TEST_SIZE, evaluate_model, main, train

ROOT = Path(__file__).resolve().parents[2]


def trips(durations, distances):
    pickup = pd.Timestamp("2024-01-01")
    return pd.DataFrame({
        "lpep_pickup_datetime": pickup,
        "lpep_dropoff_datetime": pickup + pd.to_timedelta(durations, unit="min"),
        "PULocationID": 42,
        "DOLocationID": 43,
        "trip_distance": distances,
    })


class PreprocessTests(unittest.TestCase):
    @pytest.mark.unit
    def test_inclusive_filters_categories_and_input_preservation(self):
        raw = trips(
            [1, 60, 0.99, 60.01, 10, 10, 10, 10, None],
            [0.1, 100, 1, 1, 0.09, 100.01, None, 2, 1],
        )
        before = raw.copy(deep=True)
        prepared = preprocess(raw)
        assert_frame_equal(raw, before)
        self.assertEqual(prepared.index.tolist(), [0, 1, 7])
        self.assertEqual(prepared.columns.tolist(), FEATURES + [TARGET])
        self.assertEqual(prepared[TARGET].tolist(), [1.0, 60.0, 10.0])
        self.assertEqual(prepared["PULocationID"].tolist(), ["42"] * 3)
        self.assertEqual(prepared["DOLocationID"].tolist(), ["43"] * 3)


class TrainingTests(unittest.TestCase):
    @pytest.mark.integration
    @pytest.mark.mlflow
    def test_command_artifact_reload_and_metrics(self):
        raw = trips(list(range(1, 21)), list(range(1, 21)))
        with tempfile.TemporaryDirectory() as temporary:
            data_path = Path(temporary) / "trips.parquet"
            model_path = Path(temporary) / "models" / "taxi.skops"
            raw.to_parquet(data_path)
            client = MlflowClient(tracking_uri=f"sqlite:///{temporary}/mlflow.db")
            artifact_root = Path(temporary) / "artifacts"
            client.create_experiment(
                "taxi-duration-training", artifact_location=artifact_root.as_uri(),
            )
            completed = subprocess.run(
                [sys.executable, "-m", "src.train", "--data-path", str(data_path),
                 "--model-path", str(model_path),
                 "--tracking-uri", f"sqlite:///{temporary}/mlflow.db",
                 "--env-file", str(Path(temporary) / "missing.env")],
                cwd=ROOT, capture_output=True, text=True, check=True, timeout=120,
                env={key: value for key, value in os.environ.items()
                     if not key.startswith(("TAXI_", "MLFLOW_"))},
            )
            metrics = json.loads(completed.stdout)
            self.assertEqual(metrics["raw_rows"], 20)
            self.assertEqual(metrics["train_rows"], 16)
            self.assertEqual(metrics["test_rows"], 4)
            self.assertEqual(metrics["model_path"], str(model_path))
            model = skops.io.load(model_path)
            run = client.get_run(metrics["run_id"])
            self.assertEqual(run.info.status, "FINISHED")
            self.assertEqual(run.data.params["random_state"], "42")
            self.assertEqual(run.data.metrics["rmse_minutes"], metrics["rmse_minutes"])
            self.assertTrue(run.info.artifact_uri.startswith(artifact_root.as_uri() + "/"))
            download_root = Path(temporary) / "downloads"
            download_root.mkdir()
            artifact = client.download_artifacts(
                metrics["run_id"], "model", dst_path=str(download_root),
            )
            tracked_model = mlflow.sklearn.load_model(artifact)
            prepared = preprocess(raw)
            _, test_features, _, test_target = train_test_split(
                prepared[FEATURES], prepared[TARGET],
                random_state=RANDOM_STATE, test_size=TEST_SIZE,
            )
            self.assertAlmostEqual(
                evaluate_model(model, test_features, test_target), metrics["rmse_minutes"],
            )
            records = test_features.to_dict(orient="records")
            np.testing.assert_array_equal(model.predict(records), tracked_model.predict(records))
            self.assertLess(metrics["rmse_minutes"], 1e-8)
            names = model[0].get_feature_names_out()
            self.assertIn("PULocationID=42", names)
            self.assertIn("DOLocationID=43", names)
            self.assertTrue(np.isfinite(model.predict([
                {"PULocationID": "999", "DOLocationID": "998", "trip_distance": 2},
            ])).all())

    @pytest.mark.integration
    def test_empty_filtered_data_does_not_create_a_model(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_path = Path(temporary) / "trips.parquet"
            model_path = Path(temporary) / "taxi.skops"
            trips([0], [1]).to_parquet(data_path)
            with self.assertRaisesRegex(ValueError, "At least two trips"):
                train(data_path, model_path)
            self.assertFalse(model_path.exists())

    @pytest.mark.integration
    def test_serialization_failure_preserves_existing_artifact(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_path = Path(temporary) / "trips.parquet"
            model_path = Path(temporary) / "taxi.skops"
            trips(list(range(1, 21)), list(range(1, 21))).to_parquet(data_path)
            model_path.write_bytes(b"previous model")

            def fail_dump(model, path):
                path.write_bytes(b"partial output")
                raise OSError("Interrupted save")

            with patch("src.train.skops.io.dump", side_effect=fail_dump):
                with self.assertRaisesRegex(OSError, "Interrupted save"):
                    train(data_path, model_path)
            self.assertEqual(model_path.read_bytes(), b"previous model")
            self.assertEqual(sorted(p.name for p in Path(temporary).iterdir()),
                             ["taxi.skops", "trips.parquet"])

    @pytest.mark.integration
    def test_input_data_cannot_be_overwritten_by_model(self):
        with tempfile.TemporaryDirectory() as temporary:
            data_path = Path(temporary) / "trips.parquet"
            trips([1, 2], [1, 2]).to_parquet(data_path)
            before = data_path.read_bytes()
            with self.assertRaisesRegex(ValueError, "different path"):
                train(data_path, data_path)
            self.assertEqual(data_path.read_bytes(), before)


@pytest.mark.integration
def test_command_keeps_library_diagnostics_out_of_json_stdout(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sys, "argv", [
        "train", "--env-file", str(tmp_path / "missing.env"), "--no-tracking",
        "--data-path", str(tmp_path / "trips.parquet"),
        "--model-path", str(tmp_path / "model.skops"),
    ])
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


if __name__ == "__main__":
    unittest.main()
