"""Static / mock tools for deterministic testing without live infrastructure."""

from __future__ import annotations

import random
from typing import Any


class StaticPrometheusTool:
    """Returns deterministic mock metric values based on alert name hash."""

    name = "prometheus_query"

    def __init__(self, seed: int = 42) -> None:
        self._rng = random.Random(seed)

    def run(self, query: str, timeout: int = 10) -> dict[str, Any]:
        # Deterministic pseudo-random based on query string
        val = abs(hash(query)) % 1000 / 10.0
        if "error" in query.lower() or "5xx" in query:
            return {"value": val, "series": 1}
        if "cpu" in query.lower() or "idle" in query.lower():
            return {"value": min(val, 100.0), "series": 1}
        if "memory" in query.lower() or "mem" in query.lower():
            return {"value": min(val, 100.0), "series": 1}
        return {"value": val, "series": 1}


class StaticLokiTool:
    """Returns deterministic mock log samples."""

    name = "loki_logs"

    def run(self, query: str, limit: int = 50, timeout: int = 10) -> dict[str, Any]:
        lines = [
            f"ERROR: connection timeout in service-x ({query[:20]}...)",
            f"WARN: retry attempt 3 failed ({query[:20]}...)",
            f"INFO: processing batch 42 ({query[:20]}...)",
        ]
        return {
            "streams": 1,
            "total_lines": 3,
            "sample_lines": lines,
        }


class StaticDockerTool:
    """Returns deterministic mock Docker events."""

    name = "docker_events"

    def run(self, since: str = "30m", filters: dict[str, str] | None = None, timeout: int = 10) -> dict[str, Any]:
        return {
            "count": 2,
            "recent": [
                {"Type": "container", "Action": "start", "Actor": {"Attributes": {"name": "app-v2.3.1"}}},
                {"Type": "container", "Action": "die", "Actor": {"Attributes": {"name": "app-v2.3.0", "exitCode": "0"}}},
            ],
        }
