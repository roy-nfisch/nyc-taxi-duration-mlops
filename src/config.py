"""Load validated training, serving and monitoring settings at application boundaries.

CLI overrides take precedence over process environment values, followed by an
optional .env file. Data and model paths are required. Model settings retain
the notebook defaults. Library callers can construct TrainingSettings directly
and pass dependencies explicitly.
"""

from dataclasses import dataclass, field
import math
import os
from pathlib import Path
from typing import Mapping

from dotenv import dotenv_values
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, field_validator, model_validator


BASELINE_TEST_SIZE = 0.2
BASELINE_RANDOM_STATE = 42
DEFAULT_EXPERIMENT_NAME = "taxi-duration-training"


def load_environment(
    env_file: Path | None = Path('.env'), environ: Mapping[str, str] | None = None,
) -> dict[str, str]:
    """Merge literal dotenv values with process variables without mutating either.

    Callers retain responsibility for selecting and validating their own settings.
    An explicit mapping replaces the process environment for deterministic tests.
    Keys without a dotenv value are omitted, while explicit empty strings remain.
    """
    values = {} if env_file is None else {
        key: value for key, value in dotenv_values(env_file, interpolate=False).items()
        if value is not None
    }
    values.update(os.environ if environ is None else environ)
    return values


def _validate_finite(name: str, value: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError(f"{name} must be a finite number.")


@dataclass(frozen=True, kw_only=True)
class PreprocessingSettings:
    """Inclusive bounds for duration in minutes and distance in miles."""

    duration_min: float = 1
    duration_max: float = 60
    distance_min: float = 0.1
    distance_max: float = 100

    def __post_init__(self) -> None:
        for name in ("duration_min", "duration_max", "distance_min", "distance_max"):
            _validate_finite(name, getattr(self, name))
        if not 0 <= self.duration_min <= self.duration_max:
            raise ValueError("Duration bounds must be nonnegative and ordered.")
        if not 0 <= self.distance_min <= self.distance_max:
            raise ValueError("Distance bounds must be nonnegative and ordered.")


@dataclass(frozen=True)
class TrainingSettings(PreprocessingSettings):
    """Inputs for one training run. Paths are relative to the working directory.

    Omitting the tracking URI disables tracking. The URI is excluded from repr
    because it may contain credentials.
    """

    data_path: Path
    model_path: Path
    test_size: float = BASELINE_TEST_SIZE
    random_state: int = BASELINE_RANDOM_STATE
    tracking_uri: str | None = field(default=None, repr=False)
    experiment_name: str = DEFAULT_EXPERIMENT_NAME

    def __post_init__(self) -> None:
        super().__post_init__()
        for name in ("data_path", "model_path"):
            value = getattr(self, name)
            if isinstance(value, str) and not value.strip():
                raise ValueError(f"{name} must contain a path.")
            object.__setattr__(self, name, Path(value))
        if self.data_path.resolve() == self.model_path.resolve():
            raise ValueError("The model output must use a different path from the input data.")
        _validate_finite("test_size", self.test_size)
        if not 0 < self.test_size < 1:
            raise ValueError("test_size must be greater than zero and less than one.")
        if isinstance(self.random_state, bool) or not isinstance(self.random_state, int):
            raise ValueError("random_state must be an integer.")
        if not 0 <= self.random_state <= 2**32 - 1:
            raise ValueError("random_state must be between zero and 2**32 - 1.")
        if self.tracking_uri is not None:
            if not isinstance(self.tracking_uri, str):
                raise ValueError("tracking_uri must be a string or None.")
            object.__setattr__(self, "tracking_uri", self.tracking_uri.strip() or None)
        if not isinstance(self.experiment_name, str) or not self.experiment_name.strip():
            raise ValueError("experiment_name must contain a name.")

    @classmethod
    def from_environment(
        cls,
        env_file: Path | None = Path(".env"),
        environ: Mapping[str, str] | None = None,
        overrides: Mapping[str, object] | None = None,
    ) -> "TrainingSettings":
        """Build settings without modifying the process environment.

        Pass an explicit environment mapping for tests or embedding. .env
        values are literal strings, so loading does not expand variables from
        the ambient process. Omitted CLI values represented by None leave the
        environment/file value intact. An empty MLFLOW_TRACKING_URI disables
        tracking. Invalid settings raise ValueError before any training I/O.
        """
        values = load_environment(env_file, environ)
        fields = {
            "data_path": ("TAXI_DATA_PATH", Path),
            "model_path": ("TAXI_MODEL_PATH", Path),
            "test_size": ("TAXI_TEST_SIZE", float),
            "random_state": ("TAXI_RANDOM_STATE", int),
            "duration_min": ("TAXI_DURATION_MIN", float),
            "duration_max": ("TAXI_DURATION_MAX", float),
            "distance_min": ("TAXI_DISTANCE_MIN", float),
            "distance_max": ("TAXI_DISTANCE_MAX", float),
            "tracking_uri": ("MLFLOW_TRACKING_URI", str),
            "experiment_name": ("MLFLOW_EXPERIMENT_NAME", str),
        }
        settings = {}
        supplied_overrides = {key: value for key, value in (overrides or {}).items() if value is not None}
        for name, (environment_name, converter) in fields.items():
            if name in supplied_overrides:
                continue
            if environment_name in values:
                try:
                    value = values[environment_name]
                    if name in ("data_path", "model_path") and not value.strip():
                        raise ValueError("An input or output path cannot be blank.")
                    settings[name] = converter(value)
                except (TypeError, ValueError):
                    raise ValueError(f"{environment_name} has an invalid value.") from None
        settings.update(supplied_overrides)
        missing = [fields[name][0] for name in ("data_path", "model_path") if name not in settings]
        if missing:
            raise ValueError(
                f"Missing required path settings: {', '.join(missing)}. "
                "Set them in the environment or .env, or supply the corresponding CLI options."
            )
        return cls(**settings)


class ServingSettings(BaseModel):
    """Required deployment settings, injected once at API startup.

    Paths are relative to the process working directory. Process variables
    override literal dotenv values; loading never mutates the environment.
    Host and port configure the module launcher, not inference behavior.
    """

    model_config = ConfigDict(frozen=True, extra='forbid')
    model_path: Path
    host: str
    port: int = Field(strict=True, ge=1, le=65535)
    predictions_db: Path | None = None
    prediction_retention_rows: int | None = Field(default=None, ge=5, strict=True)

    @model_validator(mode='after')
    def require_recording_capacity(self):
        """Reject storage/model collisions and recording without a row bound."""
        if self.predictions_db is not None and self.predictions_db.resolve() == self.model_path.resolve():
            raise ValueError('Prediction storage must differ from the model artifact.')
        if self.predictions_db is not None and self.prediction_retention_rows is None:
            raise ValueError('Prediction recording requires TAXI_PREDICTION_RETENTION_ROWS.')
        return self

    @field_validator('model_path', 'host', mode='before')
    @classmethod
    def reject_blank(cls, value):
        """Prevent a blank model path from becoming the current directory."""
        if isinstance(value, str):
            value = value.strip()
            if not value:
                raise ValueError('A nonblank path or host is required.')
        return value

    @classmethod
    def from_environment(
        cls, env_file: Path | None = Path('.env'),
        environ: Mapping[str, str] | None = None,
    ) -> 'ServingSettings':
        """Load only API settings; unrelated training/MLflow keys are ignored."""
        values = load_environment(env_file, environ)
        names = {'model_path': 'TAXI_MODEL_PATH', 'host': 'TAXI_API_HOST', 'port': 'TAXI_API_PORT'}
        missing = [name for name in names.values() if values.get(name) is None]
        if missing:
            raise ValueError('Missing API settings: ' + ', '.join(missing))
        settings = {field: values[name] for field, name in names.items()}
        try:
            settings['port'] = int(settings['port'])
        except (ValueError, TypeError):
            raise ValueError('TAXI_API_PORT must be an integer.') from None
        if values.get('TAXI_PREDICTIONS_DB', '').strip():
            settings['predictions_db'] = values['TAXI_PREDICTIONS_DB']
            try:
                settings['prediction_retention_rows'] = int(values['TAXI_PREDICTION_RETENTION_ROWS'])
            except (KeyError, ValueError, TypeError):
                raise ValueError('TAXI_PREDICTION_RETENTION_ROWS must be an integer.') from None
        return cls(**settings)


class MonitoringSettings(BaseModel):
    """Explicit replay/report paths and limits; no environment reads in library code."""

    model_config = ConfigDict(frozen=True, extra='forbid')
    predictions_db: Path
    report_dir: Path
    replay_manifest: Path
    api_url: AnyHttpUrl
    replay_rows: int = Field(ge=5, le=10000)
    retention_rows: int = Field(ge=5)
    timeout_seconds: float = Field(gt=0, le=60, allow_inf_nan=False)

    @field_validator('predictions_db', 'report_dir', 'replay_manifest', mode='before')
    @classmethod
    def nonblank_paths(cls, value):
        if isinstance(value, str) and not value.strip():
            raise ValueError('Monitoring paths must not be blank.')
        return value

    @model_validator(mode='after')
    def validate_limits(self):
        """Keep replay within retention and require a credential-free API base URL."""
        if self.replay_rows > self.retention_rows:
            raise ValueError('Replay rows exceed prediction retention.')
        if self.api_url.username or self.api_url.password or self.api_url.query or self.api_url.fragment:
            raise ValueError('API URL must not contain credentials, query or fragment.')
        return self

    @classmethod
    def from_environment(
        cls, env_file: Path | None = Path('.env'),
        environ: Mapping[str, str] | None = None,
    ) -> 'MonitoringSettings':
        """Require monitoring paths and limits from literal dotenv/process values.

        An explicit mapping replaces process variables for embedding/tests.
        Pydantic validates numeric ranges before any network or filesystem I/O.
        """
        values = load_environment(env_file, environ)
        names = {
            'predictions_db': 'TAXI_PREDICTIONS_DB',
            'report_dir': 'TAXI_REPORT_DIR',
            'replay_manifest': 'TAXI_REPLAY_MANIFEST',
            'api_url': 'TAXI_REPLAY_URL',
            'replay_rows': 'TAXI_REPLAY_ROWS',
            'retention_rows': 'TAXI_PREDICTION_RETENTION_ROWS',
            'timeout_seconds': 'TAXI_REPLAY_TIMEOUT_SECONDS',
        }
        missing = [key for key in names.values() if key not in values]
        if missing:
            raise ValueError('Missing monitoring settings: ' + ', '.join(missing))
        return cls(**{name: values[key] for name, key in names.items()})


def load_replay_settings(
    env_file: Path | None = Path('.env'), environ: Mapping[str, str] | None = None,
) -> tuple[TrainingSettings, MonitoringSettings]:
    """Build replay/report settings from one literal environment snapshot.

    Read dotenv/process values once so both settings objects describe the same
    invocation even if the source changes during validation. An explicit mapping
    replaces the process environment. Construction never mutates its sources.
    """
    snapshot = load_environment(env_file, environ)
    return (
        TrainingSettings.from_environment(env_file=None, environ=snapshot),
        MonitoringSettings.from_environment(env_file=None, environ=snapshot),
    )
