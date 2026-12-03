"""Verify prediction page delivery and its request, error and disclosure boundaries."""

import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import Mock

import pytest
from fastapi.testclient import TestClient

from src.fastapi.app import create_app

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
def test_prediction_page_and_assets_work_outside_project_directory(
    monkeypatch, tmp_path
):
    """Serve the form and packaged assets independently of the server's working directory."""
    monkeypatch.chdir(tmp_path)
    predictor = Mock()
    with TestClient(create_app(predictor=predictor)) as http:
        page = http.get("/")
        assert page.status_code == 200
        assert page.headers["content-type"].startswith("text/html")
        assert 'id="prediction-form"' in page.text
        assert "Historical replay" in page.text
        assert (
            '<select id="pickup" name="PULocationID" data-default-zone="42"'
            in page.text
        )
        assert (
            '<select id="dropoff" name="DOLocationID" data-default-zone="43"'
            in page.text
        )
        assert '<option value="42">Central Harlem North (42)</option>' in page.text
        assert '<option value="43">Central Park (43)</option>' in page.text
        airports = page.text.split('<optgroup label="Airports">', 1)[1].split(
            "</optgroup>", 1
        )[0]
        assert (
            '<option value="1" data-dropoff-only>Newark Airport (1)</option>'
            in airports
        )
        assert (
            '<option value="264" disabled>Unknown location (264)</option>' in page.text
        )
        assert '<option value="265" disabled>Outside NYC (265)</option>' in page.text
        for asset, content_type in [
            ("prediction.js", "javascript"),
            ("prediction.css", "text/css"),
        ]:
            response = http.get("/ui/" + asset)
            assert response.status_code == 200
            assert content_type in response.headers["content-type"]
        assert "/" not in http.get("/openapi.json").json()["paths"]
    predictor.predict.assert_not_called()


@pytest.mark.integration
@pytest.mark.security
def test_ui_does_not_expose_files_outside_packaged_assets(tmp_path):
    """Reject arbitrary file access and restrict the page to same-origin resources."""
    canary = tmp_path / "private.env"
    canary.write_text("PRIVATE_CANARY")
    with TestClient(create_app(predictor=Mock())) as http:
        page = http.get("/")
        assert "default-src 'self'" in page.headers["content-security-policy"]
        assert "frame-ancestors 'none'" in page.headers["content-security-policy"]
        assert page.headers["x-content-type-options"] == "nosniff"
        for path in (
            "/ui/%2e%2e/app.py",
            "/ui/%2e%2e/%2e%2e/%2e%2e/.env",
            "/ui/" + str(canary),
        ):
            response = http.get(path)
            assert response.status_code == 404
            assert "PRIVATE_CANARY" not in response.text


@pytest.mark.integration
@pytest.mark.parametrize(
    "mode",
    [
        "success",
        "changed-zones",
        "invalid",
        "server-error",
        "network",
        "malformed",
        "negative",
        "zero",
        "nonpositive-duration",
        "invalid-trip-response",
    ],
)
def test_prediction_form_request_and_feedback(mode):
    """Exercise the shipped JavaScript with a DOM harness and an observable network boundary."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("Node is needed for the JavaScript boundary harness.")
    result = subprocess.run(
        [node, "tests/serving/ui_harness.cjs", mode],
        cwd=ROOT,
        text=True,
        capture_output=True,
        timeout=10,
        check=True,
    )
    output = json.loads(result.stdout)
    assert output["disabled"] is False
    if mode == "invalid":
        assert output["calls"] == []
    else:
        pickup, dropoff = (74, 75) if mode == "changed-zones" else (42, 43)
        assert output["calls"] == [
            {
                "url": "./predict",
                "method": "POST",
                "headers": {"Content-Type": "application/json"},
                "busy": True,
                "trip": {
                    "PULocationID": pickup,
                    "DOLocationID": dropoff,
                    "trip_distance": 2.5,
                },
            }
        ]
    if mode in {"success", "changed-zones"}:
        assert output["prediction"] == "12.5"
        assert output["errorHidden"] is True
    else:
        assert output["prediction"] == "—"
        assert output["errorHidden"] is False
        expected_errors = {
            "invalid": "Enter positive whole-number zone IDs and a positive distance.",
            "server-error": "Prediction is unavailable. Please try again later.",
            "network": "Cannot reach the prediction service. Check the connection and try again.",
            "malformed": "The API returned an invalid prediction.",
            "negative": "The API returned an invalid prediction.",
            "zero": "The API returned an invalid prediction.",
            "nonpositive-duration": "The model could not estimate a positive duration for this trip.",
            "invalid-trip-response": "The API rejected these trip details. Check the values and try again.",
        }
        assert output["error"] == expected_errors[mode]
        assert "PRIVATE_CANARY" not in output["error"]
