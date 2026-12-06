# Develop the taxi project in OpenShell

These instructions describe the original OpenShell workspace. Current cleanup
and presentation work runs on the Mac; the README covers local application setup.
Do not synchronize or overwrite either checkout automatically.

For remote development, use one checkout at `/sandbox/mle-mlops-project`. Codex on
the Mac is the chosen development interface, with commands executing in the
remote OpenShell workspace. VS Code and the optional Tart setup access the
same checkout.
The Mac host administers the gateway and keeps real credentials outside the
development sandbox. These boundaries depend on the configured policy, not
just the presence of a VM.

For SSH keys, hostname selection and connection errors, follow the
[OpenShell SSH guide](https://github.com/roygrssmn/openshell-dev-guide/blob/main/apps/ssh.md).
It covers the separate Mac relay and OpenShell host-key checks. Do not copy
private SSH files or tokens into this repository.

## Create a fresh MLOps environment

Use the [MLOps sandbox template](openshell-template.md)
for a separate new environment. It keeps the software-image recipe and
creation-time policy explicit, attaches no credentials, and does not replace
or synchronize either existing checkout.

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

The earlier `forkpty(3)` failure was traced to terminal-device access in the
sandbox filesystem policy. The repair and its verification are recorded below.
The optional VS Code terminal repair is also documented for future use.

For a command from a separate Mac terminal, use the configured SSH alias:

```sh
ssh mle-week06 'cd /sandbox/mle-mlops-project && git status -sb'
```

From Tart, use its `develop-workspace` alias. Command evidence is kept under
`audit/commands`.

### Git and GitHub access

Follow [the Git setup](git-setup.md). Local repository operations use normal
Git. Authenticated `ls-remote`, `fetch`, `pull` and `push` use
`sh scripts/git-with-openshell.sh <operation> <arguments>` inside OpenShell.
The helper successfully fetched and pushed the setup branch. The branch
histories were reconciled, and the helper, tests and `Agent.md` were published
to PR #2 through the script.

The developer enabled repository-content writes, PR creation and workflow-file
updates on the Mac-held token. These operations succeeded through the script,
including publication of the taxi CI workflow. See
[recorded token capabilities](git-setup.md#permissions-enabled-for-this-project).
The script does not yet support reading Actions results; token permission and
OpenShell API rules are separate requirements.

The provider design keeps the real GitHub token in the trusted Mac's OpenShell
credential store and supplies a placeholder to the workload. The successful
push verifies write access for the exercised repository and branch. It does
not independently verify token scope/storage, all effective policy grants,
provider delivery to every fresh process or GitHub branch safeguards. Record
those as unverified until their gateway or GitHub configuration is inspected.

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
see the taxi baseline replay evidence under `audit/commands`.

Joblib reports that multiprocessing is unavailable in this sandbox and falls
back to serial execution. Record that limitation when comparing run times.
The model uses completed trips and measured distance: present this as
historical replay, not a pickup-time ETA service.

## Next steps

1. Extract reusable training code and compare it with the reproduced baseline.
2. Track the training data with DVC and training runs/artifacts with MLflow.
3. Run taxi training in GitHub Actions and inspect its retained evidence.
4. Serve the saved model and verify a real prediction request.
5. Connect request metrics to Prometheus/Grafana and prediction inputs to Evidently.

Keep command evidence under `audit/commands`, with execution location, chat ID,
purpose and results. Exclude credentials, private keys and login tokens.
Record architectural trade-offs alongside working commands for the presentation.


## VS Code terminal: forkpty repair

The integrated terminal failed because the OpenShell filesystem policy did
not allow the VM's terminal devices. The fix adds `/dev/ptmx` and `/dev/pts`
to the existing `filesystem_policy.read_write` list. These are guest devices,
not Mac mounts. Keep the other filesystem and network restrictions.

This was tested first in disposable sandboxes. Because filesystem policy is
fixed at creation, `mle-week06` was recreated from the original tools image,
with its workspace restored from a private Mac backup. The sandbox name,
`/sandbox/mle-mlops-project` path, Git history and existing Mac-stored GitHub
credential attachment were preserved. The new SSH public host key was checked
against the authenticated gateway before updating Mac and Tart pins.

Verification passed: all 48,489 archived project files matched before this
documentation addition; the notebook edits and `codex-mac-host.md` were retained.
The actual VS Code integrated terminal ran `pwd` in this checkout. Python PTY
creation, VS Code's terminal library and a synthetic Jupyter kernel test passed.
Codex sign-in and the Git helper's read-only GitHub check also passed. No commit
or push was performed during the repair.

If the terminal fails again, reconnect VS Code, run **Developer: Reload Window**,
and open a new terminal. Do not grant all of `/dev`, enable user namespaces or
disable OpenShell isolation. Codex's inner `bwrap` restriction is separate;
keep its Full access setting scoped to remote execution inside OpenShell.

The temporary gateway image-import setting was restored to its original value.
A direct image-reference replacement passed stop/start with driver overrides
disabled. Use that route; an archive-imported test VM could not restart after
the temporary import setting was removed.
