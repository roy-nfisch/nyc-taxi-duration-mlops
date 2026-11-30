# Develop the taxi project in OpenShell

Use one checkout inside OpenShell. Codex Desktop in Tart and VS Code connect
to those same files; do not create another development checkout in Tart.
The Mac host administers the gateway and keeps real credentials outside the
development sandbox. These boundaries depend on the configured policy, not
just the presence of a VM.

For SSH keys, hostname selection and connection errors, follow the
[OpenShell SSH guide](https://github.com/roygrssmn/openshell-dev-guide/blob/main/apps/ssh.md).
It covers the separate Mac relay and OpenShell host-key checks. Do not copy
private SSH files or tokens into this repository.

## Check the workspace

From Tart, use your configured SSH alias to run `hostname; pwd`. Confirm that
the hostname is the intended OpenShell sandbox. Then open its existing project
folder in Codex Desktop. In this setup it is `/sandbox/mle-mlops-project`.

Inside that project, run:

```sh
git status -sb
uv sync --locked
```

Preserve existing notebook changes. If a dependency or network operation is
blocked, inspect the policy and request the smallest necessary permission;
do not disable restrictions or silently switch execution to the host.

## Training baseline

Before refactoring, inspect the supplied notebook and its saved MLflow result.
The reviewed run uses January 2024 Green Taxi data, filters durations to 1–60
minutes and distances to 0.1–100 miles, and trains a DictVectorizer plus linear
regression pipeline. Its recorded RMSE is **5.06885 minutes**. A registered
model version exists. This is a saved baseline, not evidence of a fresh rerun.

Joblib reports that multiprocessing is unavailable in this sandbox and falls
back to serial execution. Record that limitation when comparing run times.
The model uses completed trips and measured distance: present this as
historical replay, not a pickup-time ETA service.

## Next steps

1. Reproduce the notebook baseline, then extract reusable training code.
2. Track the training data with DVC and training runs/artifacts with MLflow.
3. Run taxi training in GitHub Actions; the Iris reference workflow is separate.
4. Serve the saved model and verify a real prediction request.
5. Connect request metrics to Prometheus/Grafana and prediction inputs to Evidently.

Keep command evidence under `audit/commands`, with execution location, chat ID,
purpose and results. Exclude credentials, private keys and login tokens.
Record architectural trade-offs alongside working commands for the presentation.
