# Taxi monitoring

The taxi API exposes Prometheus request metrics and records successful validated
inputs/predictions in a bounded SQLite store. Grafana displays service behavior;
Evidently compares the recorded predictions and inputs against reference data.
This is historical replay: measured trip distance is available after a trip.
Input drift, prediction drift and service health do not establish model accuracy.
Accuracy needs observed targets paired with predictions.

## Start and check in the browser

From the prepared project directory on your Mac, with Docker Desktop running:

```sh
docker compose up --build --remove-orphans --wait
```

Then open:

| Site | Address | Check |
|---|---|---|
| Prediction UI | <http://localhost:8000/> | Enter trip details and receive an estimate |
| API documentation | <http://localhost:8000/docs> | Prediction endpoint is available |
| Prometheus | <http://localhost:9090/targets> | `taxi-api` is UP |
| Grafana | <http://localhost:3000/d/taxi-monitoring> | Populated request counts, latency and error cards |
| Evidently | <http://localhost:8081> | Generated input/prediction quality and drift report |

Compose starts the API, Prometheus and Grafana, then prepares the demonstration automatically.
The bootstrap service sends a small warm-up batch, waits for actual Prometheus samples, sends
`TAXI_REPLAY_ROWS` requests and checks their predictions and stored records. It
waits for the counters to be scraped, requires zero recording failures and the provisioned Grafana dashboard, generates
Evidently HTML/JSON, and serves the HTML at the report site. Its health check
becomes ready only after those steps succeed. Rate panels therefore have samples
before and after the batch. The report uses only the completed main batch.

The cloned repository must contain the current source, the saved model at
`models/taxi-duration.skops` and the dataset at
`data/green_tripdata_2024-01.parquet` (or paths configured in `.env`). The bootstrap service
does not download data or retrain. `--remove-orphans` removes containers from
previous Compose service names, including the former `startup` and `demo` services.
The tracked `.env.example` supplies non-secret defaults; an optional `.env`
overrides them. Use plain, unquoted values in these Compose env files; raw mode
preserves dollar signs. A recent Docker Desktop/Compose with raw env-file support
is required. API/Prometheus/Grafana/report host ports default to
8000/9090/3000/8081. Use `TAXI_BOOTSTRAP_TIMEOUT_SECONDS` and
`TAXI_BOOTSTRAP_GRACE_PERIOD` to override the bootstrap wait and health-check
grace periods. Compose still accepts the previous `TAXI_STARTUP_*` names as
fallbacks. Images keep explicit stable version pins.

Generated prediction records and reports are shared through a Docker named
volume. The image prepares ownership for its non-root user, so no host directory
creation or UID/GID export is required. Models and data remain read-only mounts.
Grafana allows anonymous viewing on its loopback host port for this local demonstration.
Keep the stack local.

For a fresh automatic run, recreate the containers:

```sh
docker compose up --build --force-recreate --remove-orphans --wait
```

Stop while preserving generated data:

```sh
docker compose down
```

## Optional diagnostics and manual replay

If the bootstrap fails, inspect the service logs:

```sh
docker compose ps -a
docker compose logs --tail=100 api bootstrap prometheus grafana
```

The individual commands remain available for development, but are not needed to
verify the Compose demonstration:

```sh
docker compose exec -T -e TAXI_REPLAY_URL=http://api:8000 api \
  uv run --no-sync python -m src.monitoring.cli replay --env-file /dev/null
docker compose exec -T api \
  uv run --no-sync python -m src.monitoring.cli report --env-file /dev/null
```

The report site serves the report generated during bootstrap. Recreating the bootstrap service
refreshes it. Reports compare disjoint reference/replay partitions within the
configured filters and split; fit-time provenance for an existing artifact is not
asserted. Changed data, model, selection or stored rows fail verification.

## Runtime behavior and limits

- Metrics use route templates, bounded HTTP methods and status codes. Raw URLs,
  headers, inputs and batch IDs never become labels. `/metrics` does not count
  its own scrapes. Each app owns its registry; this stack uses one worker.
