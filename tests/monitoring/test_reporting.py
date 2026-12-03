"""Verify independent provenance guards and report integrity against real records."""

import sqlite3

import pytest
import skops.io

from src.monitoring.reporting import generate_report
from src.predictor import TaxiPredictor


@pytest.mark.integration
@pytest.mark.parametrize("changed", ["dataset_sha256", "model_sha256", "selection"])
def test_report_refuses_each_changed_provenance_field(
    monitoring_run, recorded_batch, changed
):
    """Independently reject changed data identity, replacement model or selection settings."""
    training, monitoring = monitoring_run
    if changed == "model_sha256":
        # Keep the verified manifest and recorded requests on model A. A
        # compatible model B at the configured path must be rejected before
        # scoring a reference with a different model than the API used.
        model = TaxiPredictor.from_artifact(training.model_path).model
        model[-1].intercept_ += 1.0
        skops.io.dump(model, training.model_path)
        assert (
            TaxiPredictor.from_artifact(training.model_path).model_sha256
            != recorded_batch.model_sha256
        )
    else:
        value = (
            "0" * 64
            if changed == "dataset_sha256"
            else {**recorded_batch.selection, "random_state": training.random_state + 1}
        )
        monitoring.replay_manifest.write_text(
            recorded_batch.model_copy(update={changed: value}).model_dump_json()
        )
    with pytest.raises(ValueError, match="differ"):
        generate_report(training, monitoring)


@pytest.mark.integration
@pytest.mark.parametrize("change", ["prediction", "pickup", "dropoff", "distance"])
def test_report_rejects_modified_record_values(monitoring_run, recorded_batch, change):
    """Refuse report generation after stored input categories, distance or predictions change."""
    training, monitoring = monitoring_run
    statements = {
        "prediction": "UPDATE predictions SET prediction=prediction+1",
        "pickup": "UPDATE predictions SET pickup='0'||pickup",
        "dropoff": "UPDATE predictions SET dropoff='0'||dropoff",
        "distance": "UPDATE predictions SET distance=distance+1",
    }
    with sqlite3.connect(monitoring.predictions_db) as connection:
        connection.execute(statements[change])
    with pytest.raises(ValueError, match="content differs"):
        generate_report(training, monitoring)
