# Demo evidence

Collected on 3 December 2026 from hosted CI and the local application. Local
monitoring results are not evidence of continuous production monitoring.

## CI: tests, training and model reload

[Taxi Training run 47191863517](https://github.com/roy-nfisch/nyc-taxi-duration-mlops/actions/runs/47191863517)
passed on `main` commit `a11c6d5`, attempt 1. Both jobs and all reported steps
succeeded. Downloaded archives matched GitHub's SHA-256 digests; their contents
show:

| Evidence | Result |
|---|---|
| Unit test XML | 86 tests, no failures, errors or skips |
| Integration test XML | 129 tests, no failures, errors or skips |
| Training metrics | RMSE 5.068847233116175 minutes |
| Saved-model verification | Finished MLflow run; all 10,478 held-out predictions match |

The recorded MLflow run is `e579730e44ad4a81b6d9fd1f4f02124c`. Its dataset SHA-256
matches the pinned input. The retained bundle contains the model, tracking
database and verification reports. Its listed expiry is 17 December 2026.
These are reviewed hosted results, not a new local execution of the bundle.
They cover that `main` commit, not the later local cleanup/client changes.

## MLflow: a recorded training run

Run `dea62fd26a244851b63ca74928044a8b` finished with held-out RMSE of approximately
**5.069 minutes**: 56,551 input rows, 52,386 prepared rows, 41,908 training rows
and 10,478 test rows. The view records the dataset fingerprint and settings.
It is the clean-onboarding run, not a GitHub Actions run. Reporting RMSE does
not enforce a model-quality gate.

![MLflow training metrics and settings](images/mlflow-training-run.jpg)

## Grafana: requests reached the running API

The three-hour view includes the completed replay: **207 prediction requests**,
**zero 5xx errors**, **zero recording errors**, and the API scrape status **UP**.
The charts show observed traffic and latency, not model accuracy. Counters reset
when the API restarts; gaps in latency are not zero-millisecond responses.

![Grafana service metrics for the replay](images/grafana-monitoring.jpg)

## Evidently: compare the replay with reference data

The report compares **200 replay records** with **41,908 reference records**,
with no missing values. It flags pickup and drop-off zone distributions: two
of four columns meet the configured drift criteria. Distance and predicted
duration are not flagged in this sample.

This is a small, same-month replay comparison, not proof of changing real-world
traffic or declining accuracy. The report does not include observed targets.

![Evidently drift findings](images/evidently-drift.jpg)

The [dataset summary screenshot](images/evidently-summary.jpg) shows cohort sizes
and missing-value counts. See the [monitoring guide](taxi-monitoring.md) to run
the demonstration.

## Challenges and next improvements

- Scoped network rules and GitHub token permissions are separate checks. The
  coordinating Mac chat collected CI evidence through its authorized GitHub
  connection; the VM does not need Actions access.
- Local and CI training differ slightly in their final RMSE digits. Keep exact
  run identities rather than claiming byte-identical cross-platform results.
- A future service would need labelled outcomes, an agreed model-quality gate
  and monitoring over time. This local replay does not provide those guarantees.
