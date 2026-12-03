"""Prepare completed Green Taxi trips for historical replay."""

import pandas as pd

from src.config import PreprocessingSettings

FEATURES = ["PULocationID", "DOLocationID", "trip_distance"]
TARGET = "duration"
LOCATION_COLUMNS = ["PULocationID", "DOLocationID"]

# Compatibility aliases for callers using the reviewed baseline defaults.
_DEFAULTS = PreprocessingSettings()
DURATION_MIN = _DEFAULTS.duration_min
DURATION_MAX = _DEFAULTS.duration_max
DISTANCE_MIN = _DEFAULTS.distance_min
DISTANCE_MAX = _DEFAULTS.distance_max


class TaxiPreprocessor:
    """Prepare trip features using the settings supplied by the caller."""

    def __init__(self, settings: PreprocessingSettings) -> None:
        self.settings = settings

    def prepare(self, dataframe: pd.DataFrame) -> pd.DataFrame:
        """Return filtered model features and observed duration in minutes.

        Input requires datetime-like lpep_pickup_datetime and
        lpep_dropoff_datetime, numeric trip_distance in miles, PULocationID
        and DOLocationID. Apply configured inclusive duration and distance
        bounds, excluding missing duration or distance.

        Return FEATURES followed by TARGET with the original selected index.
        Location IDs become strings. Input data is preserved. Missing columns
        raise KeyError and incompatible timestamps fail during subtraction.
        """
        duration = (
            dataframe["lpep_dropoff_datetime"] - dataframe["lpep_pickup_datetime"]
        ).dt.total_seconds() / 60
        valid_trips = duration.between(self.settings.duration_min, self.settings.duration_max)
        valid_trips &= dataframe["trip_distance"].between(
            self.settings.distance_min, self.settings.distance_max,
        )
        prepared = dataframe.loc[valid_trips, FEATURES].copy()
        prepared[TARGET] = duration.loc[valid_trips]
        prepared[LOCATION_COLUMNS] = prepared[LOCATION_COLUMNS].astype(str)
        return prepared


def preprocess(
    dataframe: pd.DataFrame, settings: PreprocessingSettings | None = None,
) -> pd.DataFrame:
    """Prepare trips with supplied settings or the reviewed notebook defaults.

    This compatible functional entry point performs no environment or .env
    loading. Use TaxiPreprocessor when reusing one configuration across calls.
    See TaxiPreprocessor.prepare for the input and output contracts.
    """
    return TaxiPreprocessor(settings if settings is not None else _DEFAULTS).prepare(dataframe)
