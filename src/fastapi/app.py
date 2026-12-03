"""Serve the trained taxi duration pipeline for historical replay.

Measured trip distance is observed after the trip, not available at pickup.
Launch with `uv run --locked python -m src.fastapi --env-file .env`.
"""

from contextlib import asynccontextmanager
import logging
import re
from uuid import UUID

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from src.fastapi.schemas import PredictionRequest, PredictionResponse
from src.fastapi.ui import router as ui_router, static_files
from src.config import ServingSettings
from src.predictor import Predictor, TaxiPredictor
from src.monitoring.metrics import ApiMetrics, MetricsMiddleware
from src.monitoring.store import PredictionStore

LOGGER = logging.getLogger(__name__)


def create_app(settings: ServingSettings | None = None, predictor: Predictor | None = None,
               recorder: PredictionStore | None = None) -> FastAPI:
    """Build an isolated app with one predictor loaded during lifespan startup.

    Inject settings and/or a predictor for embedding and tests. Default settings
    are loaded from .env at startup, never at module import. A missing or invalid
    model prevents startup. Recording is optional; when enabled it requires a
    model identity and writable storage at startup. Runtime write failures keep
    predictions available and increment a metric. Shutdown releases dependencies.
    """
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        configured = settings
        if predictor is not None:
            app.state.predictor = predictor
        else:
            configured = settings if settings is not None else ServingSettings.from_environment()
            app.state.predictor = TaxiPredictor.from_artifact(configured.model_path)
        store = recorder
        if store is None and configured is not None and configured.predictions_db is not None:
            store = PredictionStore(configured.predictions_db, configured.prediction_retention_rows)
        identity = getattr(app.state.predictor, 'model_sha256', None)
        if store is not None:
            if not isinstance(identity, str) or re.fullmatch('[a-f0-9]{64}', identity) is None:
                raise ValueError('Prediction recording requires an artifact-identified predictor.')
            store.initialize()
        app.state.recorder = store
        app.state.model_sha256 = identity
        try:
            yield
        finally:
            del app.state.predictor
            del app.state.recorder
            del app.state.model_sha256

    app = FastAPI(title='Taxi duration API', description=__doc__, lifespan=lifespan)

    app.include_router(ui_router)
    app.mount('/ui', static_files(), name='prediction-ui')

    metrics = ApiMetrics()
    app.state.metrics = metrics
    app.add_middleware(MetricsMiddleware, metrics=metrics)

    @app.get('/metrics', include_in_schema=False)
    def prometheus_metrics():
        """Expose this worker's request metrics for Prometheus scraping."""
        return Response(generate_latest(metrics.registry), headers={'Content-Type': CONTENT_TYPE_LATEST})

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
    def predict(trip: PredictionRequest, request: Request,
                batch_id: UUID | None = Header(default=None, alias='X-Replay-ID')) -> PredictionResponse:
        """Estimate duration; invalid trip inputs and nonpositive estimates return 422."""
        try:
            result = PredictionResponse(predicted_duration_minutes=request.app.state.predictor.predict(trip))
        except Exception:
            LOGGER.exception('Taxi prediction failed')
            raise HTTPException(status_code=500, detail='Prediction failed.') from None
        if result.predicted_duration_minutes <= 0:
            raise HTTPException(
                status_code=422,
                detail={
                    'code': 'nonpositive_duration',
                    'message': 'The model could not estimate a positive duration for this trip.',
                },
            )
        if request.app.state.recorder is not None:
            try:
                request.app.state.recorder.append(trip, result.predicted_duration_minutes,
                                                  request.app.state.model_sha256,
                                                  str(batch_id) if batch_id else None)
            except Exception:
                metrics.recording_failures.inc()
                LOGGER.exception('Prediction monitoring record failed')
        return result

    return app
