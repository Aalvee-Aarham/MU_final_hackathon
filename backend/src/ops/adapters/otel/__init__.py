"""Self-observability (R13): OpenTelemetry SDK spans and metrics for the API and the worker, plus sanitised
structured logs.

- With OTEL_EXPORTER_OTLP_ENDPOINT set (the local Collector, e.g. http://127.0.0.1:4318) spans and metrics are
  exported over OTLP/HTTP; Tempo/Prometheus then hold them. Without it, telemetry is still produced but kept in
  memory and `/platform/status` reports the exporter as degraded ("not configured"). Losing telemetry never fails
  readiness and never blocks an action.
- The own SLO (99.9% of API requests not 5xx over 1 h) is computed from this process's measured request counters and
  reported per instance; nothing is estimated.
"""

from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from collections import deque
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from typing import Any

from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader, PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter
from opentelemetry.trace import Status, StatusCode

_SECRET = re.compile(r"(key|token|secret|password|authorization|cookie)", re.IGNORECASE)
OWN_SLO_OBJECTIVE, OWN_SLO_WINDOW_S = 0.999, 3600


def sanitise(value: Any) -> Any:
    """Drop secret-looking fields from anything that goes to logs or span attributes."""
    if isinstance(value, Mapping):
        return {k: ("[redacted]" if _SECRET.search(str(k)) else sanitise(v)) for k, v in value.items()}
    if isinstance(value, list | tuple):
        return [sanitise(v) for v in value]
    return value


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        body = {
            "ts": self.formatTime(record),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            **sanitise(getattr(record, "fields", {})),
        }
        if record.exc_info:
            body["exc"] = self.formatException(record.exc_info)[-1500:]
        return json.dumps(body, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)


def _attr(v: Any) -> Any:
    return v if isinstance(v, str | bool | int | float) else json.dumps(sanitise(v), default=str)[:500]


class Telemetry:
    def __init__(self, service: str, instance: str, endpoint: str | None = None) -> None:
        self.service, self.instance = service, instance
        self.endpoint = endpoint if endpoint is not None else os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT")
        resource = Resource.create(
            {"service.name": service, "service.instance.id": instance, "deployment.environment": "cha-bagan-ops-local"}
        )
        self.memory = InMemorySpanExporter()
        self.tracer_provider = TracerProvider(resource=resource)
        self.tracer_provider.add_span_processor(SimpleSpanProcessor(self.memory))
        readers: list[Any] = [InMemoryMetricReader()]
        if self.endpoint:
            from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

            base = self.endpoint.rstrip("/")
            self.tracer_provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(f"{base}/v1/traces")))
            readers.append(
                PeriodicExportingMetricReader(OTLPMetricExporter(f"{base}/v1/metrics"), export_interval_millis=15000)
            )
        self.meter_provider = MeterProvider(resource=resource, metric_readers=readers)
        self.tracer = self.tracer_provider.get_tracer("ops")
        self.meter = self.meter_provider.get_meter("ops")
        self._counters: dict[str, Any] = {}
        self._requests: deque[tuple[float, bool]] = deque()
        self._lock = threading.Lock()
        self.duration = self.meter.create_histogram("http.server.request.duration", unit="s")
        self.health_url = os.environ.get("OTEL_COLLECTOR_HEALTH", "http://127.0.0.1:13133/")
        self._probe: tuple[float, bool | None] = (0.0, None)

    # ---- Telemetry port -------------------------------------------------------------------------------------------

    @contextmanager
    def span(self, name: str, attributes: Mapping[str, Any]) -> Iterator[Any]:
        attrs = {k: _attr(v) for k, v in sanitise(dict(attributes)).items() if v is not None}
        attrs.setdefault("instance.id", self.instance)
        with self.tracer.start_as_current_span(name, attributes=attrs) as span:
            try:
                yield span
            except Exception as exc:
                span.set_status(Status(StatusCode.ERROR, type(exc).__name__))
                raise

    def count(self, name: str, value: int, attributes: Mapping[str, Any]) -> None:
        counter = self._counters.get(name)
        if counter is None:
            counter = self._counters[name] = self.meter.create_counter(f"chabagan.{name}")
        counter.add(value, {k: _attr(v) for k, v in attributes.items()})

    # ---- own SLO --------------------------------------------------------------------------------------------------

    def record_request(self, route: str, status: int, seconds: float) -> None:
        self.count("http.requests", 1, {"route": route, "status_class": f"{status // 100}xx"})
        self.duration.record(seconds, {"route": route})
        now = time.monotonic()
        with self._lock:
            self._requests.append((now, status >= 500))
            while self._requests and self._requests[0][0] < now - OWN_SLO_WINDOW_S:
                self._requests.popleft()

    def own_slo(self) -> dict[str, Any]:
        with self._lock:
            total = len(self._requests)
            bad = sum(1 for _, b in self._requests if b)
        return {
            "objective": OWN_SLO_OBJECTIVE,
            "window_s": OWN_SLO_WINDOW_S,
            "instance": self.instance,
            "requests": total,
            "errors_5xx": bad,
            "sli": None if total == 0 else round(1 - bad / total, 6),  # no traffic is unknown, not 100%
            "measured": True,
        }

    def collector_up(self) -> bool | None:
        """Collector health_check extension, probed at most every 5 s with a short timeout (never blocks a request
        for long). None = not configured."""
        if not self.endpoint:
            return None
        at, up = self._probe
        if time.monotonic() - at < 5 and up is not None:
            return up
        try:
            import httpx

            up = httpx.get(self.health_url, timeout=0.5).status_code == 200
        except (httpx.HTTPError, OSError):  # any transport failure means the Collector is not reachable
            up = False
        self._probe = (time.monotonic(), up)
        return up

    def status(self) -> dict[str, Any]:
        up = self.collector_up()
        label = None
        if not self.endpoint:
            label = "telemetry export not configured: spans kept in memory only"
        elif up is False:
            label = "Collector unreachable: telemetry is buffered/dropped, actions and history are unaffected"
        return {
            "exporter": "otlp/http" if self.endpoint else "none",
            "endpoint": self.endpoint,
            "collector_up": up,
            "degraded": label is not None,
            "label": label,
            "spans_in_memory": len(self.memory.get_finished_spans()),
        }

    def shutdown(self) -> None:
        self.tracer_provider.shutdown()
        self.meter_provider.shutdown()
