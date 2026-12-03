"""Check the shared model-input contract independently of HTTP and training."""

import pytest

from src.features import FEATURES, LOCATION_COLUMNS, encode_trip, is_supported_feature


@pytest.mark.unit
def test_encoded_trip_matches_the_shared_feature_contract():
    """Encode one trip with the shared feature order, string zone IDs and measured distance."""
    encoded = encode_trip(42, 43, 2.5)
    assert list(encoded) == FEATURES
    assert [encoded[column] for column in LOCATION_COLUMNS] == ["42", "43"]
    assert encoded["trip_distance"] == 2.5


@pytest.mark.unit
@pytest.mark.parametrize(
    "name", ["trip_distance", "PULocationID=1", "DOLocationID=265"]
)
def test_reachable_fitted_feature_names_are_supported(name):
    """Accept feature names reachable through the supported taxi request schema."""
    assert is_supported_feature(name)


@pytest.mark.unit
@pytest.mark.parametrize(
    "name",
    [
        "toll",
        "PULocationID=42.0",
        "DOLocationID=0",
        "PULocationID=01",
        "DOLocationID=-1",
        "DOLocationID=nan",
    ],
)
def test_unreachable_or_extra_feature_names_are_rejected(name):
    """Reject extra or malformed fitted feature names outside the inference contract."""
    assert not is_supported_feature(name)
