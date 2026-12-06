# Create a fresh MLOps development VM

Run these administrative commands on the **Mac host**, from the project
root during initial setup. If your only checkout is inside OpenShell,
download the reviewed `config/openshell/mlops-template/policy.yaml` to a
private temporary Mac folder, preserving that relative path. Review it
there and run the commands from that folder; this is a staging copy, not
another editable checkout. Never copy gateway credentials into the VM.

This creates a separate environment, not a replacement or synchronized
copy of an existing checkout. Keep working environments intact.

## Choose the software image

The template needs an **OpenShell-compatible development image**. This is
the Linux software the VM starts with. It is not a backup of the current VM,
and the template does not install tools into it.

Reuse the reviewed image from your working OpenShell setup if it meets the
current project requirements. It needs Python and uv matching `pyproject.toml`,
Git, curl and the OpenShell runtime requirements. Include a separate Jupyter
server environment if you want notebooks, and Codex CLI only if you use it.
**Do not use this project's taxi API image as the sandbox image:** it serves
the application, rather than providing the full development environment.

Use a registry image pinned by digest where possible. A local tag must be
available to the gateway. If no suitable image exists, prepare and test one
first using [OpenShell's image and sandbox instructions](https://docs.nvidia.com/openshell/v0.1.10/how-it-works/sandboxes/overview).
Build a development image from a supported OpenShell base with the tools
listed above. Do not copy software or signed-in sessions from a live VM.
No ready-built image is supplied here; replace the placeholder below with
the actual image reference. Keep real keys and login sessions out of it.

## Register the template

Set `image_ref` to your prepared **container image reference** (for example,
a Docker-built image). This is an image name/tag or registry digest, not a
Dockerfile path. OpenShell uses its contents to prepare the native VM; it
does not mean your project runs as a Docker container.

For example, **if you have already built and made available** a suitable
image called `my-python-sandbox:1.0`, use:

```sh
image_ref='my-python-sandbox:1.0'
```

That name is an example, not an image provided by this repo. In the complete
command block below, replace `REPLACE_WITH_YOUR_PREPARED_IMAGE_REFERENCE`
with your actual reference. This placeholder is ordinary example text,
not an OpenShell credential placeholder and not an API key.

```sh
image_ref='REPLACE_WITH_YOUR_PREPARED_IMAGE_REFERENCE'
openshell --gateway openshell --workspace default sandbox template create mlops-python-v1 \
  --image "$image_ref" --cpu 2 --memory 4Gi \
  --label purpose=mlops --label template-version=v1 \
  --env JUPYTER_RUNTIME_DIR=/sandbox/.local/state/mlops/jupyter-runtime
openshell --gateway openshell --workspace default sandbox template get mlops-python-v1
```

This registers a recipe; it does not start a VM or Jupyter. CPU/RAM are
requested allocations. If the name already exists, inspect it; use a new
versioned name for a changed recipe.

## Review the policy and create a VM

[policy.yaml](../config/openshell/mlops-template/policy.yaml) allows Codex
sign-in, scoped uv package downloads, curl retrieval of the January 2024
dataset and Git reads of this repository. It does not grant Git push, PR
creation, remote MLflow, model APIs or telemetry access. Review the exact
executable paths against your image before applying it.

```sh
openshell policy lint config/openshell/mlops-template/policy.yaml
openshell --gateway openshell --workspace default sandbox create \
  --name mlops-development --template mlops-python-v1 \
  --policy config/openshell/mlops-template/policy.yaml \
  --approval-mode manual --no-auto-providers \
  --detach -- /bin/sh -c 'exec sleep infinity'
openshell --gateway openshell --workspace default sandbox list
openshell --gateway openshell --workspace default policy get mlops-development --full
```

Use a new sandbox name and run each command only after the previous one
succeeds. The `exec sleep infinity` part of **sandbox create** keeps the
main process alive without starting an application. `--detach` returns
you to the Mac terminal. The following `list` and `policy get` commands
only inspect state and policy. No credentials are attached automatically.

### Open a shell in the new VM

Wait for **Ready**, then run on the **Mac host**:

```sh
openshell --gateway openshell --workspace default sandbox exec mlops-development --tty -- /bin/bash
```

This opens a separate shell because the main process above only sleeps.
Inside that shell, check where you are and which tools the image contains:

```sh
pwd
command -v python3 uv git
```

You are now running commands **inside OpenShell**, not on the Mac. Import
or clone your project once and change into its folder before installing
its locked dependencies. Type `exit` to leave this shell; the keep-alive
process and VM continue running.

Follow the project README for its locked dependency setup. Before starting
notebooks, prepare two things: a JupyterLab server environment and a kernel
using the project's Python environment. Prefer including JupyterLab in the
reviewed image; installing it later needs narrowly approved package access
for the actual installer. Reuse prepared environments rather than reinstalling.
See the public [JupyterLab installation guide](https://jupyterlab.readthedocs.io/en/stable/getting_started/installation.html).

Inside the project folder in the VM, after its locked install, register its
kernel:

```sh
uv run --locked python -m ipykernel install --user \
  --name mlops-development --display-name 'MLOps development'
```

Activate the separate Jupyter server environment supplied by your image,
then start it from the project folder:

```sh
mkdir -p "$JUPYTER_RUNTIME_DIR"
chmod 700 "$JUPYTER_RUNTIME_DIR"
jupyter lab --ip=127.0.0.1 --port=8888 --no-browser \
  --ServerApp.port_retries=0 --ServerApp.root_dir="$PWD"
```

Keep token authentication enabled and leave that server terminal open.
In another **Mac host** terminal, run:

```sh
openshell --gateway openshell --workspace default forward service mlops-development \
  --target-port 8888 --local 127.0.0.1:18888
```

Open `http://127.0.0.1:18888/login` on the Mac and use the token from the
server output. Do not commit or share the token. Select **MLOps development**
as the notebook kernel. Installing Jupyter or setting its runtime directory
does not start its server. Existing SSH aliases in [the connection guide](openshell-setup.md)
refer to the older environment; configure a separate alias for the new VM.

Keep real tokens on the Mac host. Credential attachments are a separate,
reviewed step; none are added here. Test permitted downloads, unrelated
blocked requests and the project tests before normal use. Never add Mac
home mounts, host Docker sockets or forwarded host SSH agents.

Policy lint passed with OpenShell 0.1.10. No template or VM was created;
the chosen image still needs a boot and workload check.
