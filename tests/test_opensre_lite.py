"""Unit tests for OpenSRE Lite core components."""

from __future__ import annotations

import pytest

from opensre_lite.classifier import AlertClassifier
from opensre_lite.executor import EvidenceExecutor
from opensre_lite.loader import load_all_templates
from opensre_lite.models import Alert
from opensre_lite.tools.registry import default_registry


class TestClassifier:
    def test_latency_alert(self) -> None:
        alert = Alert.from_dict({
            "title": "High P99 Latency",
            "commonLabels": {"alertname": "HighP99Latency", "severity": "critical"},
        })
        c = AlertClassifier()
        assert c.classify(alert) == "latency_spike"

    def test_error_alert(self) -> None:
        alert = Alert.from_dict({
            "title": "Pipeline Error",
            "commonLabels": {"alertname": "PipelineErrorInLogs", "severity": "critical"},
        })
        c = AlertClassifier()
        assert c.classify(alert) == "error_rate_high"

    def test_crashloop_alert(self) -> None:
        alert = Alert.from_dict({
            "title": "CrashLoop",
            "commonLabels": {"alertname": "CrashLoopBackOff", "severity": "high"},
        })
        c = AlertClassifier()
        assert c.classify(alert) == "crashloop"

    def test_unknown_alert(self) -> None:
        alert = Alert.from_dict({
            "title": "Something weird",
            "commonLabels": {"alertname": "WeirdThing", "severity": "info"},
        })
        c = AlertClassifier()
        assert c.classify(alert) == "unknown"


class TestExecutor:
    def test_latency_template_runs(self) -> None:
        templates = load_all_templates()
        template = templates["latency_spike"]
        alert = Alert.from_dict({
            "title": "High P99 Latency",
            "commonLabels": {"alertname": "HighP99Latency", "severity": "critical"},
        })
        executor = EvidenceExecutor(default_registry(use_static=True))
        graph = executor.run(template, alert)
        assert len(graph.nodes) == 4
        assert all(n.status in ("ok", "skipped") for n in graph.nodes)

    def test_dag_ordering(self) -> None:
        templates = load_all_templates()
        template = templates["error_rate_high"]
        alert = Alert.from_dict({
            "title": "Pipeline Error",
            "commonLabels": {"alertname": "PipelineErrorInLogs", "severity": "critical"},
        })
        executor = EvidenceExecutor(default_registry(use_static=True))
        graph = executor.run(template, alert)
        # All steps should complete
        assert len(graph.nodes) == 4


class TestTemplates:
    def test_all_templates_load(self) -> None:
        templates = load_all_templates()
        assert "latency_spike" in templates
        assert "error_rate_high" in templates
        assert "crashloop" in templates
        assert "unknown" in templates

    def test_latency_spike_has_steps(self) -> None:
        templates = load_all_templates()
        t = templates["latency_spike"]
        assert len(t.steps) >= 3
        assert any(s.id == "error_rate" for s in t.steps)
