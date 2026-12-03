"""Train the notebook's taxi duration baseline from a local parquet dataset."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import pandas as pd
import skops.io
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LinearRegression
from sklearn.metrics import root_mean_squared_error
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline, make_pipeline

from src.preprocess import FEATURES, TARGET, preprocess

TEST_SIZE = 0.2
RANDOM_STATE = 42
DEFAULT_DATA = Path("data/green_tripdata_2024-01.parquet")
DEFAULT_MODEL = Path("models/taxi-duration.skops")


def train_model(features: pd.DataFrame, target: pd.Series) -> Pipeline:
    """Return a fitted DictVectorizer and LinearRegression pipeline.

    Features must be prepared by preprocess, with string pickup/drop-off IDs
    and numeric trip_distance in miles. Target contains duration in minutes
    for the same rows, in the same order. Only these training rows are fitted.
    The returned pipeline predicts from lists of feature dictionaries.
    """
    model = make_pipeline(DictVectorizer(), LinearRegression())
    model.fit(features.to_dict(orient="records"), target)
    return model


def evaluate_model(model: Pipeline, features: pd.DataFrame, target: pd.Series) -> float:
    """Return RMSE in minutes from a fitted pipeline and held-out trips.

    Features use the same prepared columns and types as train_model. Target
    contains observed duration in minutes in the corresponding row order.
    Evaluation uses the existing fitted vectorizer and regression model.
    """
    predictions = model.predict(features.to_dict(orient="records"))
    return float(root_mean_squared_error(target, predictions))


def train(data_path: Path, model_path: Path) -> dict[str, float | int | str]:
    """Train from a local parquet file and atomically save a skops pipeline.

    Data must have the raw columns required by preprocess. Paths are resolved
    from the caller's working directory. Split prepared rows 80/20 using seed
    42, then fit on the training rows and evaluate on the held-out rows.

    Create the output directory as needed and replace an existing model only
    after serialization succeeds. Return RMSE in minutes, raw/prepared/split
    row counts, split settings and the model path. Raise ValueError when input
    and output resolve to the same path or fewer than two prepared trips
    remain. Data-reading, schema, fitting and filesystem errors propagate.
    """
    if data_path.resolve() == model_path.resolve():
        raise ValueError("The model output must use a different path from the input data.")
    dataframe = pd.read_parquet(data_path)
    prepared = preprocess(dataframe)
    if len(prepared) < 2:
        raise ValueError("At least two trips must remain after preprocessing.")
    train_features, test_features, train_target, test_target = train_test_split(
        prepared[FEATURES],
        prepared[TARGET],
        random_state=RANDOM_STATE,
        test_size=TEST_SIZE,
    )
    model = train_model(train_features, train_target)
    rmse = evaluate_model(model, test_features, test_target)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=model_path.parent) as temporary:
        temporary_model = Path(temporary) / model_path.name
        skops.io.dump(model, temporary_model)
        temporary_model.replace(model_path)
    return {
        "rmse_minutes": rmse,
        "raw_rows": len(dataframe),
        "prepared_rows": len(prepared),
        "train_rows": len(train_features),
        "test_rows": len(test_features),
        "test_size": TEST_SIZE,
        "random_state": RANDOM_STATE,
        "model_path": str(model_path),
    }


def main() -> None:
    """Parse file paths, run training and print metrics as JSON to stdout."""
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
        epilog=(
            "Run from the project root. Relative paths use the working directory. "
            "Prints row counts and held-out RMSE in minutes as JSON. "
            "Uses measured trip distance for historical replay."
        ),
    )
    parser.add_argument(
        "--data-path", type=Path, default=DEFAULT_DATA, metavar="PATH",
        help="Existing Green Taxi parquet containing timestamps, location IDs and distance",
    )
    parser.add_argument(
        "--model-path", type=Path, default=DEFAULT_MODEL, metavar="PATH",
        help="Output skops pipeline path; creates parent directories and replaces an existing model",
    )
    arguments = parser.parse_args()
    metrics = train(arguments.data_path, arguments.model_path)
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
