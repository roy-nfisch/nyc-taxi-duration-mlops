# NYC Taxi Duration MLOps

We turned a taxi-duration notebook into a small, object-oriented training
workflow, a prediction API and a local monitoring demo. Our focus was making
the path from versioned data to a saved model and actual requests repeatable
and easy to inspect.

This project began during the neue fische MLE course, which supplied the brief
and modelling starting point. We built the reusable training code, validation,
tests, delivery and monitoring around it.

[Run locally](#run-locally) · [Run with Docker](#run-with-docker) ·
[Technology choices](#technologies-and-why-we-used-them) · [Tests](#run-the-checks)

<p align="center">
  <img src="docs/images/prediction-app.jpg" alt="Taxi prediction app showing a 12.51-minute estimate for a completed trip" width="800">
</p>

## What we built

- **Repeatable training:** prepare January 2024 Green Taxi trips, train the
  notebook's linear-regression baseline and safely save the fitted pipeline.
- **Data and experiment tracking:** DVC identifies the input file; MLflow records
  its fingerprint, settings, metrics and reloadable model.
- **Tested delivery:** GitHub Actions runs tests, trains the model and retains
  reports and a portable MLflow bundle.
- **Prediction and monitoring:** FastAPI and a browser form share the saved
  pipeline. Prometheus/Grafana show service behaviour; recorded predictions
  feed verified replay and Evidently reports.
- **OpenShell development:** an isolated workspace and scoped access supported
  agent-assisted implementation. It is not required to run the application.

The model uses distance measured after the trip. This is **historical replay**,
not an estimate made at pickup. Held-out RMSE was approximately **5.069 minutes**.
Matching saved-model predictions verifies a handoff, not general model quality.

[View the CI results and monitoring screenshots](docs/demo-evidence.md).

[Presentation and demo runbook](docs/presentations/presentation-runbook.md).

For MAE/RMSE results, a training-average baseline and inspection of large errors,
see the [model evaluation](docs/model-evaluation.md). This diagnostic preserves
the existing cleaning rules and does not replace the served model.

## Run locally

Install [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.13.12 or
later, then download and set up the project using the commands below. uv will
install the required Python version automatically.

```bash
git clone https://github.com/roy-nfisch/nyc-taxi-duration-mlops.git nyc-taxi-duration-mlops
cd nyc-taxi-duration-mlops
uv sync --locked
cp -n .env.example .env
```

Download and verify the public January file using the
[data retrieval guide](docs/dataset-retrieval.md#download-for-local-training).
Then train and start the API:

```bash
uv run --locked python -m src.train
uv run --locked python -m src.fastapi --env-file .env
```

Training prints JSON metrics, saves `models/taxi-duration.skops` and records an
MLflow run in the default local store. The input parquet and trained model are
**not included** in Git. DVC metadata identifies the data; it is not the data.

Open the [prediction form](http://127.0.0.1:8000/) and select **Predict duration**,
or use the [interactive API docs](http://127.0.0.1:8000/docs). Stop with Ctrl+C.
See the [API guide](docs/taxi-api.md) for request examples and model requirements.

CLI options override process variables, which override `.env`. Keep `.env`
local; `.env.example` contains non-secret defaults. Use `--no-tracking` for
local training without MLflow. Never put real credentials in either file.

## Run with Docker

First prepare the data and model using the local steps above. With Docker
Desktop running, check that ports **8000, 9090, 3000 and 8081** are free:

```bash
docker compose up --build --wait
```

| Page | What to look for |
|---|---|
| [Prediction form](http://127.0.0.1:8000/) | A duration returned by the saved model |
| [Prometheus targets](http://127.0.0.1:9090/targets) | The taxi API is UP |
| [Grafana](http://127.0.0.1:3000/d/taxi-monitoring) | Request counts, errors and latency |
| [Evidently report](http://127.0.0.1:8081/) | Input/prediction quality and drift |

Compose starts the API and monitoring services, then replays and checks 200
historical requests before serving the report. It does **not** download data
or train a model. Data and models are mounted read-only; generated records and
reports live in a named volume, not the host's `monitoring/output/` directory.

Stop with `docker compose down`; volumes are retained. The API runs as a
non-root user and host ports bind to loopback. Grafana permits anonymous viewing
for this local demo. Keep it local, not internet-facing. Configuration, replay
and troubleshooting are in the [monitoring guide](docs/taxi-monitoring.md).

## Technologies and why we used them

| Technology | Why we used it here |
|---|---|
| Python, pandas and scikit-learn | Reuse the notebook's preparation, feature encoding and linear regression. |
| Pydantic and skops | Validate requests and load compatible saved pipelines without trusting arbitrary serialized types. |
| DVC | Identify the exact training input with versioned metadata. |
| MLflow | Record settings, metrics, data identity and model artifacts. |
| FastAPI and Uvicorn | Expose the fitted model through a documented prediction API. |
| SQLite and Evidently | Record actual predictions and compare a verified replay with reference data. |
| Prometheus and Grafana | Observe request traffic, latency and failures separately from model quality. |
| Docker, uv and GitHub Actions | Package the local stack and run training with locked dependencies. |
| pytest and Ruff | Protect behaviour, failure boundaries and consistent test style. |

## The flow

```mermaid
flowchart LR
    A["Verified parquet + DVC identity"] --> B["Prepare, train and evaluate"]
    B --> C["MLflow run + fitted model"]
    C --> D["FastAPI + prediction form"]
    D --> E["Prometheus → Grafana"]
    D --> F["SQLite → verified replay → Evidently"]
```

Training runs locally or in CI. Serving loads an existing model once at startup;
it does not retrain. Drift and service health do not establish prediction
accuracy. Accuracy needs observed outcomes paired with predictions.

## Developing with OpenShell

OpenShell was part of how we built the project: one remote workspace, explicit
network rules, credential replacement and recorded verification. We also worked
through SSH trust, terminal permissions and data/package access failures.

It is a development boundary, not the model-serving platform. Keeping raw tokens
outside the workload does not protect Mac-held secrets from an agent running
as the same Mac user. The [development guide](docs/openshell-setup.md) and
[Git setup](docs/git-setup.md) describe the original environment and its limits;
those remote-workspace instructions are optional, not Mac onboarding steps.

See [how this builds on earlier projects](docs/project-progression.md) for the
connection to the King County app and taxi revenue pipeline.

## Repository map

```text
.
├── .github/workflows/     # Taxi tests, training and retained CI evidence
├── .dvc/                 # Versioned data configuration, not the cache
├── data/                 # Tracked .dvc metadata; local parquet is ignored
├── docs/                 # Data, API, CI, monitoring and development guides
├── models/               # Generated fitted model, ignored
├── monitoring/           # Prometheus and Grafana configuration
├── scripts/              # CI orchestration and scoped OpenShell Git helpers
├── src/
│   ├── fastapi/           # Routes, schemas and browser form
│   ├── monitoring/        # Metrics, records, replay and reports
│   ├── bootstrap/        # Local demonstration startup
│   └── *.py              # Settings, features, training and model loading
├── tests/                # Unit, integration and security checks
├── 01-train-ml-model.ipynb
├── Dockerfile
├── docker-compose.yaml
└── pyproject.toml, uv.lock
```

## Run the checks

```bash
uv run --locked ruff check tests
uv run --locked ruff format --check tests
uv run --locked pytest -m unit
uv run --locked pytest -m integration
```

Node.js is needed for the browser-form JavaScript tests; those tests explicitly
skip without it. See [test conventions](tests/README.md) for security/MLflow
selections and [CI evidence](docs/taxi-ci.md) for retained artifacts. A local
test result is not proof that the latest hosted workflow passed.

## Course background

The [original course brief](https://github.com/neuefische/mle-mlops-project/blob/main/project-description.md) records the assignment. The supplied
notebook originated in the neue fische
[monitoring lesson](https://github.com/neuefische/mle-monitoring-in-ml/blob/2a805a98f7d6cf2266b291c0984c98f93bc6d9d3/01-train-ml-model.ipynb).
The reusable taxi implementation and operational checks are the focus here.
