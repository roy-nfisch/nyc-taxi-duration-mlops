"""Pydantic request and response contracts for taxi duration inference."""

from pydantic import BaseModel, ConfigDict, Field

from src.features import encode_trip


class PredictionRequest(BaseModel):
    """One completed trip: positive zone IDs and measured distance in miles."""

    model_config = ConfigDict(extra='forbid', strict=True)
    PULocationID: int = Field(gt=0, description='Pickup zone ID')
    DOLocationID: int = Field(gt=0, description='Drop-off zone ID')
    trip_distance: float = Field(gt=0, allow_inf_nan=False, description='Measured distance in miles')

    def features(self) -> dict[str, str | float]:
        """Match the fitted vectorizer's categorical strings without refitting."""
        return encode_trip(self.PULocationID, self.DOLocationID, self.trip_distance)


class PredictionResponse(BaseModel):
    """Raw linear-regression estimate in minutes; values are never clipped."""

    predicted_duration_minutes: float = Field(allow_inf_nan=False)
