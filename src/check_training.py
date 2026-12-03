"""Verify a taxi CI run against DVC data and both saved model artifacts.

Run from the repository root with ``uv run --locked python -m src.check_training``.
Settings use the same CLI boundary configuration as training. Verification raises
on missing/changed data, unfinished MLflow runs or mismatched predictions/metrics.
"""

import argparse
from contextlib import closing
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from mlflow import MlflowClient
import mlflow.sklearn
import numpy as np
import pandas as pd
import skops.io
from sklearn.model_selection import train_test_split
import yaml

from src.config import TrainingSettings
from src.features import FEATURES, TARGET
from src.preprocess import TaxiPreprocessor
from src.train import evaluate_model


def verify_dataset(data_path: Path, dvc_file: Path) -> str:
    """Return SHA-256 after matching the file's name, size and MD5 to DVC.

    PyYAML is installed by the locked MLflow dependency. MD5 here identifies
    DVC content, not a security guarantee; acquisition separately pins SHA-256.
    """
    metadata = yaml.safe_load(dvc_file.read_text())["outs"]
    if len(metadata) != 1:
        raise ValueError("Expected one versioned taxi dataset.")
    expected = metadata[0]
    data = data_path.read_bytes()
    if (data_path.name != expected["path"] or len(data) != expected["size"]
            or hashlib.md5(data, usedforsecurity=False).hexdigest() != expected["md5"]):
        raise ValueError("Training input does not match the committed DVC metadata.")
    return hashlib.sha256(data).hexdigest()


def verify_retained_run(database: Path, run_id: str) -> None:
    """Require the finished run in this bundle, without creating or changing a DB.

    Read the runs table of the locked MLflow SQLite schema in read-only mode.
    An HTTP server's successful response alone cannot establish that this local
    database will contain the run after the workflow archives its output.
    """
    try:
        with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as connection:
            row = connection.execute(
                "SELECT status FROM runs WHERE run_uuid = ?", (run_id,),
            ).fetchone()
    except sqlite3.Error as error:
        raise ValueError("Cannot read the retained MLflow database.") from error
    if row != ("FINISHED",):
        raise ValueError("Retained MLflow database does not contain the finished training run.")


def verify_training(
    settings: TrainingSettings, metrics: dict, dvc_file: Path, *, retained_database: Path,
) -> dict:
    """Reload local/MLflow models and verify every held-out prediction.

    Uses an explicit MLflow client and a temporary artifact download directory.
    Require the run in the retained SQLite bundle as well as the HTTP store.
    No refitting or global tracking configuration changes occur. A successful
    result is JSON-ready evidence suitable for a workflow summary.
    """
    if settings.tracking_uri is None:
        raise ValueError("CI verification requires MLflow tracking.")
    dataset_sha256 = verify_dataset(settings.data_path, dvc_file)
    verify_retained_run(retained_database, metrics["run_id"])
    client = MlflowClient(tracking_uri=settings.tracking_uri)
    run = client.get_run(metrics["run_id"])
    if run.info.status != "FINISHED":
        raise ValueError("The MLflow run did not finish successfully.")
    if dataset_sha256 != metrics["dataset_sha256"] or dataset_sha256 != run.data.params["dataset_sha256"]:
        raise ValueError("MLflow and training must identify the verified dataset.")
    raw = pd.read_parquet(settings.data_path)
    prepared = TaxiPreprocessor(settings).prepare(raw)
    train_features, test_features, _, test_target = train_test_split(
        prepared[FEATURES], prepared[TARGET], test_size=settings.test_size,
        random_state=settings.random_state,
    )
    counts = {"raw_rows": len(raw), "prepared_rows": len(prepared),
              "train_rows": len(train_features), "test_rows": len(test_features)}
    for key, value in counts.items():
        if metrics[key] != value or run.data.metrics[key] != value:
            raise ValueError(f"Recorded {key} does not match the verified data split.")
    model = skops.io.load(settings.model_path)
    records = test_features.to_dict(orient="records")
    predictions = model.predict(records)
    with TemporaryDirectory() as temporary:
        artifact = client.download_artifacts(run.info.run_id, "model", dst_path=temporary)
        tracked_model = mlflow.sklearn.load_model(artifact)
        np.testing.assert_array_equal(predictions, tracked_model.predict(records))
    rmse = evaluate_model(model, test_features, test_target)
    if not math.isfinite(rmse) or not all(
        math.isclose(rmse, recorded, rel_tol=1e-10, abs_tol=1e-10)
        for recorded in (metrics["rmse_minutes"], run.data.metrics["rmse_minutes"])
    ):
        raise ValueError("Saved-model RMSE does not match the recorded training metrics.")
    return {"run_id": run.info.run_id, "status": run.info.status,
            "dataset_sha256": dataset_sha256, **counts, "rmse_minutes": rmse,
            "matching_predictions": len(predictions)}


def main() -> None:
    """Load settings and write verification evidence only after every check passes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--data-only", action="store_true", help="Check DVC identity before training")
    parser.add_argument("--metrics", type=Path)
    parser.add_argument("--dvc-file", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--retained-database", type=Path, help="SQLite store to retain with the model")
    args = parser.parse_args()
    if not args.data_only and any(value is None for value in (
        args.metrics, args.output, args.retained_database,
    )):
        parser.error("Run verification requires --metrics, --output and --retained-database.")
    settings = TrainingSettings.from_environment(env_file=args.env_file)
    if args.data_only:
        evidence = {"dataset_sha256": verify_dataset(settings.data_path, args.dvc_file)}
    else:
        evidence = verify_training(
            settings, json.loads(args.metrics.read_text()), args.dvc_file,
            retained_database=args.retained_database,
        )
    serialized = json.dumps(evidence, indent=2) + "\n"
    if args.output is not None:
        args.output.write_text(serialized)
    print(serialized, end="")


if __name__ == "__main__":
    main()
