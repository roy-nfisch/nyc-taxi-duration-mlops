"""Compare the reviewed training pipeline with a constant-duration baseline.

This diagnostic fits in memory and writes reports only. It never replaces a
served model, changes cleaning rules or records a promoted MLflow artifact.
"""

import argparse
import hashlib
import json
from io import BytesIO
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.dummy import DummyRegressor
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.model_selection import train_test_split

from src.config import TrainingSettings
from src.features import FEATURES, TARGET
from src.preprocess import TaxiPreprocessor
from src.train import train_model


def prediction_metrics(actual, predicted) -> dict[str, float]:
    """Return MAE and RMSE in minutes for paired observed/predicted durations."""
    return {
        "mae_minutes": float(mean_absolute_error(actual, predicted)),
        "rmse_minutes": float(root_mean_squared_error(actual, predicted)),
    }


def analyze(raw: pd.DataFrame, settings: TrainingSettings) -> tuple[dict, pd.DataFrame]:
    """Fit both candidates on identical training rows and inspect held-out errors.

    Preserve the supplied frame and existing preprocessing bounds. Source row
    numbers refer to zero-based parquet positions, independent of its index.
    Baseline fitting uses training targets only. All errors, including negative
    model predictions, remain in the metrics. Returned residuals contain test
    rows only, largest absolute error first; no model or input files are written.
    """
    source = raw.reset_index(drop=True)
    prepared = TaxiPreprocessor(settings).prepare(source)
    if len(prepared) < 2:
        raise ValueError("At least two trips must remain after preprocessing.")
    train_x, test_x, train_y, test_y = train_test_split(
        prepared[FEATURES],
        prepared[TARGET],
        test_size=settings.test_size,
        random_state=settings.random_state,
    )
    model = train_model(train_x, train_y)
    predicted = model.predict(test_x.to_dict(orient="records"))
    baseline = DummyRegressor(strategy="mean").fit(train_x, train_y)
    constant = baseline.predict(test_x)
    errors = test_x.copy()
    errors.insert(0, "source_row", test_x.index)
    errors["actual_minutes"] = test_y
    errors["predicted_minutes"] = predicted
    errors["baseline_minutes"] = constant
    errors["error_minutes"] = predicted - test_y.to_numpy()
    errors["absolute_error_minutes"] = errors["error_minutes"].abs()
    errors["squared_error"] = errors["error_minutes"] ** 2
    total_squared = errors["squared_error"].sum()
    errors["squared_error_share_pct"] = (
        errors["squared_error"] / total_squared * 100 if total_squared else 0.0
    )
    errors = errors.sort_values(
        "absolute_error_minutes", ascending=False, kind="stable"
    )
    duration = (
        source["lpep_dropoff_datetime"] - source["lpep_pickup_datetime"]
    ).dt.total_seconds() / 60
    bounds = {
        name: getattr(settings, name)
        for name in (
            "duration_min",
            "duration_max",
            "distance_min",
            "distance_max",
        )
    }
    report = {
        "scope": "Exploratory held-out evaluation; no filtering or deployment changes.",
        "raw_rows": len(source),
        "prepared_rows": len(prepared),
        "excluded_rows": len(source) - len(prepared),
        "train_rows": len(train_x),
        "test_rows": len(test_x),
        "random_state": settings.random_state,
        "test_size": settings.test_size,
        "bounds": bounds,
        "model": prediction_metrics(test_y, predicted),
        "training_mean_baseline": prediction_metrics(test_y, constant),
        "baseline_constant_minutes": float(baseline.constant_.item()),
        "raw_checks_overlapping": {
            "missing_duration": int(duration.isna().sum()),
            "duration_outside_bounds": int(
                (
                    duration.notna()
                    & ~duration.between(
                        settings.duration_min,
                        settings.duration_max,
                    )
                ).sum()
            ),
            "missing_distance": int(source["trip_distance"].isna().sum()),
            "distance_outside_bounds": int(
                (
                    source["trip_distance"].notna()
                    & ~source["trip_distance"].between(
                        settings.distance_min,
                        settings.distance_max,
                    )
                ).sum()
            ),
        },
        "prepared_duration_quantiles_minutes": prepared[TARGET]
        .quantile(
            [0, 0.25, 0.5, 0.75, 0.95, 0.99, 1],
        )
        .to_dict(),
        "negative_test_predictions": int(np.sum(predicted < 0)),
        "top_20_share_of_squared_error_pct": float(
            errors.head(20)["squared_error_share_pct"].sum(),
        ),
    }
    return report, errors


def main() -> None:
    """Load existing training settings and save diagnostics in a new directory.

    Refuse an existing output directory to avoid overwriting other evidence.
    The model path required by training settings is read but never written.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--data-path", type=Path)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    settings = TrainingSettings.from_environment(
        env_file=args.env_file,
        overrides={"data_path": args.data_path, "tracking_uri": ""},
    )
    if args.output_dir.exists():
        parser.error("Output directory already exists; choose a new directory.")
    # Evaluate one immutable byte snapshot, the same identity recorded in the report.
    data = settings.data_path.read_bytes()
    report, errors = analyze(pd.read_parquet(BytesIO(data)), settings)
    report["dataset_sha256"] = hashlib.sha256(data).hexdigest()
    args.output_dir.mkdir(parents=True, exist_ok=False)
    (args.output_dir / "metrics.json").write_text(
        json.dumps(report, indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    errors.to_csv(args.output_dir / "test_errors.csv", index=False)
    errors.head(20).to_csv(args.output_dir / "largest_errors.csv", index=False)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
