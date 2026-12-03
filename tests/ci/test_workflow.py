"""Check GitHub context scope and execute the workflow's path initialization."""

import os
import re
import subprocess
from pathlib import Path

import pytest
import yaml

WORKFLOW = Path(__file__).resolve().parents[2] / ".github/workflows/taxi-training.yaml"


def workflow_jobs():
    """Use BaseLoader so the GitHub 'on' key is not parsed as a YAML 1.1 boolean."""
    return yaml.load(WORKFLOW.read_text(), Loader=yaml.BaseLoader)["jobs"]


@pytest.mark.integration
def test_job_environment_does_not_reference_runner_temp():
    """Keep runner.temp expressions out of the workflow's job-level environment."""
    # Protect the reported regression without attempting a full expression validator.
    for job in workflow_jobs().values():
        for value in job.get("env", {}).values():
            assert re.search(r"\$\{\{\s*runner\s*\.\s*temp\b", value) is None


@pytest.mark.integration
def test_runtime_paths_initialize_before_use_and_handle_spaces(tmp_path):
    """Initialize absolute runtime paths before use and preserve paths containing spaces."""
    job = workflow_jobs()["train"]
    metadata = WORKFLOW.parents[2] / job["env"]["TAXI_DVC_FILE"]
    assert metadata.is_file()
    steps = job["steps"]
    setup_index, setup = next(
        (index, step)
        for index, step in enumerate(steps)
        if step.get("id") == "runtime-paths"
    )
    first_use = next(
        index for index, step in enumerate(steps) if "$TAXI_" in step.get("run", "")
    )
    assert setup_index < first_use
    runner_temp = tmp_path / "runner temp with spaces"
    runner_temp.mkdir()
    environment_file = tmp_path / "github env"
    subprocess.run(
        ["bash", "-euo", "pipefail", "-c", setup["run"]],
        check=True,
        env={
            **os.environ,
            "RUNNER_TEMP": str(runner_temp),
            "GITHUB_ENV": str(environment_file),
        },
    )
    paths = dict(
        line.split("=", 1) for line in environment_file.read_text().splitlines()
    )
    output = Path(paths["TAXI_CI_OUTPUT_DIR"])
    assert output == runner_temp / "taxi-training"
    assert Path(paths["TAXI_MODEL_PATH"]).parent == output
    assert (
        Path(paths["TAXI_DATA_PATH"])
        == runner_temp / "taxi-input/green_tripdata_2024-01.parquet"
    )
    assert all(Path(value).is_absolute() for value in paths.values())
