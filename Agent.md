# Local engineering guide

Treat this as a software engineering project that ships a model. Keep the code small, readable, and repeatable.

- Verify the taxi notebook baseline before refactoring. Keep training, serving, and monitoring separate, with clear inputs and outputs. Use classes where they clarify responsibilities or own state; use functions for simple transformations.
- Use the newest stable Docker image versions when adding or updating the stack. Verify official release information, pin explicit version tags, and keep taxi images, Python settings and CI tooling aligned. Keep the Python image in the declared project series; validate lockfile and model compatibility when upgrading that series. Do not silently retain outdated pins or select prereleases.
- Use the locked Python environment locally and in CI. Track training data with DVC and record training settings, metrics, and model artifacts in MLflow. Keep credentials and generated artifacts out of Git.
- Verify each handoff: train from the versioned data, load the saved model, make a real API request, and check that the request reaches monitoring. Service health, data drift, and model accuracy are different checks.
- Describe the taxi demo as historical replay: measured trip distance is not available at pickup.
- Capture working commands, test results, and trade-offs as we go. Do not commit or push without an explicit request.


## Git and GitHub

- For this project, use normal Git for local repository operations and `scripts/git-with-openshell.sh` for authenticated Git transport. Every code publication, including updates to existing PR branches, must use the script. If the script fails, stop the network operation and report the error without credentials.
- Current cleanup and presentation work uses the Mac checkout named `nyc-taxi-duration-mlops`. The original OpenShell checkout at `/sandbox/mle-mlops-project` is a separate development environment: do not synchronize or overwrite it automatically. Ordinary local commands such as `git status`, `git diff`, `git add` and `git commit` use normal Git. Commit or push only after an explicit user request; review the intended files and commit history first. Authenticated Git transport retains the OpenShell-only rules below until separately reviewed.
- Run authenticated Git operations inside OpenShell with `sh scripts/git-with-openshell.sh {ls-remote|fetch|pull|push} ...`. Use this script rather than plain network Git commands, GUI Push buttons or GitHub-plugin code writes. Do not bypass its credential/TLS checks or print tokens, placeholders or authorization headers. If it fails, report the error without exposing credentials; do not switch authentication paths automatically.
- Use only the OpenShell Git script for GitHub access in this project. Do not call the GitHub-Codex integration, including for repository context, issues, PR creation, PR metadata or reviews. The script supports Git transport operations; if a requested GitHub action is unsupported, report that limitation instead of switching integrations.
- Push only the explicitly requested, reviewed commits to the intended work branch. Do not recreate a deleted branch, publish unwanted ancestor commits, force-push, merge or deploy without the corresponding explicit request.
- Run the helper's synthetic tests after changing `scripts/git-with-openshell.sh` or its tests, before committing that change. Use `uv run --locked pytest tests/security -m security`. For application or notebook changes, run the relevant project tests.

## Python design and testing

- Use native pytest functions, function-scoped fixtures, tmp_path, plain assertions and pytest.raises/approx. Parametrize independent cases; keep sequential calls together when ordering is the behavior. Run Ruff checks/formatting on tests and keep imports at module scope.
- Give every test function or method a concise one- or two-line docstring describing the behavior and expected outcome.
- Apply real pytest category annotations directly to each test function or method so every test shows its classification. Register markers in pyproject.toml and select with `-m`. Give each test a unit or integration marker. Mark security and MLflow checks explicitly. Keep descriptive test names.
- Classify isolated transformations and in-memory configuration checks as unit tests. Classify filesystem, CLI, serialization and tracking-store checks as integration tests.
- Load non-secret deployment settings from .env, process variables or explicit CLI options at the application boundary. Keep .env and local variants ignored; track .env.example. Require configured input/output paths and keep real credentials in OpenShell providers.
- Pass validated settings and dependencies into library code. Keep only the dataset schema and reviewed baseline algorithm defaults in code. Record actual experiment settings with each tracked run.
- Use existing libraries for their responsibilities. Add an application adapter only when it owns project-specific behavior or lifecycle. Document class responsibilities, input/output contracts, units and failure behavior.
- Keep README instructions concise. Put operational detail in focused guides, and keep ticket IDs, private machine paths and temporary experiment locations in Jira or the local audit.

### Approved PR client

- Use `sh scripts/git-with-openshell.sh pr-list` for PR metadata. For explicitly requested PR creation, use `pr-create --head BRANCH --base main --title TITLE --body-file FILE`. These commands call the fixed-repository REST API through `gh`; do not use `gh pr create`, GraphQL, direct clients or the GitHub-Codex integration. Git transport still uses this same wrapper.
- The Mac holds the real token. The client accepts only the injected placeholder. If GitHub denies PR access, stop and ask the developer to review the token permission on GitHub; never request a real token inside the VM. Creating a PR can trigger CI; do not create, merge or publish without the corresponding user request.
