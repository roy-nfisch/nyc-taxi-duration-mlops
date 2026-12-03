"""Small, fresh trip-data builders shared only by training tests."""

import pandas as pd
import pytest


@pytest.fixture
def make_trips():
    """Build completed trips with explicit durations/distances and valid zone IDs."""

    def build(durations, distances):
        pickup = pd.Timestamp("2024-01-01")
        return pd.DataFrame(
            {
                "lpep_pickup_datetime": pickup,
                "lpep_dropoff_datetime": pickup
                + pd.to_timedelta(durations, unit="min"),
                "PULocationID": 42,
                "DOLocationID": 43,
                "trip_distance": distances,
            }
        )

    return build
