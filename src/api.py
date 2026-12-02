"""Serve the trained taxi duration pipeline for historical replay.

Measured trip distance is observed after the trip, not available at pickup.
Launch with `uv run --locked python -m src.api --env-file .env`.
"""

import argparse
from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
import uvicorn

from src.schemas import PredictionRequest, PredictionResponse
from src.config import ServingSettings
from src.predictor import Predictor, TaxiPredictor

LOGGER = logging.getLogger(__name__)


def create_app(settings: ServingSettings | None = None, predictor: Predictor | None = None) -> FastAPI:
    """Build an isolated app with one predictor loaded during lifespan startup.

    Inject settings and/or a predictor for embedding and tests. Default settings
    are loaded from .env at startup, never at module import. A missing or invalid
    model prevents startup. Shutdown releases the app's reference to its service.
    """
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if predictor is not None:
            app.state.predictor = predictor
        else:
            configured = settings if settings is not None else ServingSettings.from_environment()
            app.state.predictor = TaxiPredictor.from_artifact(configured.model_path)
        try:
            yield
        finally:
            del app.state.predictor

    app = FastAPI(title='Taxi duration API', description=__doc__, lifespan=lifespan)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, error: RequestValidationError):
        """Return JSON-safe validation details without echoing non-finite inputs."""
        details = [{'loc': list(item['loc']), 'msg': item['msg'], 'type': item['type']}
                   for item in error.errors()]
        return JSONResponse(status_code=422, content={'detail': details})

    @app.get('/health')
    def health(request: Request):
        """Report readiness only after the configured model has loaded."""
        if getattr(request.app.state, 'predictor', None) is None:
            raise HTTPException(status_code=503, detail='Model is not ready.')
        return {'status': 'ready'}

    @app.post('/predict', response_model=PredictionResponse)
    def predict(trip: PredictionRequest, request: Request) -> PredictionResponse:
        """Estimate duration for a completed trip; validation errors return 422."""
        try:
            return PredictionResponse(predicted_duration_minutes=request.app.state.predictor.predict(trip))
        except Exception:
            LOGGER.exception('Taxi prediction failed')
            raise HTTPException(status_code=500, detail='Prediction failed.') from None

    return app


def main() -> None:
    """Read deployment settings from dotenv/process variables and start Uvicorn."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path, default=Path('.env'), help='Literal dotenv settings file')
    args = parser.parse_args()
    try:
        settings = ServingSettings.from_environment(env_file=args.env_file)
    except ValueError as error:
        parser.error(str(error))
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port)


if __name__ == '__main__':
    main()
