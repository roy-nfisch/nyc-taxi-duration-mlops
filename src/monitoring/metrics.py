"""Per-application Prometheus instrumentation with bounded request labels."""

from time import perf_counter

from prometheus_client import CollectorRegistry, Counter, Histogram


class ApiMetrics:
    """Own one registry so app factories/tests never share global counters."""

    def __init__(self):
        self.registry = CollectorRegistry()
        labels = ('method', 'route', 'status')
        self.requests = Counter('taxi_http_requests_total', 'Completed API requests', labels,
                                registry=self.registry)
        self.latency = Histogram('taxi_http_request_duration_seconds', 'API request duration',
                                 labels, registry=self.registry)
        self.recording_failures = Counter('taxi_prediction_recording_failures_total',
                                         'Predictions whose monitoring record could not be saved',
                                         registry=self.registry)


class MetricsMiddleware:
    """Measure HTTP responses without retaining request bodies or raw URLs."""

    def __init__(self, app, metrics: ApiMetrics):
        self.app, self.metrics = app, metrics

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['path'] == '/metrics':
            return await self.app(scope, receive, send)
        started, status = perf_counter(), 500

        async def measured_send(message):
            nonlocal status
            if message['type'] == 'http.response.start':
                status = message['status']
            await send(message)

        try:
            await self.app(scope, receive, measured_send)
        finally:
            route = getattr(scope.get('route'), 'path', 'unmatched')
            method = scope['method'] if scope['method'] in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS') else 'OTHER'
            labels = (method, route, str(status))
            self.metrics.requests.labels(*labels).inc()
            self.metrics.latency.labels(*labels).observe(perf_counter() - started)
