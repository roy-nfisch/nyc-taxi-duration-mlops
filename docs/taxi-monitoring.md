# Taxi monitoring

The API exposes request counts, status codes and latency at `/metrics`, and records
successful validated inputs/predictions in bounded SQLite storage. Grafana's
provisioned dashboard uses these metrics. Evidently reports compare actual stored
API predictions with a separate reference partition. This is historical replay
using measured distance, not pickup-time forecasting or an accuracy claim.

## Run the application and reports

Use the trained model and versioned parquet. Copy `.env.example` to `.env` only
if it does not exist; otherwise add the monitoring settings while preserving your
existing values. Process variables override literal dotenv values. Run from the
project root. API recording is optional; replay/report require configured storage.

```sh
uv run --locked python -m src.fastapi --env-file .env
# In another terminal:
uv run --locked python -m src.monitoring.cli replay --env-file .env
uv run --locked python -m src.monitoring.cli report --env-file .env
```

Replay checks saved-model prediction parity, complete persisted records and exact
model/data/row identities before publishing a manifest. Reporting rejects changed
artifacts, data, selection settings or stored rows. Reference and replay partitions
are disjoint within the configured split; fit-time provenance for an existing
artifact is not asserted. Accuracy requires paired observed targets.

Monitoring settings define storage/report/manifest paths, replay URL, batch size,
row retention and request timeout. Generated host outputs are ignored. Failed
predictions are not recorded. Runtime recording failures preserve valid prediction
responses, log the failure and increment a dedicated counter. Initialization errors
stop startup. Retention keeps the newest configured number of records; concurrent
traffic can evict a batch, which then fails verification.

## Operational configuration

`monitoring/prometheus.yaml` supplies the scrape job, and `monitoring/grafana/`
contains the datasource and dashboard provisioning. Metric labels use bounded
methods, route templates and statuses; raw URLs and headers are excluded. Scrapes
are not counted. Counters reset on API restart, and rate/latency panels require
multiple samples. Missing metrics are not evidence of zero errors.

The API uses one worker/registry. Prometheus scraping, Grafana rendering and Docker
packaging/rehearsal remain separate operational verification work under NFISCH-7.
They have not been verified by the local Python tests.

## Code and tests

`src/monitoring/` groups metrics, SQLite storage, cohort verification and replay/report
workflows. `cli.py` exposes replay/report subcommands. The FastAPI package imports
metrics/storage without loading Evidently; report dependencies load only when needed.
The focused monitoring tests cover configuration, recording, metrics, provenance,
CLI boundaries and one real HTTP/SQLite/Evidently end-to-end handoff.

```sh
uv run --locked pytest tests/monitoring tests/serving
uv run --locked pytest tests/monitoring -m security
```
