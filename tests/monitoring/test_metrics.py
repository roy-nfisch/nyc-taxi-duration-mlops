"""Exercise real ASGI metrics and bounded-label behavior."""

import pytest
from fastapi.testclient import TestClient
from prometheus_client.parser import text_string_to_metric_families

from src.fastapi.app import create_app


class FixedPredictor:
    def predict(self, request):
        return 12.5


def samples(response):
    return [
        sample
        for metric in text_string_to_metric_families(response.text)
        for sample in metric.samples
    ]


@pytest.mark.integration
def test_metrics_include_prediction_counts_latency_and_validation_failures():
    """Count valid and rejected predictions with latency, while excluding repeated metrics scrapes."""
    with TestClient(create_app(predictor=FixedPredictor())) as client:
        assert (
            client.post(
                "/predict",
                json={"PULocationID": 42, "DOLocationID": 43, "trip_distance": 2},
            ).status_code
            == 200
        )
        assert client.post("/predict", json={}).status_code == 422
        result = samples(client.get("/metrics"))
        second = samples(client.get("/metrics"))

        def counters(values):
            return [
                (s.name, s.labels, s.value)
                for s in values
                if s.name == "taxi_http_requests_total"
            ]

        assert counters(result) == counters(second)
    counts = {
        s.labels["status"]: s.value
        for s in result
        if s.name == "taxi_http_requests_total"
    }
    assert counts == {"200": 1, "422": 1}
    assert (
        sum(
            s.value
            for s in result
            if s.name == "taxi_http_request_duration_seconds_count"
        )
        == 2
    )


@pytest.mark.integration
@pytest.mark.security
def test_unknown_urls_are_not_exposed_as_metric_labels_and_registries_are_isolated():
    """Keep arbitrary URLs out of labels and prevent counters leaking between app instances."""
    with TestClient(create_app(predictor=FixedPredictor())) as first:
        first.get("/PRIVATE_URL_CANARY")
        exposition = first.get("/metrics").text
        assert "PRIVATE_URL_CANARY" not in exposition
        assert 'route="unmatched"' in exposition
    with TestClient(create_app(predictor=FixedPredictor())) as second:
        assert not any(
            s.name == "taxi_http_requests_total"
            for s in samples(second.get("/metrics"))
        )


@pytest.mark.integration
def test_prediction_failure_is_counted_with_its_actual_route_and_status():
    """Attribute failed inference to the prediction route, HTTP 500 and its latency histogram."""

    class FailingPredictor:
        def predict(self, request):
            raise RuntimeError("prediction failed")

    with TestClient(create_app(predictor=FailingPredictor())) as client:
        assert (
            client.post(
                "/predict",
                json={
                    "PULocationID": 42,
                    "DOLocationID": 43,
                    "trip_distance": 2,
                },
            ).status_code
            == 500
        )
        recorded = samples(client.get("/metrics"))
    errors = [s for s in recorded if s.name == "taxi_http_requests_total"]
    assert len(errors) == 1
    assert errors[0].labels == {"method": "POST", "route": "/predict", "status": "500"}
    assert errors[0].value == 1
    latency = [
        sample
        for sample in recorded
        if sample.name == "taxi_http_request_duration_seconds_count"
    ]
    assert len(latency) == 1
    assert latency[0].labels == {"method": "POST", "route": "/predict", "status": "500"}
    assert latency[0].value == 1
