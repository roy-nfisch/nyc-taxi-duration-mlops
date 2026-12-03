# Taxi prediction API

The FastAPI service loads the saved skops pipeline once at startup and exposes
`POST /predict`. This is historical replay: `trip_distance` is the measured
trip distance after completion, not a pickup-time estimate. Training and MLflow
logging remain separate from serving.

## Prediction page

Open <http://localhost:8000/> after starting the API, or the Docker Compose stack
in the [monitoring guide](taxi-monitoring.md). Enter pickup/drop-off zone IDs and
measured distance in miles, then select **Predict duration**. The result is in
minutes. The example uses zones 42 and 43 and a distance of 2.5 miles.

The page calls the same `POST /predict` endpoint as curl. It uses the loaded
model and existing metrics/recording; it does not train or load another model.
Input checks, API errors and a 15-second request timeout appear in the page.
The page displays positive estimates rounded to two decimal places. It shows
the API error message when the model cannot produce a positive duration.

Static HTML, CSS and JavaScript live under `src/fastapi/static/`; `ui.py` handles
page delivery. No additional frontend framework, CDN or service is required.
Swagger remains available at <http://localhost:8000/docs>.

## Run locally

Use the locked environment and an existing trained model. Set these non-secret
settings in your ignored `.env`; `.env.example` documents the supported keys:

```ini
TAXI_MODEL_PATH=models/taxi-duration.skops
TAXI_API_HOST=127.0.0.1
TAXI_API_PORT=8000
```

```sh
uv run --locked python -m src.fastapi --env-file .env
```

Process variables override literal dotenv values. Relative paths use the process
working directory, so run from the project root. Importing the API module does
not load settings or model files. Missing, corrupt or incompatible model files
prevent startup. Compatible artifacts contain exactly the taxi vectorizer and
single-output regressor, with matching feature width and positive integer zone
categories such as `42`, rather than float strings such as `42.0`. The launcher accepts `--env-file`; it never trains or downloads
a model. Restart the service to load a different artifact.

`GET /health` reports readiness after startup. Open <http://127.0.0.1:8000/docs>
for the request/response schema, or make a request:

```sh
curl --fail --silent --show-error \
  -H 'Content-Type: application/json' \
  --data '{"PULocationID":42,"DOLocationID":43,"trip_distance":2.5}' \
  http://127.0.0.1:8000/predict
```

The response contains `predicted_duration_minutes`, a numeric estimate in minutes.
Pickup/drop-off zone IDs must be positive JSON integers; distance must be a
positive finite JSON number in miles. Strings, booleans, missing fields and
unknown fields return HTTP 422. IDs become strings before calling the fitted
vectorizer, matching the training representation.

The endpoint returns a positive estimate unchanged. The model can extrapolate
when a trip falls outside its training data. For estimates of zero or less,
the endpoint returns HTTP 422 with a distinct error code and records the
request in HTTP metrics without adding a prediction record.

```json
{"detail":{"code":"nonpositive_duration","message":"The model could not estimate a positive duration for this trip."}}
```

Prediction failures or non-finite model outputs return a generic HTTP 500 JSON
error; internal details remain in server logs.

## Hosting the UI and API

