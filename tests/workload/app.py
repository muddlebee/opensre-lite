"""Synthetic workload that exposes Prometheus metrics and pushes logs to Loki."""

from __future__ import annotations

import logging
import os
import random
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST, start_http_server

FAULT_MODE = os.getenv("FAULT_MODE", "none")
FAULT_RATE = float(os.getenv("FAULT_RATE", "0.0"))

REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "Request duration",
    ["status"],
)
REQUEST_COUNT = Counter(
    "http_requests_total",
    "Total requests",
    ["status"],
)

logger = logging.getLogger("workload")


def handle_request() -> tuple[int, float]:
    """Simulate request processing. Returns (status_code, duration)."""
    if FAULT_MODE == "latency" and random.random() < FAULT_RATE:
        duration = random.uniform(0.5, 2.0)
        status = 200
    elif FAULT_MODE == "errors" and random.random() < FAULT_RATE:
        duration = random.uniform(0.01, 0.1)
        status = 500
    else:
        duration = random.uniform(0.01, 0.1)
        status = 200

    REQUEST_DURATION.labels(status=str(status)).observe(duration)
    REQUEST_COUNT.labels(status=str(status)).inc()
    return status, duration


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        if self.path == "/metrics":
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPE_LATEST)
            self.end_headers()
            self.wfile.write(generate_latest())
            return

        status, duration = handle_request()
        self.send_response(status)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(b"ok\n")

    def log_message(self, format: str, *args: Any) -> None:
        logger.info(format % args)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    port = int(os.getenv("PORT", "8080"))
    start_http_server(port + 1)  # Prometheus metrics on port+1
    server = HTTPServer(("", port), Handler)
    logger.info("Workload serving on :%d, metrics on :%d", port, port + 1)
    server.serve_forever()


if __name__ == "__main__":
    main()
