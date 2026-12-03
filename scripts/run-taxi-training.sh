#!/usr/bin/env bash
# Run from the repository root with a fresh output directory and explicit paths.
set -euo pipefail

: "${TAXI_CI_OUTPUT_DIR:?Set a new directory for the CI evidence}"
: "${TAXI_DATA_PATH:?Set the checksum-verified parquet path}"
: "${TAXI_DVC_FILE:?Set the versioned DVC metadata path}"
: "${TAXI_MODEL_PATH:?Set the output model path}"
: "${MLFLOW_PORT:?Set an unused localhost port}"
: "${MLFLOW_EXPERIMENT_NAME:?Set the CI experiment name}"

# Require a fresh directory so reruns cannot overwrite an existing tracking store.
mkdir "$TAXI_CI_OUTPUT_DIR"
export MLFLOW_TRACKING_URI="http://127.0.0.1:$MLFLOW_PORT"
uv run --locked python -m src.check_training --env-file .env.example \
  --dvc-file "$TAXI_DVC_FILE" --data-only

# Launch directly with the locked interpreter so signals reach the MLflow CLI.
training_python=$(uv run --locked python -c 'import sys; print(sys.executable)')
"$training_python" -c 'import os, socket; s = socket.socket(); s.bind(("127.0.0.1", int(os.environ["MLFLOW_PORT"])))'
# This workflow logs synchronous training; background MLflow jobs are unused.
MLFLOW_SERVER_ENABLE_JOB_EXECUTION=false "$training_python" -m mlflow server \
  --host 127.0.0.1 --port "$MLFLOW_PORT" --workers 1 \
  --backend-store-uri "sqlite:///$TAXI_CI_OUTPUT_DIR/mlflow.db" \
  --serve-artifacts --artifacts-destination "$TAXI_CI_OUTPUT_DIR/mlartifacts" \
  > "$TAXI_CI_OUTPUT_DIR/mlflow-server.log" 2>&1 &
mlflow_pid=$!
cleanup() {
  kill "$mlflow_pid" 2>/dev/null || true
  for attempt in {1..5}; do
    kill -0 "$mlflow_pid" 2>/dev/null || break
    sleep 1
  done
  pkill -KILL -P "$mlflow_pid" 2>/dev/null || true
  kill -KILL "$mlflow_pid" 2>/dev/null || true
  wait "$mlflow_pid" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

ready=false
for attempt in {1..60}; do
  kill -0 "$mlflow_pid" 2>/dev/null || break
  if curl --disable --fail --silent --max-time 2 "$MLFLOW_TRACKING_URI/health" > /dev/null; then
    ready=true
    break
  fi
  sleep 1
done
if [[ "$ready" != true ]]; then
  echo 'MLflow did not become ready; inspect mlflow-server.log.' >&2
  exit 1
fi

# Read the tracked template, never a developer's private .env file.
uv run --locked python -m src.train --env-file .env.example \
  > "$TAXI_CI_OUTPUT_DIR/metrics.json"
uv run --locked python -m src.check_training --env-file .env.example \
  --metrics "$TAXI_CI_OUTPUT_DIR/metrics.json" \
  --retained-database "$TAXI_CI_OUTPUT_DIR/mlflow.db" \
  --dvc-file "$TAXI_DVC_FILE" \
  --output "$TAXI_CI_OUTPUT_DIR/verification.json"
