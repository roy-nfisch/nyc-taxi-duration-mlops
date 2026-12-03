"""Check notebook preprocessing independently of training and persistence."""

import pytest
from pandas.testing import assert_frame_equal

from src.features import FEATURES, TARGET
from src.preprocess import preprocess


@pytest.mark.unit
def test_inclusive_filters_categories_and_input_preservation(make_trips):
    """Apply inclusive trip filters and categorical encoding without modifying source data."""
    raw = make_trips(
        [1, 60, 0.99, 60.01, 10, 10, 10, 10, None],
        [0.1, 100, 1, 1, 0.09, 100.01, None, 2, 1],
    )
    before = raw.copy(deep=True)
    prepared = preprocess(raw)
    assert_frame_equal(raw, before)
    assert prepared.index.tolist() == [0, 1, 7]
    assert prepared.columns.tolist() == FEATURES + [TARGET]
    assert prepared[TARGET].tolist() == [1.0, 60.0, 10.0]
    assert prepared["PULocationID"].tolist() == ["42"] * 3
    assert prepared["DOLocationID"].tolist() == ["43"] * 3
