"""Check explicit configuration injection and the runtime precedence contract."""

import os
import sys
from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from src.config import TrainingSettings
from src.train import main

PATHS = {"data_path": Path("input.parquet"), "model_path": Path("output.skops")}
ENV_PATHS = {"TAXI_DATA_PATH": "input.parquet", "TAXI_MODEL_PATH": "output.skops"}


@pytest.mark.integration
def test_configuration_precedence_and_no_environment_mutation(tmp_path, monkeypatch):
    """Apply CLI, explicit environment and dotenv precedence without mutating input mappings."""
    env_file = tmp_path / ".env"
    env_file.write_text(
        "TAXI_TEST_SIZE=0.25\n"
        "TAXI_RANDOM_STATE=11\n"
        "TAXI_DISTANCE_MAX=50\n"
        "TAXI_DATA_PATH=data/from-file.parquet\n"
        "TAXI_MODEL_PATH=models/from-file.skops\n"
        "MLFLOW_EXPERIMENT_NAME=from-file\n"
    )
    monkeypatch.setenv("TAXI_DISTANCE_MAX", "99")
    before = dict(os.environ)
    injected_environment = {"TAXI_RANDOM_STATE": "12", "TAXI_TEST_SIZE": "0.3"}
    settings = TrainingSettings.from_environment(
        env_file=env_file,
        environ=injected_environment,
        overrides={"test_size": 0.4, "experiment_name": None},
    )
    assert settings.test_size == 0.4
    assert settings.random_state == 12
    assert settings.distance_max == 50
    assert settings.data_path == Path("data/from-file.parquet")
    assert settings.experiment_name == "from-file"
    assert dict(os.environ) == before
    assert injected_environment == {"TAXI_RANDOM_STATE": "12", "TAXI_TEST_SIZE": "0.3"}


@pytest.mark.integration
def test_missing_env_file_allows_paths_from_environment(tmp_path):
    """Load configured paths even when the optional dotenv file is absent."""
    settings = TrainingSettings.from_environment(
        env_file=tmp_path / "missing.env", environ=ENV_PATHS
    )
    assert settings == TrainingSettings(**PATHS)


@pytest.mark.unit
@pytest.mark.parametrize(
    ("environment", "missing"),
    [
        ({}, ("TAXI_DATA_PATH", "TAXI_MODEL_PATH")),
        ({"TAXI_DATA_PATH": "input.parquet"}, ("TAXI_MODEL_PATH",)),
        ({"TAXI_MODEL_PATH": "output.skops"}, ("TAXI_DATA_PATH",)),
    ],
)
def test_unconfigured_paths_report_missing_variables(environment, missing):
    """Identify every required path setting missing from configuration."""
    with pytest.raises(ValueError) as error:
        TrainingSettings.from_environment(env_file=None, environ=environment)
    assert all(name in str(error.value) for name in missing)


@pytest.mark.unit
def test_explicit_paths_keep_the_notebook_model_defaults():
    """Preserve reviewed notebook defaults when callers supply only required paths."""
    settings = TrainingSettings.from_environment(env_file=None, environ=ENV_PATHS)
    assert settings.test_size == 0.2
    assert settings.random_state == 42
    assert settings.duration_min == 1
    assert settings.duration_max == 60
    assert settings.distance_min == 0.1
    assert settings.distance_max == 100
    assert settings.tracking_uri is None


@pytest.mark.integration
def test_blank_tracking_uri_disables_tracking_and_bare_keys_are_ignored(tmp_path):
    """Disable tracking with an empty URI and ignore dotenv keys without values."""
    env_file = tmp_path / ".env"
    env_file.write_text("MLFLOW_TRACKING_URI=\nTAXI_RANDOM_STATE\n")
    settings = TrainingSettings.from_environment(env_file=env_file, environ=ENV_PATHS)
    assert settings.tracking_uri is None
    assert settings.random_state == 42


@pytest.mark.integration
def test_dotenv_values_are_literal_and_paths_remain_relative(tmp_path, monkeypatch):
    """Preserve literal dotenv strings and relative paths without ambient interpolation."""
    monkeypatch.setenv("PRIVATE_ROOT", "/ambient-location")
    env_file = tmp_path / ".env"
    env_file.write_text('TAXI_DATA_PATH="${PRIVATE_ROOT}/trips.parquet"\n')
    settings = TrainingSettings.from_environment(
        env_file=env_file,
        environ={"TAXI_MODEL_PATH": "models/relative.skops"},
    )
    assert settings.data_path == Path("${PRIVATE_ROOT}/trips.parquet")
    assert settings.model_path == Path("models/relative.skops")