The existing FastAPI application can be hosted as one Docker web service.
For example, [Render web services](https://render.com/docs/web-services) accept a
Dockerfile or a prebuilt image. Select the hosting account and service before
provisioning infrastructure; no Streamlit service is needed for this UI.

The current image contains application code, not the trained model. A hosted
service must supply the reviewed skops artifact through a mounted artifact path
or a separately prepared deployment image, then set `TAXI_MODEL_PATH` to it.
Do not commit the generated model or `.env` just to make cloud deployment work.
Prediction serving does not require the training dataset.

Set `TAXI_API_HOST=0.0.0.0` and `TAXI_API_PORT` to the host's listening port. If
the host assigns `PORT`, configure the same value for `TAXI_API_PORT`; the launcher
does not read `PORT` automatically. Use `/health` as the health-check path and
let the hosting service terminate HTTPS. Set `TAXI_PREDICTIONS_DB` to a writable,
persistent location when recording is enabled, or leave it blank to disable
recording. The Compose environment defaults are not loaded by a standalone
hosted container, so configure these settings on the service explicitly.

The Prometheus/Grafana/report stack is a separate deployment concern. A hosted
prediction UI alone does not establish that the full monitoring stack is hosted.

## Verify and test

```sh
uv run --locked pytest tests/serving
uv run --locked pytest -m unit
uv run --locked pytest -m integration
uv run --locked pytest tests/serving -m security
# All security checks, including the Git/OpenShell helpers:
uv run --locked pytest -m security
```

The UI checks serve packaged assets from an independent working directory and
reject file traversal. A small Node DOM harness runs the shipped JavaScript to
check request values, busy state, validation and error feedback. The monitoring
suite also runs that script against the real HTTP API and verifies saved-model
parity, metrics and SQLite recording. Install Node to run these checks; pytest
reports the JavaScript checks as skipped when Node is unavailable. These checks
do not replace a real-browser layout/accessibility check on the host.

Tests carry explicit pytest unit/integration annotations. The serving `security`
selection covers internal-error information disclosure and rejection of an
otherwise compatible saved pipeline containing an untrusted serialized type.
Both are also integration tests. Input validation, non-finite values, corrupt
files and feature compatibility remain ordinary unit/integration checks.
Tests also verify literal configuration precedence, validation, model reload
parity, startup failures, one-time loading, request rejection and generic
prediction errors. A real HTTP
rehearsal must additionally compare a held-out taxi request with the saved
pipeline's direct prediction; record that evidence before completing serving.
For Prometheus metrics, bounded prediction recording and Evidently reports, see
the [monitoring guide](taxi-monitoring.md).


## Code organization

```text
src/
├── fastapi/
│   ├── __init__.py     # FastAPI package boundary
│   ├── __main__.py     # python -m src.fastapi launcher
│   ├── app.py          # Routes, application factory and lifespan
│   ├── schemas.py      # Pydantic HTTP request/response contracts
│   ├── ui.py           # Prediction page and packaged asset delivery
│   └── static/         # Prediction HTML, CSS and JavaScript
├── monitoring/
│   ├── __init__.py     # No eager reporting imports
│   ├── cli.py          # replay/report command-line boundary
│   ├── metrics.py      # Prometheus registry and HTTP instrumentation
│   ├── store.py        # Bounded SQLite prediction recording
│   ├── data.py         # Replay cohort identity and validation
│   ├── replay.py       # Historical replay workflow
│   └── reporting.py    # Evidently report workflow
├── predictor.py        # Shared model loading and inference
├── config.py           # Settings and coherent environment snapshots
├── features.py         # Shared feature contract
├── preprocess.py       # Reviewed training-data preparation
├── train.py            # Training orchestration and CLI
├── tracking.py         # MLflow persistence
└── check_training.py   # Data, run and saved-model verification

tests/
├── serving/
│   ├── test_api.py      # HTTP, lifecycle and security checks
│   ├── test_serving.py  # Settings, schemas and predictor checks
│   ├── test_ui.py       # Page delivery and JavaScript request/error checks
│   └── ui_harness.cjs   # Minimal DOM/network boundary for the shipped script
├── monitoring/         # Metrics, recording, replay and report checks
├── training/           # Training and tracking checks
├── ci/                 # Workflow and orchestration checks
├── security/           # Git/OpenShell security checks
└── test_features.py    # Shared feature-contract checks
```

Settings load only at entry points. The API depends on the `Predictor` protocol;
`TaxiPredictor` owns the fitted model. Training, serving, tracking and verification
share the feature schema without changing the reviewed training baseline.
