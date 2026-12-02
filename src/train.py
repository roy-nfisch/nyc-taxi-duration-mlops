"""Train a configured Green Taxi duration pipeline for historical replay."""

import argparse
from contextlib import redirect_stdout
from dataclasses import asdict, dataclass, replace
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from typing import Protocol

import pandas as pd
import skops.io
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import root_mean_squared_error
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline, make_pipeline

from src.config import (
    BASELINE_RANDOM_STATE,
    BASELINE_TEST_SIZE,
    DEFAULT_EXPERIMENT_NAME,
    TrainingSettings,
)
from src.features import FEATURES, TARGET
from src.preprocess import TaxiPreprocessor

TEST_SIZE = BASELINE_TEST_SIZE
RANDOM_STATE = BASELINE_RANDOM_STATE


class TrainingTracker(Protocol):
    """Dependency accepted by TaxiTrainer for recording a completed model."""

    def log(
        self, model: Pipeline, data_path: Path,
        metrics: dict[str, float | int | str], settings: TrainingSettings,
    ) -> dict[str, str]:
        """Record metrics including snapshot dataset_sha256; return run_id/model_uri."""
        ...


@dataclass(frozen=True)
class TrainingResult:
    """Evaluation and artifact details produced by one training invocation."""

    rmse_minutes: float
    raw_rows: int
    prepared_rows: int
    train_rows: int
    test_rows: int
    test_size: float
    random_state: int
    model_path: str
    dataset_sha256: str
    run_id: str | None = None
    model_uri: str | None = None

    def to_dict(self) -> dict[str, float | int | str]:
        """Return JSON-ready metrics, omitting absent tracking identifiers."""
        return {key: value for key, value in asdict(self).items() if value is not None}


def train_model(features: pd.DataFrame, target: pd.Series) -> Pipeline:
    """Fit and return a DictVectorizer and LinearRegression pipeline.

    Features contain string pickup/drop-off IDs and numeric distance in
    miles as prepared by TaxiPreprocessor. Target contains duration in
    minutes for the same rows and order. The returned pipeline owns fitted
    state and predicts from lists of feature dictionaries.
    """
    model = make_pipeline(DictVectorizer(), LinearRegression())
    model.fit(features.to_dict(orient="records"), target)
    return model


def evaluate_model(model: Pipeline, features: pd.DataFrame, target: pd.Series) -> float:
    """Return held-out RMSE in minutes using the fitted model's existing state.

    Features and target use the prepared schema and corresponding row order
    expected by train_model. Evaluation performs no fitting or configuration
    loading. Scikit-learn validation errors propagate to the caller.
    """
    predictions = model.predict(features.to_dict(orient="records"))
    return float(root_mean_squared_error(target, predictions))


class TaxiTrainer:
    """Coordinate one training run using explicitly supplied dependencies.

    Settings define paths, filters and split behavior. The preprocessor owns
    feature preparation and the optional tracker records the trained result.
    Injected preprocessors must use the same filter bounds as settings.
    Neither this class nor its dependencies load runtime environment values.
    """

    def __init__(
        self,
        settings: TrainingSettings,
        preprocessor: TaxiPreprocessor | None = None,
        tracker: TrainingTracker | None = None,
    ) -> None:
        self.settings = settings
        self.preprocessor = preprocessor if preprocessor is not None else TaxiPreprocessor(settings)
        self.tracker = tracker
        self._validate_preprocessor_settings()

    def _validate_preprocessor_settings(self) -> None:
        """Reject filter drift before preparation or any artifact writes."""
        for name in ("duration_min", "duration_max", "distance_min", "distance_max"):
            if getattr(self.preprocessor.settings, name) != getattr(self.settings, name):
                raise ValueError(f"Preprocessor {name} must match training settings.")

    def run(self) -> TrainingResult:
        """Read local parquet, prepare/split trips, fit, evaluate and persist.

        The parquet is read into memory once for parsing and its SHA-256.
        At least two prepared trips are required. The output directory is
        created as needed. A previous local model is replaced only after
        serialization succeeds. Each tracker receives the fitted model and
        the same settings used for training. Tracking failures propagate
        after the local model is saved. Data, schema and filesystem errors
        also propagate, preserving their original exception details.
        """
        self._validate_preprocessor_settings()
        # Hash and parse the same snapshot, even if the source path is replaced.
        dataset = self.settings.data_path.read_bytes()
        dataset_sha256 = hashlib.sha256(dataset).hexdigest()
        dataframe = pd.read_parquet(BytesIO(dataset))
        del dataset
        prepared = self.preprocessor.prepare(dataframe)
        if len(prepared) < 2:
            raise ValueError("At least two trips must remain after preprocessing.")
        train_features, test_features, train_target, test_target = train_test_split(
            prepared[FEATURES], prepared[TARGET],
            random_state=self.settings.random_state, test_size=self.settings.test_size,
        )
        model = train_model(train_features, train_target)
        rmse = evaluate_model(model, test_features, test_target)
        self.settings.model_path.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=self.settings.model_path.parent) as temporary:
            temporary_model = Path(temporary) / self.settings.model_path.name
            skops.io.dump(model, temporary_model)
            temporary_model.replace(self.settings.model_path)
        result = TrainingResult(
            rmse_minutes=rmse, raw_rows=len(dataframe), prepared_rows=len(prepared),
            train_rows=len(train_features), test_rows=len(test_features),
            test_size=self.settings.test_size, random_state=self.settings.random_state,
            model_path=str(self.settings.model_path), dataset_sha256=dataset_sha256,
        )
        if self.tracker is not None:
            tracking = self.tracker.log(model, self.settings.data_path, result.to_dict(), self.settings)
            result = replace(result, **tracking)
        return result


