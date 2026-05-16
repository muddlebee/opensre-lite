"""Static / mock tools for SigNoz that produce deterministic output for testing."""

from __future__ import annotations

from typing import Any


class StaticSigNozMetricsTool:
    """Returns deterministic mock SigNoz metric values."""

    name = "signoz_metrics"

    def run(self, query: str, time_range: str = "15m", timeout: int = 10) -> dict[str, Any]:
        import hashlib
        val = int(hashlib.md5(query.encode()).hexdigest(), 16) % 1000
        
        if "latency" in query.lower() or "duration" in query.lower():
            return {"value": val, "series": 1, "unit": "ms"}
        if "error" in query.lower() or "5xx" in query.lower():
            return {"value": val / 100.0, "series": 1, "unit": "ratio"}
        if "cpu" in query.lower() or "memory" in query.lower() or "connection" in query.lower():
            return {"value": min(val, 100.0), "series": 1, "unit": "percent"}
        return {"value": val, "series": 1}


class StaticSigNozTracesTool:
    """Returns deterministic mock SigNoz trace data."""

    name = "signoz_traces"

    def run(
        self,
        service: str,
        min_duration_ms: int = 0,
        limit: int = 10,
        time_range: str = "15m",
        timeout: int = 10,
    ) -> dict[str, Any]:
        return {
            "count": 12,
            "avg_duration_ms": 670.0,
            "max_duration_ms": 1200.0,
            "top_operations": [
                ("process_payment", 8),
                ("validate_card", 4),
            ],
        }


class StaticSigNozLogsTool:
    """Returns deterministic mock SigNoz log data."""

    name = "signoz_logs"

    def run(
        self,
        service: str | None = None,
        level: str | None = None,
        query: str = "",
        limit: int = 20,
        time_range: str = "15m",
        timeout: int = 10,
    ) -> dict[str, Any]:
        return {
            "count": 47,
            "sample_lines": [
                f"ERROR: connection timeout in {service or 'unknown'}",
                f"WARN: retry attempt 3 failed in {service or 'unknown'}",
                f"INFO: processing batch 42 in {service or 'unknown'}",
            ],
        }


class StaticSigNozAlertsTool:
    """Returns deterministic mock SigNoz alerts."""

    name = "signoz_alerts"

    def run(self, state: str = "firing", timeout: int = 10) -> dict[str, Any]:
        return {
            "alerts": [
                {
                    "name": "PaymentServiceHighLatency",
                    "state": "firing",
                    "severity": "critical",
                    "service": "payment-service",
                    "summary": "p99 latency > 500ms",
                },
                {
                    "name": "AuthServiceErrorRate",
                    "state": "firing",
                    "severity": "warning",
                    "service": "auth-service",
                    "summary": "error rate > 1%",
                },
            ],
            "count": 2,
        }
