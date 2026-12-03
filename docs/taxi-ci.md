# Taxi training in CI

The Taxi Training workflow runs the taxi pipeline on pull requests affecting
training, tests, dependencies or versioned data, and on matching pushes to
`main`. It also supports manual execution from GitHub Actions. The Iris
reference workflow remains separate.

## What the jobs do

| Job | Runner | Work |
|---|---|---|
| Unit tests | `ubuntu-slim` | `pytest -m unit`, with a 15-minute timeout |
| Integration tests and training | `ubuntu-26.04` | `pytest -m integration`, followed by MLflow training, with a 20-minute timeout |

Training starts only after the unit-test job succeeds. Each job installs Python
from `.python-version` and dependencies with `uv sync --locked` in its own
workspace. Installation time counts toward the timeout; the slim job must finish
within its 15-minute runner limit. The developer confirmed both jobs were green
on the earlier PR revision. Hosted timings and the current revision's checks
have not been independently retrieved by the approved OpenShell client.

The integration and training job then:

1. Initializes runner-specific paths in a setup step.
2. Runs integration tests and retains their JUnit XML report.
3. Downloads the pinned public parquet with curl and verifies SHA-256, filename,
   size and committed DVC MD5 before training.
4. Starts a temporary localhost MLflow server, backed by SQLite and artifact files.
5. Runs `uv run --locked python -m src.train` using `.env.example` plus explicit
   environment settings for input, output and tracking.
6. Requires the finished run in the retained SQLite database, rechecks data
   identity and reloads both saved models to compare held-out predictions and RMSE.
7. Stops MLflow and retains the results for 14 days, subject to repository limits.

MLflow records the experiment, parameters, metrics, model and training metadata.
The server exists only during the job; no hosted service or external credentials
are needed. Each workflow execution has its own experiment history. The workflow
uses read-only repository permissions and does not commit or deploy its output.
Background MLflow job execution is disabled because training runs synchronously;
this also avoids its shared-memory directory requirement inside OpenShell.

The dataset URL, pinned SHA-256 and `TAXI_DVC_FILE` metadata path live in the
workflow. The script requires `TAXI_DVC_FILE` and passes it to both the pre-training
data check and final verification. Relative metadata paths use the repository
root. When intentionally versioning different data, update these together with
the DVC metadata. Verification fails if the downloaded input differs from DVC.

## Review retained results

Download the workflow artifact named `taxi-training-<run-id>-<attempt>` and
extract it. It contains a `taxi-training/` directory with:

- `metrics.json` and `verification.json`, including run ID, RMSE and row counts.
- `model.skops`, the standalone fitted pipeline.
- `mlflow.db` and `mlartifacts/`, the MLflow experiment and model files.
- `mlflow-server.log`, useful when diagnosing a failed run.

The integration report, `integration-test-results.xml`, is retained alongside
that directory. Unit results are retained separately in
`taxi-unit-tests-<run-id>-<attempt>` as `unit-test-results.xml`. Both jobs attempt
to upload their reports even after failure. Failed jobs can have partial output;
only successful tests, verification and a green workflow count as evidence.
The temporary input dataset is not uploaded.

To inspect the downloaded experiment, run from the project root, replacing the
archive directory below with its extracted location:

```sh
export TAXI_RESULTS_DIR="$(pwd)/downloaded/taxi-training"
MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false uv run --locked mlflow server \
  --host 127.0.0.1 --port 5000 --workers 1 \
  --backend-store-uri "sqlite:///$TAXI_RESULTS_DIR/mlflow.db" \
  --serve-artifacts --artifacts-destination "$TAXI_RESULTS_DIR/mlartifacts"
```

Open <http://127.0.0.1:5000>. Models use MLflow's proxied artifact URIs so moving
these files does not require the original runner directory. Use the same locked
environment to load the retained skops models.

## Rehearse locally

From the project root, retrieve a verified input using the
[dataset guide](dataset-retrieval.md), then supply its absolute path below.
Run the same test selections locally with `uv run --locked pytest -m unit`
and `uv run --locked pytest -m integration`. This validates the selections,
while runner compatibility still needs a hosted execution.

For the training rehearsal, use a new output directory and an unused localhost port:

```sh
export TAXI_CI_OUTPUT_DIR="$(mktemp -d)/taxi-training"
export TAXI_DATA_PATH=/absolute/path/to/green_tripdata_2024-01.parquet
export TAXI_DVC_FILE=data/green_tripdata_2024-01.parquet.dvc
export TAXI_MODEL_PATH="$TAXI_CI_OUTPUT_DIR/model.skops"
export MLFLOW_PORT=5037
export MLFLOW_EXPERIMENT_NAME=taxi-duration-ci
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1
bash scripts/run-taxi-training.sh
```

The script reads `.env.example` instead of a private `.env`, starts its own
tracking server and refuses to reuse an existing output directory. It leaves
the checkout's notebook, data and local MLflow store untouched.

Local rehearsal does not prove a GitHub-hosted run succeeds. After review and
publication, record the actual workflow URL and check its downloadable artifacts
before marking CI execution complete.

References: [uv in GitHub Actions](https://docs.astral.sh/uv/guides/integration/github/),
[MLflow tracking server](https://mlflow.org/docs/latest/self-hosting/architecture/tracking-server/),
[GitHub workflow artifacts](https://docs.github.com/en/actions/tutorials/store-and-share-data).
