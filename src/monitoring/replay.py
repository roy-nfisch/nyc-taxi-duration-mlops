"""Send historical taxi trips over HTTP and verify saved-model parity.

The CLI passes validated settings from .env/process variables. A completed manifest is only
published after all responses and the stored monitoring cohort have been checked.
"""

import math
from uuid import uuid4

import pandas as pd
import requests

from src.config import MonitoringSettings, TrainingSettings
from src.monitoring.data import (
    ReplayManifest, read_recorded_batch, records_digest, selection_settings, split_snapshot,
    validate_paths, write_json,
)
from src.monitoring.store import PredictionStore
from src.predictor import TaxiPredictor
from src.fastapi.schemas import PredictionRequest, PredictionResponse


def replay(training: TrainingSettings, monitoring: MonitoringSettings) -> ReplayManifest:
    """Replay one disjoint cohort and verify predictions and recording end to end.

    Network/validation/parity/storage errors propagate. Redirects are rejected.
    Partial batches remain in the bounded store but never receive a completion
    manifest. An existing manifest is preserved if this attempt fails.
    """
    validate_paths(training, monitoring)
    _, replay_features, dataset_sha256 = split_snapshot(training)
    if monitoring.replay_rows > len(replay_features):
        raise ValueError('Replay rows exceed the available replay partition.')
    predictor = TaxiPredictor.from_artifact(training.model_path)
    batch_id = uuid4()
    expected_records = []
    with requests.Session() as session:
        for row in replay_features.head(monitoring.replay_rows).to_dict('records'):
            trip = PredictionRequest(
                PULocationID=int(row['PULocationID']), DOLocationID=int(row['DOLocationID']),
                trip_distance=float(row['trip_distance']),
            )
            response = session.post(
                str(monitoring.api_url).rstrip('/') + '/predict', json=trip.model_dump(),
                headers={'X-Replay-ID': str(batch_id)},
                timeout=monitoring.timeout_seconds, allow_redirects=False,
            )
            if response.status_code != 200:
                raise RuntimeError(f'Replay prediction returned HTTP {response.status_code}.')
            actual = PredictionResponse.model_validate(response.json()).predicted_duration_minutes
            if not math.isclose(actual, predictor.predict(trip), rel_tol=1e-9, abs_tol=1e-9):
                raise ValueError('HTTP prediction differs from the configured saved model.')
            expected_records.append({**trip.model_dump(), 'predicted_duration_minutes': actual})
    manifest = ReplayManifest(
        batch_id=batch_id, rows=monitoring.replay_rows,
        model_sha256=predictor.model_sha256, dataset_sha256=dataset_sha256,
        records_sha256=records_digest(pd.DataFrame(expected_records)),
        selection=selection_settings(training),
    )
    read_recorded_batch(PredictionStore(monitoring.predictions_db, monitoring.retention_rows), manifest)
    write_json(monitoring.replay_manifest, manifest.model_dump(mode='json'))
    return manifest
