"""Prometheus text exposition of the simulated plant on 127.0.0.1:9464/metrics (scraped by the Collector's
`prometheus` receiver, infra/otel/collector.yaml). Counters are cumulative over the emitted windows, in the same
metric names the fixtures use, and every series carries provenance="simulated"."""

from __future__ import annotations

import threading
from collections.abc import Callable, Iterable, Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


def _labels(d: Mapping[str, Any]) -> str:
    body = ",".join(
        f'{k}="{str(v).replace(chr(92), chr(92) * 2).replace(chr(34), chr(92) + chr(34))}"'
        for k, v in sorted(d.items())
    )
    return "{" + body + "}"


def render(states: Iterable[Mapping[str, Any]]) -> str:
    lines = [
        "# HELP istio_requests_total Requests through the simulated mesh (provenance=simulated).",
        "# TYPE istio_requests_total counter",
    ]
    gauges = [
        "# HELP chabagan_plant_reject_fraction Simulated pool reject fraction.",
        "# TYPE chabagan_plant_reject_fraction gauge",
    ]
    for s in states:
        base = {
            "incident_id": s["incident_id"],
            "destination_service": s["target"].get("name") or "unknown",
            "provenance": "simulated",
        }
        ok = sum(w["good"] for w in s["windows"])
        bad = sum(w["total"] - w["good"] for w in s["windows"])
        flags = s["windows"][-1]["response_flags"] if s["windows"] else "-"
        lines.append(f"istio_requests_total{_labels({**base, 'response_code': '200', 'response_flags': '-'})} {ok}")
        lines.append(f"istio_requests_total{_labels({**base, 'response_code': '503', 'response_flags': flags})} {bad}")
        gauges.append(f"chabagan_plant_reject_fraction{_labels(base)} {s.get('p', 0.0)}")
    return "\n".join(lines + gauges) + "\n"


def serve(states: Callable[[], Iterable[Mapping[str, Any]]], host: str = "127.0.0.1", port: int = 9464):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != "/metrics":
                self.send_error(404)
                return
            body = render(states()).encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; version=0.0.4")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args: Any) -> None:  # scrape logs would drown the worker log
            return

    server = ThreadingHTTPServer((host, port), Handler)
    threading.Thread(target=server.serve_forever, name="plant-exporter", daemon=True).start()
    return server
