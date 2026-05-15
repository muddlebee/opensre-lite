"""Loki log query tool adapter."""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_LOKI_URL = os.getenv("LOKI_URL", "http://localhost:3100")


class LokiQueryTool:
    """Query Loki for logs."""

    name = "loki_logs"

    def __init__(self, base_url: str | None = None) -> None:
        self.base_url = (base_url or _DEFAULT_LOKI_URL).rstrip("/")
        self._client = httpx.Client(timeout=30.0)

    def run(self, query: str, limit: int = 50, timeout: int = 10) -> dict[str, Any]:
        try:
            resp = self._client.get(
                f"{self.base_url}/loki/api/v1/query",
                params={"query": query, "limit": limit},
                timeout=timeout + 2,
            )
            resp.raise_for_status()
            data = resp.json()
            streams = data.get("data", {}).get("result", [])
            total_lines = sum(len(s.get("values", [])) for s in streams)
            # Extract sample lines
            sample_lines: list[str] = []
            for s in streams:
                for _, line in s.get("values", [])[:5]:
                    sample_lines.append(line)
            return {
                "streams": len(streams),
                "total_lines": total_lines,
                "sample_lines": sample_lines,
            }
        except httpx.HTTPStatusError as exc:
            logger.warning("Loki query failed: %s", exc)
            return {"error": f"HTTP {exc.response.status_code}", "streams": 0, "total_lines": 0}
        except Exception as exc:
            logger.warning("Loki query error: %s", exc)
            return {"error": str(exc), "streams": 0, "total_lines": 0}
