"""Prometheus query tool adapter."""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_PROM_URL = os.getenv("PROMETHEUS_URL", "http://localhost:9090")


class PrometheusQueryTool:
    """Query Prometheus for metrics."""

    name = "prometheus_query"

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or _DEFAULT_PROM_URL).rstrip("/")
        self._client = httpx.Client(timeout=30.0)

    def run(self, query: str, timeout: int = 10) -> dict[str, Any]:
        try:
            resp = self._client.get(
                f"{self.base_url}/api/v1/query",
                params={"query": query, "timeout": f"{timeout}s"},
                timeout=timeout + 2,
            )
            resp.raise_for_status()
            data = resp.json()
            result = data.get("data", {}).get("result", [])
            if not result:
                return {"value": None, "series": 0}
            # Extract scalar or vector value
            if len(result) == 1 and "value" in result[0]:
                val = result[0]["value"][1]
                try:
                    return {"value": float(val), "series": 1}
                except (ValueError, TypeError):
                    return {"value": val, "series": 1}
            return {"value": len(result), "series": len(result)}
        except httpx.HTTPStatusError as exc:
            logger.warning("Prometheus query failed: %s", exc)
            return {"error": f"HTTP {exc.response.status_code}", "value": None}
        except Exception as exc:
            logger.warning("Prometheus query error: %s", exc)
            return {"error": str(exc), "value": None}
