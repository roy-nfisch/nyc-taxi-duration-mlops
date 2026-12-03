"""Verify replay failures preserve existing completion evidence and inputs."""

from unittest.mock import patch

import pytest

from src.monitoring.replay import replay


@pytest.mark.integration
def test_failed_http_batch_does_not_replace_previous_manifest(monitoring_run):
    """Preserve the previous completed manifest when the API rejects a replay request."""
    training, monitoring = monitoring_run
    monitoring.replay_manifest.write_text("previous successful batch")
    with patch("src.monitoring.replay.requests.Session.post") as post:
        post.return_value.status_code = 500
        with pytest.raises(RuntimeError, match="HTTP 500"):
            replay(training, monitoring)
    assert monitoring.replay_manifest.read_text() == "previous successful batch"


@pytest.mark.integration
@pytest.mark.parametrize("collision", ["model", "data", "database", "symlink"])
def test_output_collision_fails_before_network_and_preserves_input(
    monitoring_run, collision
):
    """Reject colliding output paths before HTTP traffic and preserve original input bytes."""
    training, monitoring = monitoring_run
    target = {
        "model": training.model_path,
        "data": training.data_path,
        "database": monitoring.predictions_db,
        "symlink": training.model_path,
    }[collision]
    if collision == "database":
        target.write_bytes(b"original database")
    original = target.read_bytes()
    output = target
    if collision == "symlink":
        output = target.parent / "alias.json"
        output.symlink_to(target)
    monitoring = monitoring.model_copy(update={"replay_manifest": output})
    with patch("src.monitoring.replay.requests.Session.post") as post:
        with pytest.raises(ValueError, match="outputs"):
            replay(training, monitoring)
        post.assert_not_called()
    assert target.read_bytes() == original


@pytest.mark.integration
def test_prediction_parity_failure_preserves_previous_manifest(monitoring_run):
    """Reject predictions that differ from the saved model without publishing new completion evidence."""
    training, monitoring = monitoring_run
    monitoring.replay_manifest.write_text("previous successful batch")
    with patch("src.monitoring.replay.requests.Session.post") as post:
        post.return_value.status_code = 200
        post.return_value.json.return_value = {"predicted_duration_minutes": -9999.0}
        with pytest.raises(ValueError, match="differs"):
            replay(training, monitoring)
    assert monitoring.replay_manifest.read_text() == "previous successful batch"