def train(
    data_path: Path,
    model_path: Path,
    *,
    tracking_uri: str | None = None,
    experiment_name: str = DEFAULT_EXPERIMENT_NAME,
) -> dict[str, float | int | str]:
    """Provide the compatible dictionary-returning training entry point.

    This function uses baseline configuration and performs no .env loading.
    Paths are relative to the caller's working directory. Supply tracking_uri
    to construct an MLflow tracker, or use TaxiTrainer directly for injected
    dependencies and custom settings. Tracking failures leave the saved local
    model available and propagate to the caller.
    """
    settings = TrainingSettings(
        data_path=data_path, model_path=model_path, tracking_uri=tracking_uri,
        experiment_name=experiment_name,
    )
    tracker = None
    if settings.tracking_uri is not None:
        from src.tracking import MlflowTracker

        tracker = MlflowTracker(settings.tracking_uri)
    return TaxiTrainer(settings, tracker=tracker).run().to_dict()


def main() -> None:
    """Load settings, construct dependencies and print one result as JSON."""
    parser = argparse.ArgumentParser(
        description=__doc__,
        epilog=(
            "CLI options override process variables, which override .env. "
            "Supply both data and model paths. Relative paths use the working directory. "
            "Output includes held-out RMSE in minutes and artifact details. "
            "Measured distance supports historical replay."
        ),
    )
    parser.add_argument("--env-file", type=Path, default=Path(".env"), metavar="PATH",
                        help="Optional dotenv file (default .env); values are read literally")
    parser.add_argument("--data-path", default=None, metavar="PATH",
                        help="Local taxi parquet; overrides TAXI_DATA_PATH")
    parser.add_argument("--model-path", default=None, metavar="PATH",
                        help="Output skops pipeline; overrides TAXI_MODEL_PATH")
    parser.add_argument("--test-size", type=float, default=None,
                        help="Held-out row fraction; overrides TAXI_TEST_SIZE")
    parser.add_argument("--random-state", type=int, default=None,
                        help="Split seed; overrides TAXI_RANDOM_STATE")
    parser.add_argument("--tracking-uri", default=None,
                        help="MLflow URI; overrides MLFLOW_TRACKING_URI")
    parser.add_argument("--experiment-name", default=None,
                        help="MLflow experiment; overrides MLFLOW_EXPERIMENT_NAME")
    parser.add_argument("--no-tracking", action="store_true",
                        help="Save the local model without recording an MLflow run")
    arguments = parser.parse_args()
    overrides = vars(arguments).copy()
    env_file = overrides.pop("env_file")
    no_tracking = overrides.pop("no_tracking")
    try:
        settings = TrainingSettings.from_environment(env_file=env_file, overrides=overrides)
        if no_tracking:
            settings = replace(settings, tracking_uri=None)
    except (TypeError, ValueError) as error:
        parser.error(str(error))
    tracker = None
    if settings.tracking_uri is not None:
        from src.tracking import MlflowTracker

        tracker = MlflowTracker(settings.tracking_uri)
    # MLflow can print run links; keep stdout reserved for the JSON result.
    with redirect_stdout(sys.stderr):
        result = TaxiTrainer(settings, tracker=tracker).run()
    print(json.dumps(result.to_dict(), indent=2))


if __name__ == "__main__":
    main()
