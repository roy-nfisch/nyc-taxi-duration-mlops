"""Shared taxi schema, inference encoding and fitted feature-name validation.

Column identity belongs here; runtime settings do not. Training retains its
reviewed dataframe conversion, while serving validates the artifact encoding
before accepting requests. Encoding assumes already validated integer zone IDs.
"""

import re

PICKUP_COLUMN = "PULocationID"
DROPOFF_COLUMN = "DOLocationID"
DISTANCE_COLUMN = "trip_distance"
FEATURES = [PICKUP_COLUMN, DROPOFF_COLUMN, DISTANCE_COLUMN]
TARGET = "duration"
LOCATION_COLUMNS = [PICKUP_COLUMN, DROPOFF_COLUMN]
_ZONE_FEATURE = re.compile(
    rf"(?:{'|'.join(re.escape(column) for column in LOCATION_COLUMNS)})=[1-9][0-9]*"
)


def encode_trip(pickup_id: int, dropoff_id: int, distance: float) -> dict[str, str | float]:
    """Represent validated inputs exactly as the fitted vectorizer expects."""
    return {PICKUP_COLUMN: str(pickup_id), DROPOFF_COLUMN: str(dropoff_id),
            DISTANCE_COLUMN: distance}


def is_supported_feature(name: str) -> bool:
    """Accept only measured distance and reachable positive-integer zone categories."""
    return name == DISTANCE_COLUMN or _ZONE_FEATURE.fullmatch(name) is not None
