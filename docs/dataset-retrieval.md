# Retrieve the taxi training data

## Download for local training

Run from the project root after `uv sync --locked`. These commands work on
macOS and Linux and need internet access. They preserve an existing input file;
its checksum is still checked. Stop if a command fails.

```sh
(
  set -eu
  mkdir -p data
  file=data/green_tripdata_2024-01.parquet
  if [ ! -e "$file" ]; then
    curl --disable --fail --silent --show-error --proto '=https' \
      --connect-timeout 10 --max-time 120 \
      --output "$file.part" \
      https://d37ci6vzurychx.cloudfront.net/trip-data/green_tripdata_2024-01.parquet
    uv run --locked python -c \
      'import hashlib, pathlib, sys; p=pathlib.Path(sys.argv[1]); expected="1512a953bed564ac68dcb622827424dfb4f68ad93c2a4572e50ef6ab0b09c1ad"; sys.exit(0 if hashlib.sha256(p.read_bytes()).hexdigest()==expected else "Dataset checksum mismatch; input not published.")' \
      "$file.part"
    mv "$file.part" "$file"
  fi
  uv run --locked python -c \
    'import hashlib, pathlib, sys; p=pathlib.Path(sys.argv[1]); expected="1512a953bed564ac68dcb622827424dfb4f68ad93c2a4572e50ef6ab0b09c1ad"; sys.exit(0 if hashlib.sha256(p.read_bytes()).hexdigest()==expected else "Dataset checksum mismatch.")' \
    "$file"
  printf 'Verified dataset: %s\n' "$file"
)
```

Then run `uv run --locked python -m src.train` to produce the local model before
starting the API or Compose stack. DVC has no configured shared remote here:
`dvc checkout` can restore a local cached copy, but is not a fresh download.
The remaining sections record the optional OpenShell-specific access setup.

## OpenShell source access

The public source is:

```text
https://d37ci6vzurychx.cloudfront.net/trip-data/green_tripdata_2024-01.parquet
```

Root-level DVC already tracks this dataset. Recovering it from the local cache
works, but that does not prove a new machine can download it. A fresh HTTPS
download was verified separately without overwriting `data/` or changing DVC.

## What OpenShell allows

On OpenShell **0.1.10**, the denial logs identified `/usr/bin/curl` with
`transparent_tcp_policy_denied`: the destination was absent from the policy.
The following entry was added under the existing `network_policies:` map:

```yaml
  taxi_january_2024_download:
    name: taxi-january-2024-download
    binaries:
      - path: /usr/bin/curl
    endpoints:
      - host: d37ci6vzurychx.cloudfront.net
        port: 443
        protocol: rest
        enforcement: enforce
        rules:
          - allow:
              method: GET
              path: /trip-data/green_tripdata_2024-01.parquet
          - allow:
              method: HEAD
              path: /trip-data/green_tripdata_2024-01.parquet
```

Only this executable, HTTPS host and file path are allowed by the new rule.
It grants no write methods and does not permit direct DVC or Python downloads.
The effective policy was compared before/after: filesystem, Landlock, Codex
sign-in, GitHub and attached-credential rules were unchanged. Revision 2 loaded
without a VM rebuild. No credentials were added.

## Repeat the fresh-download check

Run **inside OpenShell**, from any folder. This uses a new temporary directory
rather than the checkout or DVC cache. Stop if any command fails:

```sh
(
  set -eu
  umask 077
  download_dir=$(mktemp -d /tmp/taxi-retrieval.XXXXXX)
  file="$download_dir/green_tripdata_2024-01.parquet"
  /usr/bin/curl --disable --fail --silent --show-error --proto '=https' \
    --connect-timeout 10 --max-time 90 \
    --output "$file.part" \
    https://d37ci6vzurychx.cloudfront.net/trip-data/green_tripdata_2024-01.parquet
  printf '%s  %s\n' \
    '1512a953bed564ac68dcb622827424dfb4f68ad93c2a4572e50ef6ab0b09c1ad' \
    "$file.part" | sha256sum -c -
  mv "$file.part" "$file"
  printf 'Verified dataset: %s\n' "$file"
)
```

TLS verification remains enabled. Redirects are not followed. The file is
renamed from `.part` only after its checksum passes. Do not copy it over the
working dataset or change DVC metadata until the intended workflow is reviewed.

## Verified results

| Check | Result |
|---|---|
| Fresh external GET of the exact January file | HTTP 200; 1,362,284 bytes |
| SHA-256 | Exact match to the checksum in the command above |
| HEAD of the exact January file | HTTP 200 |
| HEAD of the February file on the same host | HTTP 403; OpenShell logged the path denial |
| OPTIONS on the January file | HTTP 403; OpenShell logged the method denial |
| Existing dataset and local Git changes | Original checksum, HEAD, status, staged and unstaged diffs unchanged by the policy/download test |

Temporary downloads can disappear. Repeat the command to obtain a new verified
copy. For first-time setup, place that copy at the `TAXI_DATA_PATH` configured
in `.env` only if the destination does not already exist. For an existing
workspace, retain the current dataset or recover it with DVC checkout.

## Keep the rule when rebuilding

The active rule is saved in the gateway. Applying it does not automatically
update a policy source file in Git. Merge this entry into the project's reviewed
base policy under `config/openshell/` before using that source to recreate the VM.
On the trusted Mac host, inspect/export the **base**, not the provider-composed
full policy, and lint before applying. Keep all existing rules and never put
credential values in that file. Do not give the VM gateway administration.

See the [OpenShell 0.1.10 policy workflow](https://docs.nvidia.com/openshell/v0.1.10/how-it-works/policies/manage-policies).

## Reproducibility limits

Fresh curl retrieval was verified in OpenShell and on the clean hosted runner
documented in the [CI evidence](demo-evidence.md#ci-tests-training-and-model-reload).
That hosted result covers its recorded commit, not every later revision.
Direct DVC/Python downloads remain unverified; use the approved curl acquisition
step, or review the executable and requests needed by another transport. DVC
metadata and the downloaded checksum must identify the same dataset before
training.
