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

## Open the development environment

If Jupyter and SSH already work, do not restart the sandbox or start another
relay. The commands below use this setup's names; Mac and Tart SSH aliases
are different.

### Physical Mac: OpenShell and Tart

Check the existing sandbox:

```sh
openshell --gateway openshell --workspace default sandbox get mle-week06
```

Only if stopped, start it:

```sh
openshell --gateway openshell --workspace default sandbox start mle-week06
```

The gateway and sandbox are background services. If the gateway itself is
unavailable, follow the OpenShell guide rather than creating another gateway.
If the Tart VM is not already running, open it from the Mac terminal:

```sh
tart run codex-vm --capture-system-keys --no-usb-accessories --no-audio
```

### Tart: verify SSH and open Codex Desktop

Clipboard sharing stays enabled as a deliberate workspace feature. It can mirror
host-copied secrets into Tart; use the Git guide's no-clipboard token-entry
instructions when handling a real token. No VM restart or clipboard change is
needed for this documentation update.

In Tart's terminal, test the complete relay route:

```sh
ssh develop-workspace 'hostname; pwd'
```

Expect hostname `mle-week06`; a working connection also means the relay is
running. For failures, use the linked SSH guide above. Keep its strict checks.

Open Codex Desktop in Tart, select the existing `develop-workspace` SSH
connection and open `/sandbox/mle-mlops-project`. A terminal SSH check alone
does not switch Desktop's execution environment. Ask Desktop to run
`hostname; pwd` and verify the sandbox name and project path.

### Physical Mac: optional VS Code editor

Install the Remote - SSH extension. Open the command palette with Cmd+Shift+P,
choose **Remote-SSH: Connect to Host…**, select **mle-week06**, then open
`/sandbox/mle-mlops-project`. With the `code` command installed:

```sh
code --new-window --remote ssh-remote+mle-week06 /sandbox/mle-mlops-project
```

Both editors work on the same remote files. If the VS Code integrated terminal
fails with `forkpty(3)`, the remote sandbox may be unable to allocate a
pseudo-terminal. On 2026-11-30, the `sandbox` user received permission denied
opening `/dev/ptmx` on `mle-week06`. The active `devpts` mount reported
`ptmxmode=000`, and `/dev/pts/ptmx` had no permissions. The kernel reported
zero PTYs in use out of a limit of 4,096. The OpenShell configuration or policy
responsible for these permissions has not been confirmed. The base filesystem
policy shared from the gateway does not list `/dev/ptmx` or `/dev/pts`, so
Landlock is a possible contributor. The devpts mount also reports
`ptmxmode=000`. Filesystem policy changes take effect on sandbox creation,
according to the [OpenShell policy guide](https://docs.nvidia.com/openshell/v0.1.10/how-it-works/policies/manage-policies).
Changing the VS Code shell or terminal profile does not grant remote PTY access.

Run commands without allocating a PTY from a separate terminal. For example,
from Tart use its `develop-workspace` SSH alias:

```sh
ssh develop-workspace 'cd /sandbox/mle-mlops-project && git status -sb'
```

On the Mac, use its configured `mle-week06` alias instead. The diagnostic commands
and results are recorded in `audit/commands/2026-11-30-vscode-pty-diagnosis.md`.

### Git and GitHub access

Follow [the Git setup](git-setup.md): Git operations run in this one OpenShell
checkout, using provider placeholders and an explicit repository-scoped HTTPS
policy. The real GitHub token stays in the trusted Mac's OpenShell credential
store. Push capability is deliberately granted; it is not a no-write boundary.
The live provider/policy, fresh-process authentication and GitHub safeguards
still need verification. No additional Mac publishing checkout/store is needed.

### Jupyter and project checks

Use the existing Jupyter browser session inside OpenShell and the notebook in
this checkout, not a separate Mac or Tart copy. Follow the OpenShell Jupyter
guide if it needs restarting; do not start a second server blindly.
No Docker API or monitoring services are needed for the initial training baseline.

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
model version exists. A headless replay of all 18 code cells produced RMSE 5.068856934804463
minutes twice. The small difference from the saved run remains unexplained;
see `audit/commands/2026-11-30-taxi-baseline-replay.md`.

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
