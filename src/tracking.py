"""MLflow persistence for a completed taxi training result.

The tracker owns a client for one tracking store. Runtime configuration is
passed in by the training command, keeping environment loading at the boundary.
"""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

import mlflow.sklearn
from mlflow import MlflowClient
from mlflow.exceptions import MlflowException
from sklearn.pipeline import Pipeline

from src.config import TrainingSettings
from src.preprocess import FEATURES, TARGET


class MlflowTracker:
    """Store experiment metadata and models through an explicit MLflow client.

    ``tracking_uri`` identifies the store. Tests and other callers can supply
    ``client`` to control that dependency. Logging leaves MLflow's process-wide
    tracking URI and registered-model aliases untouched.
    """

    def __init__(self, tracking_uri: str, client: MlflowClient | None = None):
        self.client = client if client is not None else MlflowClient(tracking_uri=tracking_uri)

    def _experiment_id(self, name: str) -> str:
        """Resolve an experiment, tolerating another process creating it first."""
        experiment = self.client.get_experiment_by_name(name)
        if experiment is not None:
            return experiment.experiment_id
        try:
            return self.client.create_experiment(name)
        except MlflowException as error:
            if error.error_code != "RESOURCE_ALREADY_EXISTS":
                raise
        experiment = self.client.get_experiment_by_name(name)
        if experiment is None:
            raise RuntimeError(f"MLflow experiment could not be resolved: {name}")
        return experiment.experiment_id

    def log(
        self,
        model: Pipeline,
        data_path: Path,
        metrics: dict[str, float | int | str],
        settings: TrainingSettings,
    ) -> dict[str, str]:
        """Persist a fitted pipeline and return its run ID and model URI.

        ``data_path`` identifies the source filename and is never reopened.
        ``metrics`` contains the SHA-256 of the bytes parsed for training,
        row counts and RMSE in minutes. ``settings`` supplies the actual filter,
        split and experiment configuration for this run.

        Each invocation creates a run and stores the dataset SHA-256, training
        parameters, evaluation metrics, metadata JSON and an MLflow sklearn
        model using skops serialization. Model serialization uses the supplied
        fitted object, independent of concurrent local artifact replacement.
        Logging failures mark the created run FAILED; process interruptions
        mark it KILLED. The original exception propagates to the caller.
        """
        run = self.client.create_run(self._experiment_id(settings.experiment_name), tags={
            "mlflow.runName": "taxi-linear-regression",
            "prediction_scope": "historical replay",
        })
        run_id = run.info.run_id
        try:
            parameters = {
                "dataset": data_path.name,
                "dataset_sha256": metrics["dataset_sha256"],
                "features": json.dumps(FEATURES),
                "target": TARGET,
                "duration_min_minutes": settings.duration_min,
                "duration_max_minutes": settings.duration_max,
                "distance_min_miles": settings.distance_min,
                "distance_max_miles": settings.distance_max,
                "test_size": settings.test_size,
                "random_state": settings.random_state,
                "vectorizer": "DictVectorizer",
                "model": "LinearRegression",
                **{f"regression_{key}": value for key, value in model[-1].get_params().items()},
            }
            for key, value in parameters.items():
                self.client.log_param(run_id, key, value)
            for key in ("rmse_minutes", "raw_rows", "prepared_rows", "train_rows", "test_rows"):
                self.client.log_metric(run_id, key, float(metrics[key]))
            with TemporaryDirectory() as temporary:
                model_directory = Path(temporary) / "model"
                mlflow.sklearn.save_model(model, model_directory, serialization_format="skops")
                self.client.log_artifacts(run_id, str(model_directory), artifact_path="model")
                metadata = Path(temporary) / "training.json"
                metadata.write_text(json.dumps({"parameters": parameters, "metrics": metrics}, indent=2))
                self.client.log_artifact(run_id, str(metadata))
        except (KeyboardInterrupt, SystemExit):
            self.client.set_terminated(run_id, status="KILLED")
            raise
        except Exception:
            self.client.set_terminated(run_id, status="FAILED")
            raise
        self.client.set_terminated(run_id, status="FINISHED")
        return {"run_id": run_id, "model_uri": f"runs:/{run_id}/model"}
