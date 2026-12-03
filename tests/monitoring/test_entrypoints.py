"""Protect documented commands and the lightweight API import boundary."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.integration
@pytest.mark.parametrize(
    "command",
    [
        ["src.fastapi"],
        ["src.monitoring.cli", "replay"],
        ["src.monitoring.cli", "report"],
    ],
)
def test_documented_cli_help_does_not_require_runtime_settings(command, tmp_path):
    """Show each documented command's help from an empty directory without runtime settings."""
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("TAXI_")
        and key not in ("MLFLOW_TRACKING_URI", "MLFLOW_EXPERIMENT_NAME")
    }
    environment["PYTHONPATH"] = str(ROOT)
    result = subprocess.run(
        [sys.executable, "-m", *command, "--help"],
        cwd=tmp_path,
        env=environment,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert "--env-file" in result.stdout


@pytest.mark.integration
def test_api_and_monitoring_cli_imports_do_not_load_report_dependencies():
    """Import the HTTP application and monitoring CLI without loading Evidently dependencies."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sys; import src.fastapi.app; import src.monitoring.cli; assert 'evidently' not in sys.modules",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
