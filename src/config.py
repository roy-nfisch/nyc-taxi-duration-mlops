"""Load training configuration at the application boundary.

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


BASELINE_TEST_SIZE = 0.2
BASELINE_RANDOM_STATE = 42
DEFAULT_EXPERIMENT_NAME = "taxi-duration-training"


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
        values = {}
        if env_file is not None:
            values.update({key: value for key, value in dotenv_values(env_file, interpolate=False).items()
                           if value is not None})
        values.update(os.environ if environ is None else environ)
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
