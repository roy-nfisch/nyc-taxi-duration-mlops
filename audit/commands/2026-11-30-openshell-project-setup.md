# MLOps project setup inside OpenShell

## Resume after SSH guide review

Locked sync passed (212 installed packages checked), with 18 executed cells, no saved notebook errors and the January 2024 green taxi file present. Existing notebook and ignore-file changes preserved.

Baseline inspection (read-only SQLite connection):

```sh
ssh -o BatchMode=yes mle-week06 'cd /sandbox/mle-mlops-project && .venv/bin/python -' <<'PY'
import json
import sqlite3
from pathlib import Path

notebook = json.loads(Path("01-train-ml-model.ipynb").read_text())
for number, cell in enumerate(notebook["cells"], 1):
    source = "".join(cell.get("source", []))
    if cell["cell_type"] == "code" and any(word in source for word in ("year =", "features =", "def preprocess", "Pipeline(", "create_model_version")):
        print(f"Cell {number}:\n{source}")
db = sqlite3.connect("file:mlflow.db?mode=ro", uri=True)
print("Saved evaluation:", db.execute("SELECT key, value, run_uuid FROM metrics WHERE key = 'rmse' ORDER BY timestamp DESC LIMIT 3").fetchall())
print("Registered versions:", db.execute("SELECT name, version FROM model_versions ORDER BY version DESC LIMIT 3").fetchall())
print("Jupyter installed:", Path(".venv/bin/jupyter").exists())
PY
```

Mac host command:

```sh
ssh -o BatchMode=yes -o ConnectTimeout=15 mle-week06 'cd /sandbox/mle-mlops-project && git status -sb && uv sync --locked && .venv/bin/python -c "import json; from pathlib import Path; n=json.loads(Path(\"01-train-ml-model.ipynb\").read_text()); print(\"Executed cells:\",sum(c.get(\"execution_count\") is not None for c in n[\"cells\"] if c[\"cell_type\"]==\"code\")); print(\"Errors:\",[(i+1,o.get(\"ename\")) for i,c in enumerate(n[\"cells\"]) for o in c.get(\"outputs\",[]) if o.get(\"output_type\")==\"error\"]); print(\"Data files:\",[p.name for p in Path(\"data\").glob(\"*.parquet\")])"'
```

Chat ID: `01a21d47-7197-7fb2-b890-f0b3538a517a`

Purpose: reuse or prepare the taxi MLOps checkout inside the existing `mle-week06` OpenShell workspace. Keep credentials on their existing approved side of the boundary. No commits.

Tart verification to run manually:

```sh
ssh develop-workspace 'hostname; pwd'
```

If Tart uses a different configured Host alias, substitute it; the Mac alias is `mle-week06`. Expected hostname: `mle-week06`.

Mac host command (read-only remote inventory):

```sh
ssh -o BatchMode=yes -o ConnectTimeout=15 mle-week06 'hostname; pwd; ls -la /sandbox; command -v uv; command -v python3; command -v git; command -v jupyter'
```

Inventory found an existing checkout at `/sandbox/mle-mlops-project`, uv, Python and Git. Jupyter is not on the default PATH; the final command returned nonzero for that lookup. No clone needed.

The existing checkout has user changes to `.gitignore` and the notebook, and generated data/MLflow storage. Preserve them. Remote Agent.md matches the local engineering guidance. MLflow 3.17.2 and Evidently 0.7.23 imported; joblib reported serial fallback because multiprocessing is restricted. Python is 3.13.18, uv 0.13.9.

```sh
ssh -o BatchMode=yes mle-week06 'cd /sandbox/mle-mlops-project && git status -sb && git remote -v && git log -1 --oneline && ls -a && for f in AGENTS.md Agent.md; do if test -f "$f"; then cat "$f"; fi; done && uv --version && python3 --version && test -d .venv && .venv/bin/python -c "import mlflow, evidently, dvc; print(\"MLflow\", mlflow.__version__); print(\"Evidently\", evidently.__version__)"'
```

Locked environment setup and read-only notebook inspection:

```sh
ssh -o BatchMode=yes mle-week06 'cd /sandbox/mle-mlops-project && uv sync --locked && .venv/bin/python -c "import json; from pathlib import Path; n=json.loads(Path(\"01-train-ml-model.ipynb\").read_text()); print(\"Executed code cells:\", sum(c.get(\"execution_count\") is not None for c in n[\"cells\"] if c[\"cell_type\"]==\"code\")); print(\"Saved errors:\", [(i+1,o.get(\"ename\"),o.get(\"evalue\")) for i,c in enumerate(n[\"cells\"]) for o in c.get(\"outputs\",[]) if o.get(\"output_type\")==\"error\"]); print(\"Local data:\", [p.name for p in Path(\"data\").glob(\"*.parquet\")])" && git diff --stat && git diff --check'
```