@pytest.mark.unit
def test_paths_accept_path_or_string_inputs_and_settings_are_immutable(tmp_path):
    """Normalize string/path inputs while preventing settings mutation."""
    data_path = tmp_path / "trips.parquet"
    settings = TrainingSettings(
        data_path=str(data_path), model_path=tmp_path / "model.skops"
    )
    assert settings.data_path == data_path
    assert isinstance(settings.model_path, Path)
    with pytest.raises(FrozenInstanceError):
        settings.random_state = 7


@pytest.mark.unit
@pytest.mark.parametrize(
    "overrides",
    [
        {"test_size": 0},
        {"test_size": 1},
        {"test_size": float("nan")},
        {"duration_min": -1},
        {"duration_min": 61},
        {"duration_max": float("inf")},
        {"distance_min": -1},
        {"distance_min": 101},
        {"distance_max": float("nan")},
        {"test_size": True},
        {"random_state": True},
        {"random_state": 0.5},
        {"random_state": -1},
        {"random_state": 2**32},
        {"experiment_name": " "},
        {"tracking_uri": 123},
    ],
)
def test_invalid_settings_are_rejected(overrides):
    """Reject invalid training filters, split settings and tracking configuration."""
    with pytest.raises(ValueError):
        TrainingSettings(**PATHS, **overrides)


@pytest.mark.unit
def test_output_cannot_resolve_to_the_dataset(tmp_path):
    """Reject a model output that resolves to the training dataset."""
    data_path = tmp_path / "trips.parquet"
    with pytest.raises(ValueError, match="different path"):
        TrainingSettings(
            data_path=data_path, model_path=tmp_path / "." / "trips.parquet"
        )


@pytest.mark.unit
def test_invalid_environment_conversion_reports_the_setting_name():
    """Name the setting whose environment value cannot be converted."""
    with pytest.raises(ValueError, match="TAXI_RANDOM_STATE"):
        TrainingSettings.from_environment(
            env_file=None,
            environ={**ENV_PATHS, "TAXI_RANDOM_STATE": "not-an-int"},
        )


@pytest.mark.unit
@pytest.mark.security
def test_tracking_uri_is_not_exposed_in_settings_repr():
    """Keep tracking-server credentials and addresses out of the settings representation."""
    settings = TrainingSettings(
        **PATHS, tracking_uri="https://user:secret@example.invalid"
    )
    assert "secret" not in repr(settings)
    assert "example.invalid" not in repr(settings)


@pytest.mark.unit
def test_valid_cli_override_supersedes_invalid_environment_value():
    """Let valid explicit CLI overrides replace invalid lower-precedence environment values."""
    settings = TrainingSettings.from_environment(
        env_file=None,
        environ={**ENV_PATHS, "TAXI_TEST_SIZE": "bad", "TAXI_DATA_PATH": ""},
        overrides={"test_size": 0.3, "data_path": Path("other.parquet")},
    )
    assert settings.test_size == 0.3
    assert settings.data_path == Path("other.parquet")


@pytest.mark.unit
@pytest.mark.parametrize("name", ["data_path", "model_path"])
def test_blank_direct_paths_are_rejected(name):
    """Reject blank paths supplied directly to training settings."""
    with pytest.raises(ValueError, match=name):
        TrainingSettings(**{**PATHS, name: " "})


@pytest.mark.unit
@pytest.mark.parametrize("name", ["TAXI_DATA_PATH", "TAXI_MODEL_PATH"])
def test_blank_environment_paths_are_rejected(name):
    """Reject blank required paths supplied through environment configuration."""
    with pytest.raises(ValueError, match=name):
        TrainingSettings.from_environment(
            env_file=None, environ={**ENV_PATHS, name: ""}
        )


@pytest.mark.integration
@pytest.mark.parametrize(
    ("data_path", "model_path", "field"),
    [
        ("", "output.skops", "data_path"),
        ("input.parquet", "", "model_path"),
    ],
)
def test_cli_rejects_empty_path_arguments(
    tmp_path, monkeypatch, capsys, data_path, model_path, field
):
    """Exit with a configuration error when a CLI path argument is empty."""
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "train",
            "--env-file",
            str(tmp_path / "missing.env"),
            "--data-path",
            data_path,
            "--model-path",
            model_path,
        ],
    )
    for key in os.environ.copy():
        if key.startswith(("TAXI_", "MLFLOW_")):
            monkeypatch.delenv(key)
    with pytest.raises(SystemExit) as error:
        main()
    assert error.value.code == 2
    assert field in capsys.readouterr().err
