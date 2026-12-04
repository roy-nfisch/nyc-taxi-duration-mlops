# Model evaluation

Evaluation on 4 December 2026 using the staged January 2024 data, existing
cleaning rules and the existing 80/20 split (seed 42). This fits the existing
pipeline in memory. It does not replace the API model or update an MLflow run.

## Does the model beat a simple guess?

The baseline always predicts **13.58 minutes**, the average duration in the
training set. Both candidates use the same 10,478 held-out test rides. The
baseline does not learn from the test targets.

| Candidate | MAE (minutes) | RMSE (minutes) |
|---|---:|---:|
| Always predict the training average | 6.442 | 8.759 |
| Existing linear-regression pipeline | 3.448 | 5.069 |

MAE means the model misses by about **3.45 minutes on average**. RMSE gives
larger misses more weight and stays in minutes. The model beats this baseline
on both measures. We have not set an acceptable-error threshold, compared all
possible baselines or demonstrated performance on a later month.

## What did the largest errors show?

The report keeps every test prediction, including negative values. Source row
numbers below are zero-based positions in the original parquet file.

| Source row | Distance (miles) | Actual minutes | Predicted minutes | Absolute miss |
|---|---:|---:|---:|---:|
| 22129 | 41.90 | 50.77 | 98.78 | 48.02 |
| 1683 | 6.80 | 52.15 | 10.27 | 41.88 |
| 839 | 2.50 | 54.98 | 13.24 | 41.74 |
| 23002 | 2.84 | 49.23 | 9.20 | 40.04 |
| 21492 | 2.95 | 52.52 | 14.46 | 38.05 |

Eighteen of the largest 20 errors underestimate duration. Many have a short
distance and long duration. Traffic or waiting could explain these records;
this inspection cannot establish their cause or label them invalid. The largest
overprediction covers 41.9 miles in 50.77 minutes, which is not an obviously
impossible record. The current model may struggle with these patterns.

The largest 20 misses account for **9.09% of total squared error**. Three test
predictions are negative: approximately -0.67, -10.36 and -2.89 minutes. Linear
regression does not enforce positive outputs. We retain those failures in the
metrics rather than clip them or discard their source rows.

## Small data inspection

- Raw: 56,551 rows. Prepared: 52,386. Existing rules exclude 4,165 rows.
- Existing inclusive bounds: 1–60 minutes and 0.1–100 miles.
- 2,178 rows fall outside the duration bounds; 3,385 outside distance bounds.
  These counts overlap and must not be added together.
- Neither calculated duration nor distance has missing values in this file.
- Prepared median duration: 11.5 minutes. The 95th percentile is 30.65 minutes,
  and the 99th is 46 minutes.

No additional records were removed. Large errors are investigation candidates,
not an exclusion rule. If we tune the model or rules after inspecting these
test results, use a validation split and reserve fresh test data for the final
assessment. Measured distance still makes this a completed-trip replay task.

## Repeat the evaluation

From the project root, with the usual `.env` and staged data:

```sh
uv run --locked python -m src.evaluate \
  --data-path data/green_tripdata_2024-01.parquet \
  --output-dir monitoring/output/evaluation-review
```

Use a new output directory for each run. The command refuses to overwrite an
existing directory. The model path in the training settings is never written.
Outputs are `metrics.json`, `test_errors.csv` and `largest_errors.csv`; generated
reports stay ignored by Git. The reviewed run is saved locally under
`monitoring/output/evaluation-20261204/`.

Input SHA-256:
`1512a953bed564ac68dcb622827424dfb4f68ad93c2a4572e50ef6ab0b09c1ad`.
Exact metric values are in the generated JSON. Small numeric differences across
platforms are possible. This is new local evidence, separate from the retained
hosted CI workflow described in the [CI guide](taxi-ci.md).
