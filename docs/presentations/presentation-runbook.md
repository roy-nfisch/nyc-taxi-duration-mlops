# Presentation runbook

The presentation uses Arial, white body slides, black headings and orange emphasis capturing Neue Fische colors.

## Presentation files

Keep both final files beside this runbook in `docs/presentations/`:

- [Final PowerPoint with click-to-reveal animations](nyc-taxi-duration-mlops.pptx)
- [Final PDF: visible slides only](nyc-taxi-duration-mlops.pdf)

Use the PowerPoint for animations and the four hidden reference slides. The PDF
contains only the 17 visible slides, with each slide's complete static state.
Earlier PowerPoint drafts have been removed from this folder.

## Speaking plan

Example timing: 10 minutes, excluding questions and the optional appendix.
Speaker notes contain cues, sources and the limits of each claim.

| Slides | Section | Time |
|---|---|---|
| 1–6 | MLOps: service, reproducibility, evaluation, monitoring and summary | 4 minutes |
| 7–17 | Development environment, YAML approvals and example, project-specific diagram, reaction and thank you | 6 minutes |
| 18–21 | Hidden command and configuration references | Outside the timed talk |

## Audience pauses and animations

Start the PPTX in **Slide Show**, not the editor. Click or press Right to reveal
the next step. There is no automatic slide advance. The final deck uses varied
animation timings, not one fixed fade duration. The click counts below follow
the saved PowerPoint animation sequence; rehearse it before presenting.

| Slide | Pause and reveal |
|---|---|
| 2 | Five clicks introduce the service, example and inputs. No audience question. |
| 3 | Three clicks add the training run, artifact and API, with their arrows. The explanation appears with the final step. |
| 4 | Two clicks introduce the model comparison and metric explanation. |
| 5 | Four clicks compare service health with sample drift and explain the accuracy limitation. |
| 6 | Five clicks summarize the MLOps work before introducing OpenShell. |
| 7 | Orange development-environment divider. |
| 8 | Four clicks introduce the permission choices. |
| 9 | Three clicks reveal Mac, sandbox connection and the scope qualification. |
| 10 | Five clicks add request, rule, destination, DENIED and the explanation below. |
| 11 | Six clicks explain writing, reviewing and approving complete YAML policies, then applying and verifying them. |
| 12 | Two clicks explain the allowed GET route and executable scope in the YAML example. |
| 13 | Five clicks explain the placeholder, gateway, GitHub and usable push permission. |
| 14 | Nine clicks explain what the sandbox protects and which risks still need review. |
| 15 | Six clicks show the Codex/Tart client and OpenShell taxi sandbox. |
| 16 | Two clicks introduce the thumbs up/down choices: are the controls worth the setup for a local hobby project? |
| 17 | Thank the audience. The official OpenShell mark opens its documentation. |

## When to use the backup slides

Normally, finish at the thank-you slide. Four hidden slides are practical references:

- Slide 18: open the OpenShell terminal visualization and configured SSH shell.
- Slide 19: an annotated DeepL credential-profile example. It is a reference,
  not part of the taxi service or an instruction to apply it to this sandbox.
- Slide 20: lint, apply and inspect a complete reviewed YAML policy.
- Slide 21: enter a new provider token privately on the trusted Mac and attach it.

CLI syntax was checked against installed `--help`; no live policy or credential
changes were performed. The provider example assumes the reviewed profile is
already imported and the provider record does not exist. Keep host agents
inactive during real-token entry, avoid shared clipboard exposure and never
enter a real token in chat or inside the sandbox. Do not execute admin commands
as a live presentation demonstration.

Explain the counts separately: 41,908 rows trained the model and serve as the
drift reference. The held-out test contains 10,478 rows. The drift report uses
200 saved rides sent through the API. RMSE weights larger misses more strongly
and reports error in minutes; it is not MAE. We recorded it without a pass/fail
quality limit. The new local evaluation reports MAE 3.448/RMSE 5.069 minutes,
versus baseline MAE 6.442/RMSE 8.759 minutes. The baseline uses only the training
average. Keep these new local figures distinct from the earlier hosted CI run.
No additional records were removed and no served model was replaced.

Select the relevant hidden slide from PowerPoint's slide navigator when needed.
They are supporting evidence, not extra material to present in the timed talk.

## Prepare before presenting

Run from the prepared Mac checkout with Docker Desktop running. Keep the existing
data and model; do not download or retrain during the presentation.

```sh
test -f data/green_tripdata_2024-01.parquet
test -f models/taxi-duration.skops
docker compose ps
curl --fail --silent --show-error http://127.0.0.1:8000/health
```

Stop if a check fails. Follow the [README](../../README.md#run-with-docker) if the
stack needs starting. Check port availability before starting services. The
[monitoring guide](../taxi-monitoring.md) covers bootstrap and diagnostics.

Open these pages before sharing the screen:

- Prediction form: <http://127.0.0.1:8000/>
- Grafana: <http://127.0.0.1:3000/d/taxi-monitoring>
- Evidently: <http://127.0.0.1:8081/>
- [Reviewed CI run](https://github.com/roy-nfisch/nyc-taxi-duration-mlops/actions/runs/47191863517)

Grafana needs a time range containing the replay. The saved screenshot uses a
three-hour window. A newly opened short window can have no recent traffic.

## Short live demonstration

1. In the form, select Central Harlem North (42), Central Park (43) and 2.5 miles.
2. Select **Predict duration**. Explain that measured distance makes this a
   completed-trip replay. The recorded screenshot shows 12.51 minutes; the
   current value depends on the loaded model.
3. If useful, show Grafana's request counter. Allow time for the Prometheus
   scrape. This shows a request reached the service, not that its estimate is
   accurate. Additional requests make the counter differ from the screenshot.
4. Return to the deck for the recorded MLflow and Evidently evidence. A new
   request does not automatically regenerate the static Evidently report.

Optional terminal request, using the same API as the form:

```sh
curl --fail --silent --show-error http://127.0.0.1:8000/predict \
  -H 'Content-Type: application/json' \
  -d '{"PULocationID":42,"DOLocationID":43,"trip_distance":2.5}'
```

Show OpenShell through the architecture and decision diagrams. Live policy,
credential or SSH configuration changes are not part of this demo. Avoid sharing
private terminals, tokens, clipboard contents or administrative exports.

## If a live page is unavailable

Use the embedded screenshots and [evidence notes](../demo-evidence.md). Identify
them as recorded results. Do not spend the presentation troubleshooting or
claim an unavailable live check succeeded.

The CI evidence covers `main` commit `a11c6d5`; the local MLflow screenshot is a
separate clean-onboarding run. Neither claim proves continuous monitoring or an
enforced model-quality gate. Rehearsal and final timing remain to be done.