- SQLite keeps only the configured newest rows, including unbatched successful
  requests. Concurrent traffic can evict a cohort; rerun replay if that happens.
  Retention bounds row count, not the database's maximum historical disk size.
- Failed predictions and invalid requests are counted by status but not stored.
  Runtime recording failures preserve valid prediction responses, log the error
  and increment a dedicated counter. Storage initialization failure stops startup.
- Replay and reporting run sequentially against the same model/data/settings.
  They do not download data, retrain or log a new MLflow training run.
- `docker compose down` stops the stack while preserving the generated-output,
  Prometheus and Grafana named volumes.

## Tests and organization

```sh
uv run --locked pytest tests/monitoring tests/serving
uv run --locked pytest tests/monitoring -m unit
uv run --locked pytest tests/monitoring -m integration
uv run --locked pytest tests/monitoring -m security
```

Every test carries an explicit unit/integration annotation. Security annotations
cover actual information disclosure: metric labels and persisted records exclude
arbitrary URLs/headers, and storage errors do not appear in client responses or
metrics. The integration suite runs real Uvicorn HTTP requests through recording
and Evidently exports; it does not start Prometheus or Grafana.

```text
src/
├── fastapi/
│   ├── __init__.py
│   ├── __main__.py        # python -m src.fastapi launcher
│   ├── app.py             # HTTP routes and prediction/recording lifecycle
│   └── schemas.py         # HTTP contracts reused by the replay client
├── config.py              # Validated settings and one-snapshot boundary loading
├── predictor.py           # Shared model loading and inference
├── bootstrap/
│   ├── __init__.py
│   └── monitoring.py      # Stack bootstrap, sample traffic, readiness and report site
└── monitoring/
    ├── __init__.py        # No eager imports
    ├── cli.py             # replay/report subcommands
    ├── metrics.py         # Per-app registry and ASGI instrumentation
    ├── store.py           # Bounded SQLite transactions and batch reads
    ├── data.py            # Cohort selection, identity and evidence files
    ├── replay.py          # HTTP replay and saved-model parity workflow
    └── reporting.py       # Evidently report generation workflow

monitoring/
├── prometheus.yaml
├── grafana/
│   ├── dashboards/taxi.json
│   └── provisioning/
│       ├── dashboards/taxi.yaml
│       └── datasources/prometheus.yaml
└── output/                # Ignored database, replay manifest and reports
tests/monitoring/
├── conftest.py             # Small artifacts, boundary fixtures and real HTTP server
├── test_bootstrap.py       # Bootstrap orchestration and report exposure
├── test_config.py          # Validation and coherent configuration snapshot
├── test_data.py            # Disjoint cohorts, batch guards and atomic evidence
├── test_metrics.py         # Counts, latency, failures and scrape exclusion
├── test_recording.py       # SQLite retention, HTTP recording and disclosure checks
├── test_replay.py          # Network/parity/path failure behavior
├── test_reporting.py       # Independent provenance and content-integrity guards
├── test_entrypoints.py     # Documented commands and lightweight API imports
└── test_end_to_end.py      # Real HTTP → metrics/SQLite → Evidently with row oracle
```

The monitoring package groups related behavior without adding service classes.
`PredictionStore`, `ApiMetrics` and the middleware own state; replay/report
workflows remain functions with explicit settings. The monitoring CLI exposes replay/report subcommands; no root CLI wrappers are needed.
The FastAPI package imports instrumentation/storage directly and does not import Evidently.
Replay and command help also avoid loading report dependencies.

Tests are grouped by behavior; markers select unit/integration execution. One
end-to-end scenario proves the complete local handoff. Boundary tests verify
each provenance guard independently, identify the newest retained records,
check disjoint reference/replay rows and detect counting metrics scrapes. This
keeps failure diagnosis focused without duplicating the full HTTP/report flow.
Prometheus scraping and Grafana rendering still require the separate stack check.
