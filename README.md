# MLOps Project

Use this repository as a **template** for your MLOps project. You will turn a notebook-based taxi trip-duration model into a reproducible MLOps workflow. You version training data with DVC, track runs with MLflow, automate training with GitHub Actions, serve predictions through an API, and monitor the system with Evidently, Prometheus, and Grafana.

The training notebook is included so you can start from the model used in the monitoring lesson. Keep your project small and use pull requests in your own repository to track your work, even when working alone.

## Learning Objectives

By the end of this repository, you should be able to:

- Convert notebook experimentation into reusable training code.
- Automate retraining with GitHub Actions.
- Version training data and model artifacts with DVC and MLflow.
- Serve a trained model through an API.
- Monitor model behavior, data quality and operational metrics with an observability stack.

## Learning Path

| File / Folder | Description |
|---|---|
| [**Project Description**](project-description.md) | Assignment brief, deliverables, and suggested milestones. |
| [**01 - Train an ML Model**](01-train-ml-model.ipynb) | Supplied taxi training notebook to refactor into reusable Python code. |

### Additional Folders and Files

| File / Folder | Description |
|---|---|
| [**assets**](assets/) | Visual aids referenced in the repository. |
| [**solution/README.md**](solution/README.md) | Optional reference workflow using Iris, DVC, MLflow, FastAPI, and monitoring. |
| [**solution/src**](solution/src/) | Data preparation, training, API, and report scripts for the reference solution. |
| [**solution/monitoring**](solution/monitoring/) | Prometheus configuration and provisioned Grafana dashboard. |
| [**solution/docker-compose.yaml**](solution/docker-compose.yaml) | The three-service reference stack. |
| [**.github/workflows/reference-solution.yaml**](.github/workflows/reference-solution.yaml) | Existing workflow that validates the reference pipeline and API. |
| [**pyproject.toml**](pyproject.toml) | Project configuration and dependencies. |
| [**uv.lock**](uv.lock) | Dependency lock file shared by the notebook and reference solution. |

