"""Verify cohort separation, stored-batch identity and safe evidence publication."""

from hashlib import sha256

import pandas as pd
import pytest

from src.fastapi.schemas import PredictionRequest
from src.monitoring.data import (
    ReplayManifest,
    read_recorded_batch,
    split_snapshot,
    write_json,
)
from src.monitoring.store import PredictionStore


@pytest.mark.integration
def test_incomplete_or_wrong_model_batch_is_rejected(monitoring_run):
    """Reject stored batches with missing rows or a model identity different from the manifest."""
    _, monitoring = monitoring_run
    store = PredictionStore(monitoring.predictions_db, monitoring.retention_rows)
    store.initialize()
    manifest = ReplayManifest(
        batch_id="00000000-0000-0000-0000-000000000001",
        rows=5,
        model_sha256="a" * 64,
        dataset_sha256="b" * 64,
        records_sha256="d" * 64,
        selection={},
    )
    with pytest.raises(ValueError, match="incomplete"):
        read_recorded_batch(store, manifest)
    for _ in range(5):
        store.append(
            PredictionRequest(PULocationID=42, DOLocationID=43, trip_distance=2),
            12.5,
            "c" * 64,
            str(manifest.batch_id),
        )
    with pytest.raises(ValueError, match="identity"):
        read_recorded_batch(store, manifest)


@pytest.mark.integration
def test_reference_and_replay_are_disjoint_and_cover_prepared_fixture(monitoring_run):
    """Verify separate reference/replay rows cover the fixture and identify the same data bytes."""
    training, _ = monitoring_run
    reference, current, identity = split_snapshot(training)
    raw = pd.read_parquet(training.data_path)
    assert len(reference) == 64 and len(current) == 16
    assert set(reference.index).isdisjoint(current.index)
    assert set(reference.index) | set(current.index) == set(raw.index)
    assert identity == sha256(training.data_path.read_bytes()).hexdigest()


@pytest.mark.integration
def test_failed_manifest_serialization_preserves_previous_file(tmp_path):
    """Preserve existing completion evidence and remove temporary files after serialization fails."""
    path = tmp_path / "replay.json"
    path.write_text("previous evidence")
    with pytest.raises(ValueError):
        write_json(path, {"invalid": float("nan")})
    assert path.read_text() == "previous evidence"
    assert list(tmp_path.iterdir()) == [path]
