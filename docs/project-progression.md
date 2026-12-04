# How the projects connect

These are three separate projects from the neue fische MLE course. They share
engineering lessons, not a single dataset, model or deployment.

| Project | What it does | What carries forward here |
|---|---|---|
| [King County House Price App](https://github.com/roy-nfisch/king-county-house-price-app) | Turns a house-price notebook into reusable preprocessing, a shared prediction service, FastAPI and a local Streamlit app. | Separate model behaviour from interfaces; validate inputs and verify that a saved pipeline predicts consistently. |
| [NYC Taxi Revenue Data Pipeline](https://github.com/roy-nfisch/nyc-taxi-revenue-data-pipeline) | Downloads January–March 2025 taxi records and produces daily revenue reports through Python ETL or DuckDB/SQL ELT, with Prefect orchestration. | Make stages explicit, preserve source data, record provenance and test failures and reruns. |
| This taxi duration project | Trains on January 2024 trips, records experiments with MLflow, runs training in CI and serves predictions with a local monitoring demo. | Extend those practices to the training and serving lifecycle of a model. |

## What we already had

- **Reusable code and prediction interfaces:** King County already moved model
  logic out of a notebook and provided an API and browser interface.
- **Traceable processing:** the revenue pipeline already recorded source files,
  runs and outputs, with Prefect coordinating the stages.
- **Engineering checks:** validation, automated tests, Docker and repeatable
  execution were already part of the earlier projects.

## What this project adds

- **Training runs linked to models:** MLflow records settings, metrics and the
  fitted model together, so we can inspect which run produced it.
- **Automated training:** GitHub Actions runs training and keeps its results.
- **DVC data versioning:** a new tool for identifying the exact training file,
  building on the data traceability we already practised.
- **A local monitoring demo:** Prometheus and Grafana show service metrics;
  recorded predictions support replay and Evidently reports. This demonstrates
  the tools, not an ongoing production monitoring service.
- **OpenShell development:** an isolated workspace, scoped network rules and
  credential replacement support agent-assisted development. OpenShell is not
  required to run the local Docker demonstration.

These are design lessons carried forward, not a claim that the earlier packages
are imported or that their model artifacts are reused.

## Different questions, different evidence

The revenue pipeline calculates recorded charges. This project predicts trip
duration: its RMSE measures prediction error in minutes. The model uses measured
trip distance, so the demonstration is historical replay, not an estimate made
at pickup.

We report held-out RMSE, but do not enforce a model-quality gate that rejects a
model for insufficient accuracy. Data checks, a healthy API and a drift report
also do not prove that predictions are correct. Measuring prediction quality
requires observed outcomes paired with predictions.

OpenShell also has a specific boundary: replacing a token in the workload does
not protect Mac-held secrets from an agent running as the same Mac user. The
development setup should describe that limit, not claim complete isolation.
