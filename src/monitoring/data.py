"""Snapshot data and identify a bounded, reproducible historical replay cohort."""

import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import NamedTemporaryFile
from uuid import UUID

import pandas as pd
from pydantic import BaseModel, ConfigDict, Field
from sklearn.model_selection import train_test_split

from src.config import MonitoringSettings, TrainingSettings
from src.features import FEATURES
from src.preprocess import TaxiPreprocessor
from src.monitoring.store import PredictionStore


class ReplayManifest(BaseModel):
    """Evidence for one completed HTTP batch, tied to exact data/model bytes."""

    model_config = ConfigDict(frozen=True, extra='forbid')
    batch_id: UUID
    rows: int = Field(strict=True, ge=5, le=10000)
    model_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    dataset_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    records_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    # Split/filter settings identify how the reference and replay were selected.
    selection: dict[str, float | int]


def split_snapshot(settings: TrainingSettings) -> tuple[pd.DataFrame, pd.DataFrame, str]:
    """Return disjoint reference/replay features and SHA-256 from the same parquet bytes.

    Use the configured filters and seed. These partitions are disjoint within
    this split; fit-time provenance for an existing artifact is not established.
    Observed targets are intentionally excluded from drift reporting.
    """
    snapshot = settings.data_path.read_bytes()
    prepared = TaxiPreprocessor(settings).prepare(pd.read_parquet(BytesIO(snapshot)))
    reference, replay_features = train_test_split(
        prepared[FEATURES], test_size=settings.test_size, random_state=settings.random_state,
    )
    return reference, replay_features, hashlib.sha256(snapshot).hexdigest()


def selection_settings(settings: TrainingSettings) -> dict[str, float | int]:
    """Capture the filters and split that determine the monitoring cohorts."""
    return {name: getattr(settings, name) for name in (
        'test_size', 'random_state', 'duration_min', 'duration_max', 'distance_min', 'distance_max',
    )}


def read_recorded_batch(store: PredictionStore, manifest: ReplayManifest) -> pd.DataFrame:
    """Reject incomplete, evicted or mixed-model cohorts instead of reporting them."""
    records = store.read_batch(str(manifest.batch_id))
    if len(records) != manifest.rows:
        raise ValueError('Replay records are incomplete; check recording failures and retention.')
    if set(records.model_sha256) != {manifest.model_sha256}:
        raise ValueError('Recorded model identity does not match the replay artifact.')
    records = records.drop(columns='model_sha256')
    if records_digest(records) != manifest.records_sha256:
        raise ValueError('Recorded batch content differs from the verified HTTP cohort.')
    return records


def write_json(path: Path, value: dict) -> None:
    """Publish a complete manifest atomically; preserve an older file on failure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with NamedTemporaryFile(mode='w', dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(value, handle, indent=2, allow_nan=False)
            handle.write('\n')
        temporary.replace(path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def records_digest(records: pd.DataFrame) -> str:
    """Hash ordered typed inputs and HTTP predictions without dataframe metadata."""
    canonical = [{
        'PULocationID': str(row['PULocationID']), 'DOLocationID': str(row['DOLocationID']),
        'trip_distance': float(row['trip_distance']),
        'predicted_duration_minutes': float(row['predicted_duration_minutes']),
    } for row in records.to_dict('records')]
    payload = json.dumps(canonical, sort_keys=True, separators=(',', ':'), allow_nan=False)
    return hashlib.sha256(payload.encode()).hexdigest()


def validate_paths(training: TrainingSettings, monitoring: MonitoringSettings) -> None:
    """Reject destructive resolved path collisions before any HTTP or writes."""
    inputs = {training.data_path.resolve(), training.model_path.resolve()}
    db = monitoring.predictions_db.resolve()
    manifest = monitoring.replay_manifest.resolve()
    report_dir = monitoring.report_dir.resolve()
    if db == manifest or inputs.intersection({db, manifest}):
        raise ValueError('Monitoring outputs must differ from each other and the data/model inputs.')
    if any(path == report_dir or report_dir in path.parents for path in inputs | {db, manifest}):
        raise ValueError('Report directory must be separate from input files and other monitoring outputs.')
