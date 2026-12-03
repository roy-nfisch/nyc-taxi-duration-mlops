"""Prepare the local monitoring stack and serve its generated Evidently report."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from time import monotonic, sleep, time
from typing import Callable

import requests
from pydantic import AnyHttpUrl, BaseModel, ConfigDict, Field, model_validator

from src.config import (
    MonitoringSettings,
    TrainingSettings,
    load_environment,
    load_replay_settings,
)
from src.monitoring.replay import replay
from src.monitoring.reporting import generate_report


class BootstrapSettings(BaseModel):
    """Explicit bootstrap endpoint, readiness deadline and report listener settings."""

    model_config = ConfigDict(frozen=True, extra="forbid")
    grafana_url: AnyHttpUrl
    prometheus_url: AnyHttpUrl
    host: str = Field(min_length=1)
    port: int = Field(ge=1, le=65535)
    timeout_seconds: float = Field(gt=0, le=600, allow_inf_nan=False)

    @model_validator(mode="after")
    def reject_url_secrets(self):
        for url in (self.prometheus_url, self.grafana_url):
            if url.username or url.password or url.query or url.fragment:
                raise ValueError(
                    "Service URLs must not contain credentials, query or fragment."
                )
        return self


def wait_for_value(
    read: Callable[[], float],
    expected: Callable[[float], bool],
    timeout: float,
    label: str = "Prometheus metrics",
) -> float:
    """Wait for a real scrape value; connection/readiness errors never count as success."""
    deadline = monotonic() + timeout
    while True:
        try:
            value = read()
            if expected(value):
                return value
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError):
            pass
        if monotonic() >= deadline:
            raise TimeoutError(f"{label} did not become ready before the deadline.")
        sleep(min(1, max(0, deadline - monotonic())))


def populate(
    training: TrainingSettings,
    monitoring: MonitoringSettings,
    settings: BootstrapSettings,
) -> dict:
    """Warm up metrics, verify sampled replay traffic, then generate an actual report.

    A small initial batch establishes histogram/counter samples before the full
    batch so Grafana rate panels have a baseline. Failure prevents report serving.
    """
    with requests.Session() as session:

        def query(expression):
            response = session.get(
                str(settings.prometheus_url).rstrip("/") + "/api/v1/query",
                params={"query": expression},
                timeout=monitoring.timeout_seconds,
                allow_redirects=False,
            )
            response.raise_for_status()
            payload = response.json()
            if payload.get("status") != "success":
                raise ValueError("Prometheus query failed.")
            return float(payload["data"]["result"][0]["value"][1])

        started = time()
        wait_for_value(
            lambda: query(
                '(up{job="taxi-api"} == 1) and '
                f'(timestamp(up{{job="taxi-api"}}) >= {started})'
            ),
            lambda value: value == 1,
            settings.timeout_seconds,
        )
        selector = 'taxi_http_requests_total{job="taxi-api",method="POST",route="/predict",status="200"}'
        counter = (
            f"sum({selector} and (timestamp({selector}) >= {started})) or vector(0)"
        )
        baseline = query(counter)
        replay(training, monitoring.model_copy(update={"replay_rows": 5}))
        wait_for_value(
            lambda: query(counter),
            lambda value: value >= baseline + 5,
            settings.timeout_seconds,
        )
        replay(training, monitoring)
        wait_for_value(
            lambda: query(counter),
            lambda value: value >= baseline + 5 + monitoring.replay_rows,
            settings.timeout_seconds,
        )
        wait_for_value(
            lambda: query('taxi_prediction_recording_failures_total{job="taxi-api"}'),
            lambda value: value == 0,
            settings.timeout_seconds,
        )

        def dashboard_ready():
            response = session.get(
                str(settings.grafana_url).rstrip("/")
                + "/api/dashboards/uid/taxi-monitoring",
                timeout=monitoring.timeout_seconds,
                allow_redirects=False,
            )
            response.raise_for_status()
            return int(
                response.json().get("dashboard", {}).get("uid") == "taxi-monitoring"
            )

        wait_for_value(
            dashboard_ready,
            lambda value: value == 1,
            settings.timeout_seconds,
            label="Grafana dashboard",
        )
    return generate_report(training, monitoring)


def report_server(report: Path, host: str, port: int) -> ThreadingHTTPServer:
    """Serve only the generated HTML, without exposing SQLite or directory listings."""
    content = report.read_bytes()

    class ReportHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/health":
                self.send_response(200)
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"OK")
                return
            if self.path not in ("/", "/index.html"):
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, format, *args):
            pass

    return ThreadingHTTPServer((host, port), ReportHandler)


def main() -> None:
    """Load process settings, populate once and keep the report available in the browser."""
    values = load_environment(None)
    training, monitoring = load_replay_settings(None, values)
    settings = BootstrapSettings(
        grafana_url=values["TAXI_GRAFANA_URL"],
        prometheus_url=values["TAXI_PROMETHEUS_URL"],
        host=values["TAXI_REPORT_HOST"],
        port=values["TAXI_REPORT_PORT"],
        timeout_seconds=values["TAXI_BOOTSTRAP_TIMEOUT_SECONDS"],
    )
    summary = populate(training, monitoring, settings)
    print(json.dumps(summary), flush=True)
    with report_server(Path(summary["html"]), settings.host, settings.port) as server:
        server.serve_forever()


if __name__ == "__main__":
    main()