The starter notebook comes from [mle-monitoring-in-ml](https://github.com/neuefische/mle-monitoring-in-ml/blob/2a805a98f7d6cf2266b291c0984c98f93bc6d9d3/01-train-ml-model.ipynb). The Iris solution illustrates the operational workflow; it is not a replacement for refactoring your taxi model.

## Project structure

The current taxi implementation is organized as follows. Generated data, model
and tracking files stay local; DVC metadata is version-controlled.

```text
.
├── .github/workflows/
│   ├── taxi-training.yaml
│   └── reference-solution.yaml
├── .dvc/                  # Versioned configuration; cache/state ignored
├── data/                  # Versioned .dvc metadata; parquet ignored
├── docs/                  # API, CI, retrieval and OpenShell guides
├── models/                # Generated model artifacts, ignored
├── monitoring/            # Taxi Prometheus/Grafana configuration; outputs ignored
├── Dockerfile
├── Dockerfile.dockerignore
├── docker-compose.yaml
├── scripts/               # CI orchestration and OpenShell Git/PR helpers
├── src/
│   ├── __init__.py
│   ├── fastapi/           # HTTP transport and launcher
│   │   ├── __init__.py
│   │   ├── __main__.py
│   │   ├── app.py
│   │   ├── schemas.py
│   │   ├── ui.py           # Browser prediction form
│   │   └── static/         # HTML, CSS and JavaScript assets
│   ├── bootstrap/         # Local stack bootstrap and readiness
│   │   ├── __init__.py
│   │   └── monitoring.py
│   ├── monitoring/        # Monitoring workflows and infrastructure adapters
│   │   ├── __init__.py
│   │   ├── cli.py
│   │   ├── data.py
│   │   ├── metrics.py
│   │   ├── store.py
│   │   ├── replay.py
│   │   └── reporting.py
│   ├── predictor.py
│   ├── config.py
│   ├── features.py
│   ├── preprocess.py
│   ├── train.py
│   ├── tracking.py
│   └── check_training.py
├── tests/
│   ├── README.md          # Test conventions and verification commands
│   ├── monitoring/
│   ├── serving/
│   ├── training/
│   ├── ci/
│   ├── security/
│   └── test_features.py
├── solution/              # Separate Iris reference, including its monitoring
├── assets/
├── 01-train-ml-model.ipynb
├── .env.example
├── .python-version
├── pyproject.toml
├── uv.lock
└── README.md
```

Use the [prediction page](http://localhost:8000/) after starting the API or Compose
stack; enter zone IDs and measured distance to receive a duration estimate. See
the [API guide](docs/taxi-api.md) for request examples and hosting requirements.

Run the taxi monitoring stack and historical replay with the
[monitoring guide](docs/taxi-monitoring.md). It connects API metrics to
Prometheus/Grafana and recorded inputs/predictions to Evidently reports.

## Project Flow

```mermaid
flowchart TD
    A["Training data"] --> B["DVC versioning"]
    B --> C["GitHub Actions training job"]
    C --> D["MLflow run tracking"]
    C --> E["Trained model artifact"]
    E --> F["Prediction API"]
    F --> G["Prometheus metrics"]
    F --> H["Evidently monitoring"]
    G --> I["Grafana dashboards"]
    H --> J["HTML drift report"]
```

## Local Data Services

The notebook uses a local MLflow SQLite tracking store. The reference solution provides an API, Prometheus, and Grafana through Docker Compose:

| Service | Local URL |
|---|---|
| Notebook MLflow UI (when started) | <http://127.0.0.1:5000> |
| Reference prediction API / Swagger UI | <http://127.0.0.1:8000/docs> |
| Prometheus targets | <http://127.0.0.1:9090/targets> |
| Grafana | <http://127.0.0.1:3000> |

Grafana's initial local login is `admin` / `admin`. These services and default credentials are for local learning, not public deployment. Follow [solution/README.md](solution/README.md) to start the reference stack.

## Prerequisites

- **Docker Desktop**: required for the reference monitoring stack and for validating a containerized project. Follow the [installation instructions](https://docs.docker.com/get-docker/) if you do not have it yet. Make sure it is **installed and running** before starting the containers.

## Setup

Use [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.13.12 or newer
and Python 3.13.18 or a newer 3.13 patch release, as defined in
[`.python-version`](.python-version).

Rebuild existing Docker images with `--pull --no-cache` after this update
to refresh their system certificates and dependencies.

> [!NOTE]
> Throughout these steps, text in angle brackets like `<repo-name>` is a **placeholder**. Replace it, including the `< >` brackets, with your own value. For example, `cd <repo-name>` becomes `cd mle-mlops-project`.

### 1. Use This Repository as a Template

Click **Use this template** on GitHub.

When creating the repository:

- Set yourself as the **Owner**
- Choose a repository name
- Disable **Include all branches**
- Click **Create repository**

> [!IMPORTANT]
> If you are working in pairs or groups, only **one person** should complete this step.

---

### 2. Add Collaborators (Pairs/Groups Only)

If working with teammates:

1. Open the repository on GitHub
2. Go to **Settings → Collaborators**
3. Add your teammates as collaborators
4. Share the repository link with your team

Teammates should accept the invitation before continuing.

---

### 3. Clone the Repository

Copy the SSH URL from the **Code** button on GitHub, then run:

```bash
git clone <copied-ssh-url>
```

The copied SSH URL will look like `git@github.com:<your-username>/<repo-name>.git`.

---

### 4. Move into the Project Folder and Install Dependencies

This project uses Python 3.13. The command below installs all dependencies and creates a virtual environment in `.venv/`.

```bash
cd <repo-name>
uv sync --locked
```

The notebook and `solution/` share this environment. Do not create another environment inside `solution/`.

---

### 5. Create the Environment File

Copy the template once:

```bash
cp -n .env.example .env
```

Keep the default local tracking URI for the taxi notebook. The Iris reference solution manages its own tracking store in `solution/mlflow.db`.

> [!CAUTION]
> Never commit `.env`. It is git-ignored because environment files often hold secrets. Only `.env.example`, with placeholder or default values, belongs in the repository.

---

### 6. Open the Repository in VS Code

> [!NOTE]
> Make sure you open VS Code from the project root so it automatically detects the environment created by `uv sync`.

Launch VS Code in the project root folder:

```bash
code .
```

Then open [01-train-ml-model.ipynb](01-train-ml-model.ipynb) and select the Python environment created by `uv sync` as the kernel.

Run the notebook from the project root. Python commands use `uv run`, so the environment is selected automatically; no manual activation is needed.

## Taxi training

After setup, run training from the project root:

```sh
uv run --locked python -m src.train
```

Set `TAXI_DATA_PATH` to an existing parquet and `TAXI_MODEL_PATH` to the desired
skops artifact. Paths and the tracking URI come from configuration. Precedence
is CLI options, process variables, `.env`, then algorithm defaults. Use
`--env-file PATH` for a different file and `--help` for CLI options. `.env`
remains local; credentials belong in the OpenShell provider.

The command prints JSON metrics and atomically saves the fitted pipeline.
`MLFLOW_TRACKING_URI` enables logging to `MLFLOW_EXPERIMENT_NAME`; an empty URI
or `--no-tracking` selects local training. The template includes the reviewed
split, seed and filter settings so they can be overridden and logged per run.

The baseline uses completed trips, categorical pickup/drop-off IDs, measured
distance, DictVectorizer and LinearRegression. Default filters retain durations
of 1–60 minutes and distances of 0.1–100 miles, with an 80/20 split and seed 42.
This supports historical replay. RMSE was **approximately 5.069 minutes**, with
all 10,478 reloaded held-out predictions matching the fresh notebook baseline.

`TrainingSettings` validates configuration, `TaxiPreprocessor` applies filters,
and `TaxiTrainer` coordinates the injected dependencies. `MlflowTracker` uses
MLflow's client to record project-specific provenance, metrics, model artifacts
and run status. The library functions remain available for explicit callers.

## Data and experiment tracking

For MAE/RMSE results, a constant-duration baseline and inspection of large errors,
see the [model evaluation](docs/model-evaluation.md). This diagnostic preserves
the existing cleaning rules and does not replace the served model.

Root-level DVC metadata tracks the taxi parquet. For fresh retrieval, follow
[the checksum-verified download guide](docs/dataset-retrieval.md). The OpenShell
rule permits curl access to the exact public file. Direct DVC/Python transport
and fresh-runner CI retrieval remain to be verified.

For data already available in the local DVC cache:

```sh
export DVC_SITE_CACHE_DIR="$PWD/.dvc/tmp/site-cache"
uv run --locked dvc status
uv run --locked dvc checkout data/green_tripdata_2024-01.parquet.dvc
```

MLflow records dataset identity, actual training settings, row counts, RMSE and
a reloadable model. The JSON output includes `run_id` and `model_uri` when
tracking is enabled. Logging errors mark the run FAILED and propagate after
the local model has been saved. Inspect the template's local store with:

```sh
uv run --locked mlflow ui --backend-store-uri sqlite:///mlflow.db
```

## Automated taxi training

The [Taxi Training workflow](.github/workflows/taxi-training.yaml) runs unit tests
on `ubuntu-slim`, then integration tests and MLflow training on `ubuntu-26.04`
using checksum-verified DVC data. It retains the model, metrics and inspectable
MLflow experiment as workflow artifacts.
See [CI setup and result inspection](docs/taxi-ci.md) for triggers, local
rehearsal and how to open downloaded results. Both hosted jobs were reported
green on an earlier revision; confirm the latest checks in GitHub before merging.

## Taxi prediction API

Serve the saved model with FastAPI using `.env` settings:

```sh
uv run --locked python -m src.fastapi --env-file .env
```

See [API setup and requests](docs/taxi-api.md) for required settings, the prediction
schema and validation. The endpoint predicts duration in minutes for historical
replay using measured trip distance.

## Tests

Tests use explicit pytest annotations. Registered categories are `unit` and
`integration`, with `security` and `mlflow` for focused checks. Unknown markers
fail collection.

```sh
uv run --locked pytest
uv run --locked pytest -m unit
uv run --locked pytest -m integration
uv run --locked pytest -m security
uv run --locked pytest -m 'integration and mlflow'
```

Run helper tests after changing the helper or its tests. For application changes,
run the relevant training and tracking tests.

## References & Further Reading

- [DVC Pipelines](https://dvc.org/doc/user-guide/pipelines): Version training inputs and reproduce dependent stages.
- [MLflow Model Registry Workflows](https://mlflow.org/docs/latest/ml/model-registry/workflow/): Register models, manage versions, and assign aliases.
- [Evidently Reports](https://docs.evidentlyai.com/docs/library/report): Compare reference and current datasets and export reports.
- [Prometheus Overview](https://prometheus.io/docs/introduction/overview/): Understand metric scraping, time series, and PromQL queries.
- [Grafana Provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/): Load data sources and dashboards from version-controlled files.

Test organization, annotations and style checks are described in [tests/README.md](tests/README.md).
