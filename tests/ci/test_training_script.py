"""Exercise metadata-path injection through the shell without network services."""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts/run-taxi-training.sh"


def training_environment(tmp_path):
    """Provide explicit scratch paths and harmless CI settings for subprocesses."""
    return {
        **os.environ,
        "TAXI_CI_OUTPUT_DIR": str(tmp_path / "output"),
        "TAXI_DATA_PATH": str(tmp_path / "trips.parquet"),
        "TAXI_MODEL_PATH": str(tmp_path / "output/model.skops"),
        "MLFLOW_PORT": "5040",
        "MLFLOW_EXPERIMENT_NAME": "script-test",
    }


@pytest.mark.integration
@pytest.mark.parametrize("metadata", [None, ""])
def test_script_requires_metadata_path_before_creating_output(tmp_path, metadata):
    """Reject missing DVC metadata configuration before creating training outputs."""
    env = training_environment(tmp_path)
    env.pop("TAXI_DVC_FILE", None)
    if metadata is not None:
        env["TAXI_DVC_FILE"] = metadata
    result = subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode != 0
    assert "TAXI_DVC_FILE" in result.stderr
    assert not Path(env["TAXI_CI_OUTPUT_DIR"]).exists()


@pytest.mark.integration
def test_script_passes_injected_metadata_path_to_both_checks(tmp_path):
    """Pass the configured DVC file to both dataset and completed-run verification."""
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    log = tmp_path / "calls.jsonl"
    metadata = tmp_path / "custom metadata" / "different-version.dvc"
    metadata.parent.mkdir()
    metadata.write_text("synthetic metadata")
    interpreter = fake_bin / "training-python"
    interpreter.write_text(
        f"#!{sys.executable}\n"
        "import sys, time\n"
        'if "-c" not in sys.argv:\n'
        "    time.sleep(60)\n"
    )
    uv = fake_bin / "uv"
    uv.write_text(
        f"#!{sys.executable}\n"
        "import json, os, sys\n"
        'with open(os.environ["CALL_LOG"], "a") as log:\n'
        '    log.write(json.dumps(sys.argv[1:]) + "\\n")\n'
        'if "-c" in sys.argv:\n'
        '    print(os.environ["FAKE_INTERPRETER"])\n'
        'elif "src.train" in sys.argv:\n'
        '    print("{}")\n'
    )
    curl = fake_bin / "curl"
    curl.write_text("#!/bin/sh\nexit 0\n")
    for executable in (interpreter, uv, curl):
        executable.chmod(0o755)
    env = {
        **training_environment(tmp_path),
        "PATH": str(fake_bin) + os.pathsep + os.environ["PATH"],
        "TAXI_DVC_FILE": str(metadata),
        "CALL_LOG": str(log),
        "FAKE_INTERPRETER": str(interpreter),
    }
    subprocess.run(
        ["bash", str(SCRIPT)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        check=True,
        timeout=15,
    )
    calls = [json.loads(line) for line in log.read_text().splitlines()]
    checks = [call for call in calls if "src.check_training" in call]
    assert len(checks) == 2
    assert "--data-only" in checks[0]
    assert "--retained-database" in checks[1]
    for check in checks:
        assert check[check.index("--dvc-file") + 1] == str(metadata)
