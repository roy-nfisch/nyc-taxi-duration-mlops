# Test conventions

Group tests by the behavior they protect: training, serving, monitoring, CI and
Git/OpenShell security. Keep shared feature-contract checks at the suite root.
Use native pytest functions, plain assertions, `pytest.raises` and `pytest.approx`;
`unittest.mock` remains useful for replacing a specific boundary.

- Give each test a descriptive `test_...` name and a one- or two-line behavioral
  docstring. State only guarantees that its assertions actually check.
- Put setup, the operation and its assertions in readable blocks. Use normal
  Python spacing and module-level imports, with Ruff formatting/import sorting.
- Apply `unit` or `integration` directly to every test. In-memory transformations
  and configuration are unit tests; files, CLI processes, HTTP and tracking stores
  are integration tests. Add `security` for actual trust or disclosure boundaries
  and `mlflow` when a test exercises a real MLflow run/store.
- Use function-scoped fixtures and `tmp_path` for isolation. Share small domain
  builders in that folder's `conftest.py`; avoid global fixtures that train models
  or start services for unrelated tests.
- Parametrize independent input cases, with readable IDs where values are opaque.
  Keep sequential operations together when their ordering is the behavior tested,
  such as experiment reuse or metrics scraped twice.
- Test real collaboration at integration boundaries. Mock only the boundary under
  investigation, and ensure the test fails for the intended reason. A claimed
  skipped operation needs an observable sentinel, not just empty output.

The prediction form checks use Node to execute the shipped JavaScript with a
small DOM/network harness, including one real HTTP prediction through recording
and metrics. They skip explicitly if Node is missing. Browser rendering and
accessibility still need a host check.

The monitoring end-to-end test runs both command-line subcommands through a real
local HTTP server, SQLite and Evidently. Prometheus scraping and Grafana rendering
require the separate Docker rehearsal. Git/PR security tests use fake executables
or mocked requests and synthetic credentials; they make no GitHub request.

```sh
uv run --locked ruff check tests
uv run --locked ruff format --check tests
uv run --locked pytest
uv run --locked pytest -m unit
uv run --locked pytest -m integration
uv run --locked pytest -m security
uv run --locked pytest -m mlflow
```

Prefer assertions that detect plausible regressions over a target test count or
coverage percentage. Keep one complete handoff scenario and focused boundary
checks; replace redundant setup rather than duplicating the full workflow.
