"""SigNoz tool adapters for OpenSRE."""

from __future__ import annotations

import logging
import os
from typing import Any

import httpx

logger = logging.getLogger(__name__)

_DEFAULT_SIGNOZ_URL = os.getenv("SIGNOZ_URL", "http://localhost:3301")
_DEFAULT_SIGNOZ_API_KEY = os.getenv("SIGNOZ_API_KEY", "")


class SigNozMetricsTool:
    """Query SigNoz metrics via the Query Builder API."""

    name = "signoz_metrics"

    def __init__(self, base_url: str | None = None, api_key: str | None = None) -> None:
        self.base_url = (base_url or _DEFAULT_SIGNOZ_URL).rstrip("/")
        self.api_key = api_key or _DEFAULT_SIGNOZ_API_KEY
        self._client = httpx.Client(timeout=30.0)

    def run(self, query: str, time_range: str = "15m", timeout: int = 10) -> dict[str, Any]:
        try:
            # SigNoz Query Builder v5 API
            headers = self._auth_headers()
            payload = {
                "queryType": "builder",
                "dataSource": "metrics",
                "query": query,
                "timeRange": self._parse_time_range(time_range),
            }
            resp = self._client.post(
                f"{self.base_url}/api/v4/query_range",
                json=payload,
                headers=headers,
                timeout=timeout + 2,
            )
            resp.raise_for_status()
            data = resp.json()
            series = data.get("data", {}).get("result", [])
            if not series:
                return {"value": None, "series": 0}
            
            # Extract scalar or latest value
            if len(series) == 1:
                values = series[0].get("values", [])
                if values:
                    latest = values[-1][1]
                    try:
                        return {"value": float(latest), "series": 1}
                    except (ValueError, TypeError):
                        return {"value": latest, "series": 1}
            return {"value": len(series), "series": len(series)}
        except Exception as exc:
            logger.warning("SigNoz metrics query failed: %s", exc)
            return {"error": str(exc), "value": None}

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["SIGNOZ-API-KEY"] = self.api_key
        return headers

    @staticmethod
    def _parse_time_range(time_range: str) -> dict[str, Any]:
        # Parse "15m", "1h", "24h" into start/end timestamps
        import time as time_mod
        now = int(time_mod.time())
        unit = time_range[-1]
        amount = int(time_range[:-1])
        seconds = {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(unit, 60) * amount
        return {"start": now - seconds, "end": now}


class SigNozTracesTool:
    """Query SigNoz traces via the traces API."""

    name = "signoz_traces"

    def __init__(self, base_url: str | None = None, api_key: str | None = None) -> None:
        self.base_url = (base_url or _DEFAULT_SIGNOZ_URL).rstrip("/")
        self.api_key = api_key or _DEFAULT_SIGNOZ_API_KEY
        self._client = httpx.Client(timeout=30.0)

    def run(
        self,
        service: str,
        min_duration_ms: int = 0,
        limit: int = 10,
        time_range: str = "15m",
        timeout: int = 10,
    ) -> dict[str, Any]:
        try:
            headers = self._auth_headers()
            tr = self._parse_time_range(time_range)
            
            payload = {
                "timeRange": tr,
                "offset": 0,
                "limit": limit,
                "filters": {
                    "items": [
                        {"key": {"key": "service.name", "dataType": "string", "type": "tag"}, "op": "=", "value": service}
                    ],
                    "op": "AND"
                },
                "orderBy": [{"columnName": "timestamp", "order": "desc"}],
            }
            
            resp = self._client.post(
                f"{self.base_url}/api/v3/traces",
                json=payload,
                headers=headers,
                timeout=timeout + 2,
            )
            resp.raise_for_status()
            data = resp.json()
            traces = data.get("traces", [])
            
            # Extract summary
            durations = []
            operations = {}
            for trace in traces:
                spans = trace.get("spans", [])
                for span in spans:
                    dur = span.get("durationNano", 0) / 1e6
                    durations.append(dur)
                    op = span.get("name", "unknown")
                    operations[op] = operations.get(op, 0) + 1
            
            return {
                "count": len(traces),
                "avg_duration_ms": sum(durations) / len(durations) if durations else 0,
                "max_duration_ms": max(durations) if durations else 0,
                "top_operations": sorted(operations.items(), key=lambda x: x[1], reverse=True)[:5],
            }
        except Exception as exc:
            logger.warning("SigNoz traces query failed: %s", exc)
            return {"error": str(exc), "count": 0, "traces": []}

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["SIGNOZ-API-KEY"] = self.api_key
        return headers

    @staticmethod
    def _parse_time_range(time_range: str) -> dict[str, Any]:
        import time as time_mod
        now = int(time_mod.time())
        unit = time_range[-1]
        amount = int(time_range[:-1])
        seconds = {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(unit, 60) * amount
        return {"start": now - seconds, "end": now}


class SigNozLogsTool:
    """Query SigNoz logs via the logs API."""

    name = "signoz_logs"

    def __init__(self, base_url: str | None = None, api_key: str | None = None) -> None:
        self.base_url = (base_url or _DEFAULT_SIGNOZ_URL).rstrip("/")
        self.api_key = api_key or _DEFAULT_SIGNOZ_API_KEY
        self._client = httpx.Client(timeout=30.0)

    def run(
        self,
        service: str | None = None,
        level: str | None = None,
        query: str = "",
        limit: int = 20,
        time_range: str = "15m",
        timeout: int = 10,
    ) -> dict[str, Any]:
        try:
            headers = self._auth_headers()
            tr = self._parse_time_range(time_range)
            
            filters = {"items": [], "op": "AND"}
            if service:
                filters["items"].append(
                    {"key": {"key": "service.name", "dataType": "string", "type": "tag"}, "op": "=", "value": service}
                )
            if level:
                filters["items"].append(
                    {"key": {"key": "severity", "dataType": "string", "type": "tag"}, "op": "=", "value": level}
                )
            
            payload = {
                "timeRange": tr,
                "offset": 0,
                "limit": limit,
                "filters": filters,
                "orderBy": [{"columnName": "timestamp", "order": "desc"}],
            }
            if query:
                payload["query"] = query
            
            resp = self._client.post(
                f"{self.base_url}/api/v3/logs",
                json=payload,
                headers=headers,
                timeout=timeout + 2,
            )
            resp.raise_for_status()
            data = resp.json()
            logs = data.get("logs", [])
            
            sample_lines = []
            for log in logs[:5]:
                body = log.get("body", {})
                if isinstance(body, dict):
                    sample_lines.append(str(body.get("message", body)))
                else:
                    sample_lines.append(str(body))
            
            return {
                "count": len(logs),
                "sample_lines": sample_lines,
            }
        except Exception as exc:
            logger.warning("SigNoz logs query failed: %s", exc)
            return {"error": str(exc), "count": 0}

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["SIGNOZ-API-KEY"] = self.api_key
        return headers

    @staticmethod
    def _parse_time_range(time_range: str) -> dict[str, Any]:
        import time as time_mod
        now = int(time_mod.time())
        unit = time_range[-1]
        amount = int(time_range[:-1])
        seconds = {"s": 1, "m": 60, "h": 3600, "d": 86400}.get(unit, 60) * amount
        return {"start": now - seconds, "end": now}


class SigNozAlertsTool:
    """List firing alerts from SigNoz Alertmanager."""

    name = "signoz_alerts"

    def __init__(self, base_url: str | None = None, api_key: str | None = None) -> None:
        self.base_url = (base_url or _DEFAULT_SIGNOZ_URL).rstrip("/")
        self.api_key = api_key or _DEFAULT_SIGNOZ_API_KEY
        self._client = httpx.Client(timeout=30.0)

    def run(self, state: str = "firing", timeout: int = 10) -> dict[str, Any]:
        try:
            headers = self._auth_headers()
            resp = self._client.get(
                f"{self.base_url}/api/v1/rules",
                headers=headers,
                timeout=timeout + 2,
            )
            resp.raise_for_status()
            data = resp.json()
            rules = data.get("data", {}).get("groups", [])
            
            firing_alerts = []
            for group in rules:
                for rule in group.get("rules", []):
                    if rule.get("state") == state or state == "all":
                        firing_alerts.append({
                            "name": rule.get("name"),
                            "state": rule.get("state"),
                            "severity": rule.get("labels", {}).get("severity", "unknown"),
                            "service": rule.get("labels", {}).get("service_name", "unknown"),
                            "summary": rule.get("annotations", {}).get("summary", ""),
                        })
            
            return {"alerts": firing_alerts, "count": len(firing_alerts)}
        except Exception as exc:
            logger.warning("SigNoz alerts query failed: %s", exc)
            return {"error": str(exc), "alerts": []}

    def _auth_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["SIGNOZ-API-KEY"] = self.api_key
        return headers
