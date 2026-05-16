"""Rule-based alert classifier. Maps alerts to investigation templates."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from opensre_lite.models import Alert

logger = logging.getLogger(__name__)

# Heuristic rules: list of (pattern_dict, template_name)
# Patterns match against alert labels/annotations. First match wins.
_RULES: list[tuple[dict[str, str], str]] = [
    # Latency (source-specific overrides first)
    ({"alertname": r"(?i)latency|p99|p95|duration|slow", "source": r"(?i)signoz"}, "latency_spike_signoz"),
    ({"summary": r"(?i)latency|p99|p95|duration|slow|response.time", "source": r"(?i)signoz"}, "latency_spike_signoz"),
    ({"alertname": r"(?i)latency|p99|p95|duration|slow"}, "latency_spike"),
    ({"summary": r"(?i)latency|p99|p95|duration|slow|response.time"}, "latency_spike"),
    # Error rate
    ({"alertname": r"(?i)error.rate|5xx|pipeline.error|pipelineerror"}, "error_rate_high"),
    ({"summary": r"(?i)error|5xx|pipeline.error|schema.validation"}, "error_rate_high"),
    # Crash loop
    ({"alertname": r"(?i)crashloop|oomkilled|restart"}, "crashloop"),
    ({"summary": r"(?i)crashloop|oomkilled|restart|container.crashed"}, "crashloop"),
    # Disk / storage
    ({"alertname": r"(?i)disk|storage|volume|pvc.full"}, "disk_full"),
    # CPU
    ({"alertname": r"(?i)cpu|high.cpu|throttling"}, "cpu_saturation"),
    # Memory
    ({"alertname": r"(?i)memory|ram|oom"}, "memory_pressure"),
    # Database
    ({"alertname": r"(?i)postgres|mysql|rds|db|replication|lag"}, "db_issues"),
]


class AlertClassifier:
    """Maps raw alerts to investigation templates using regex heuristics."""

    def classify(self, alert: Alert) -> str:
        """Return template name or 'unknown'."""
        text_sources = {
            **alert.labels,
            **alert.annotations,
            "alertname": alert.name,
            "severity": alert.severity,
            "source": alert.source,
        }
        for patterns, template in _RULES:
            if self._match_patterns(text_sources, patterns):
                logger.debug("Alert '%s' matched template '%s'", alert.name, template)
                return template
        logger.warning("Alert '%s' did not match any template — falling back to unknown", alert.name)
        return "unknown"

    @staticmethod
    def _match_sources(alert: Alert, patterns: dict[str, str]) -> bool:
        return AlertClassifier._match_patterns(
            {**alert.labels, **alert.annotations, "alertname": alert.name},
            patterns,
        )

    @staticmethod
    def _match_patterns(text_sources: dict[str, str], patterns: dict[str, str]) -> bool:
        for key, pattern in patterns.items():
            value = text_sources.get(key, "")
            if re.search(pattern, str(value)):
                return True
        return False
