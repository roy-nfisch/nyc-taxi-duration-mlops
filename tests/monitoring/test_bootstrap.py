"""Verify automatic bootstrap orchestration, readiness failures and report exposure."""

import threading
from unittest.mock import patch

import pytest
import requests

from src.bootstrap.monitoring import (
    BootstrapSettings,
    populate,
    report_server,
    wait_for_value,
)


@pytest.mark.unit
def test_readiness_failure_does_not_count_as_success():
    """Reject absent or unhealthy scrape evidence instead of declaring bootstrap ready."""
    with pytest.raises(TimeoutError):
        wait_for_value(lambda: 0, lambda value: value == 1, 0)
    with pytest.raises(TimeoutError):
        wait_for_value(
            lambda: (_ for _ in ()).throw(requests.ConnectionError()), bool, 0
        )


@pytest.mark.integration
def test_bootstrap_waits_for_collected_traffic_before_generating_report(monitoring_run):
    """Ignore previous-process metrics and require sampled batches/dashboard before generating reports."""
    training, monitoring = monitoring_run
    settings = BootstrapSettings(
        prometheus_url="http://prometheus:9090",
        grafana_url="http://grafana:3000",
        host="localhost",
        port=8080,
        timeout_seconds=5,
    )
    observed = iter([0, 5, 13, 0])
    events = []

    def get(*args, **kwargs):
        if "/api/dashboards/" in args[0]:
            events.append(("dashboard",))
            response = requests.Response()
            response.status_code = 200
            response._content = b'{"dashboard":{"uid":"taxi-monitoring"}}'
            return response
        expression = kwargs["params"]["query"]
        if "up{" in expression:
            value = 1
        elif "taxi_http_requests_total" in expression:
            # A fresh UP sample can coexist with the old process's count of 205.
            # Counter freshness must be checked independently of UP freshness.
            value = next(observed) if "timestamp(" in expression else 205
        else:
            value = next(observed)
        events.append(("scrape", value))
        response = requests.Response()
        response.status_code = 200
        response._content = (
            '{"status":"success","data":{"result":[{"value":[0,"'
            + str(value)
            + '"]}]}}'
        ).encode()
        return response

    def send(training_settings, replay_settings):
        events.append(("replay", replay_settings.replay_rows))

    with (
        patch("src.bootstrap.monitoring.requests.Session.get", side_effect=get),
        patch("src.bootstrap.monitoring.replay", side_effect=send),
        patch(
            "src.bootstrap.monitoring.generate_report",
            side_effect=lambda *args: events.append(("report",)),
        ),
    ):
        populate(training, monitoring, settings)
    assert events == [
        ("scrape", 1),
        ("scrape", 0),
        ("replay", 5),
        ("scrape", 5),
        ("replay", 8),
        ("scrape", 13),
        ("scrape", 0),
        ("dashboard",),
        ("report",),
    ]


@pytest.mark.integration
@pytest.mark.security
def test_report_site_exposes_only_the_generated_html(tmp_path):
    """Serve the report at its home page while rejecting database and arbitrary file paths."""
    report = tmp_path / "report.html"
    report.write_text("<html>Verified report</html>")
    (tmp_path / "predictions.db").write_text("PRIVATE_CANARY")
    server = report_server(report, "127.0.0.1", 0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        url = f"http://127.0.0.1:{server.server_port}"
        assert requests.get(url + "/health", timeout=2).content == b"OK"
        assert requests.get(url, timeout=2).text == report.read_text()
        for path in ("/predictions.db", "/report.html", "/../predictions.db"):
            response = requests.get(url + path, timeout=2)
            assert response.status_code == 404
            assert "PRIVATE_CANARY" not in response.text
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
