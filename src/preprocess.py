"""Prepare completed Green Taxi trips for historical replay."""

import pandas as pd

FEATURES = ["PULocationID", "DOLocationID", "trip_distance"]
TARGET = "duration"
LOCATION_COLUMNS = ["PULocationID", "DOLocationID"]


def preprocess(dataframe: pd.DataFrame) -> pd.DataFrame:
    """Prepare model features and duration from completed Green Taxi trips.

    Input columns must include datetime-like lpep_pickup_datetime and
    lpep_dropoff_datetime, numeric trip_distance in miles, PULocationID and
    DOLocationID. Keep durations of 1–60 minutes and distances of 0.1–100
    miles, including both boundaries. Missing duration or distance is excluded.

    Return a new dataframe containing FEATURES followed by TARGET, retaining
    the selected rows' original index. Location IDs become strings and duration
    is measured in minutes. The input dataframe is unchanged. Missing columns
    raise KeyError; timestamp arithmetic requires compatible datetime types.
    """
    duration = (
        dataframe["lpep_dropoff_datetime"] - dataframe["lpep_pickup_datetime"]
    ).dt.total_seconds() / 60
    valid_trips = duration.between(1, 60) & dataframe["trip_distance"].between(0.1, 100)
    prepared = dataframe.loc[valid_trips, FEATURES].copy()
    prepared[TARGET] = duration.loc[valid_trips]
    prepared[LOCATION_COLUMNS] = prepared[LOCATION_COLUMNS].astype(str)
    return prepared
