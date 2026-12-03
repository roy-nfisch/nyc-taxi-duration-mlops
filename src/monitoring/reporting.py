"""Export Evidently input/prediction drift and quality reports from actual API records.

These reports describe historical replay, not live pickup-time predictions or
model accuracy. Accuracy requires observed targets paired with predictions.
"""

from pathlib import Path
from tempfile import TemporaryDirectory

from evidently import DataDefinition, Dataset, Report
from evidently.presets import DataDriftPreset, DataSummaryPreset
import pandas as pd

from src.config import MonitoringSettings, TrainingSettings
from src.features import LOCATION_COLUMNS
from src.monitoring.data import (
    ReplayManifest, read_recorded_batch, selection_settings, split_snapshot, validate_paths, write_json,
)
from src.monitoring.store import PredictionStore
from src.predictor import TaxiPredictor
from src.fastapi.schemas import PredictionRequest


def _reference_predictions(features: pd.DataFrame, predictor: TaxiPredictor) -> pd.DataFrame:
    """Apply the same saved model to the configured reference features."""
    result = features.copy()
    result['predicted_duration_minutes'] = [predictor.predict(PredictionRequest(
        PULocationID=int(row['PULocationID']), DOLocationID=int(row['DOLocationID']),
        trip_distance=float(row['trip_distance']),
    )) for row in features.to_dict('records')]
    return result


def generate_report(training: TrainingSettings, monitoring: MonitoringSettings) -> dict:
    """Compare a complete recorded batch against its exact reference selection.

    Refuse changed data, model, filters or split settings. Use actual API records
    as current data, never locally regenerated predictions. Export HTML, JSON and
    a provenance summary under the canonical batch UUID; errors propagate.
    """
    validate_paths(training, monitoring)
    manifest = ReplayManifest.model_validate_json(monitoring.replay_manifest.read_text())
    reference, _, dataset_sha256 = split_snapshot(training)
    predictor = TaxiPredictor.from_artifact(training.model_path)
    if (dataset_sha256 != manifest.dataset_sha256 or predictor.model_sha256 != manifest.model_sha256
            or selection_settings(training) != manifest.selection):
        raise ValueError('Report data, model or selection settings differ from the replay manifest.')
    current = read_recorded_batch(
        PredictionStore(monitoring.predictions_db, monitoring.retention_rows), manifest,
    )
    reference = _reference_predictions(reference, predictor)
    for frame in (reference, current):
        frame[LOCATION_COLUMNS] = frame[LOCATION_COLUMNS].astype(str)
    definition = DataDefinition(
        categorical_columns=LOCATION_COLUMNS,
        numerical_columns=['trip_distance', 'predicted_duration_minutes'],
    )
    snapshot = Report([DataSummaryPreset(), DataDriftPreset()]).run(
        reference_data=Dataset.from_pandas(reference, data_definition=definition),
        current_data=Dataset.from_pandas(current, data_definition=definition),
    )
    monitoring.report_dir.mkdir(parents=True, exist_ok=True)
    stem = str(manifest.batch_id)
    html, data = monitoring.report_dir / f'{stem}.html', monitoring.report_dir / f'{stem}.json'
    with TemporaryDirectory(dir=monitoring.report_dir) as temporary:
        temporary = Path(temporary)
        snapshot.save_html(str(temporary / 'report.html'))
        snapshot.save_json(str(temporary / 'report.json'))
        (temporary / 'report.html').replace(html)
        (temporary / 'report.json').replace(data)
    summary = {
        **manifest.model_dump(mode='json'), 'reference_rows': len(reference),
        'current_rows': len(current), 'html': str(html), 'json': str(data),
        'scope': 'Input and prediction quality/drift; no accuracy claim without observed targets.',
    }
    write_json(monitoring.report_dir / f'{stem}.summary.json', summary)
    return summary
