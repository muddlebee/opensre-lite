"""Core data models for OpenSRE Lite."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Alert:
    """A normalized alert payload."""

    name: str
    source: str
    severity: str
    labels: dict[str, str] = field(default_factory=dict)
    annotations: dict[str, str] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Alert:
        labels = data.get("labels") or data.get("commonLabels") or {}
        annotations = data.get("annotations") or data.get("commonAnnotations") or {}
        return cls(
            name=str(labels.get("alertname") or data.get("title", "unknown")),
            source=str(data.get("alert_source", "unknown")).lower(),
            severity=str(labels.get("severity", "warning")).lower(),
            labels=labels if isinstance(labels, dict) else {},
            annotations=annotations if isinstance(annotations, dict) else {},
            raw=dict(data),
        )


@dataclass
class Step:
    """A single step in an investigation template."""

    id: str
    tool: str
    query: str = ""
    args: dict[str, Any] = field(default_factory=dict)
    depends_on: list[str] = field(default_factory=list)
    condition: str | None = None
    optional: bool = False
    timeout: int = 10


@dataclass
class Template:
    """An investigation template defining an evidence DAG."""

    name: str
    description: str
    max_duration_sec: int = 30
    steps: list[Step] = field(default_factory=list)

    def step_map(self) -> dict[str, Step]:
        return {s.id: s for s in self.steps}


@dataclass
class EvidenceNode:
    """Result of executing a single template step."""

    step_id: str
    tool: str
    status: str  # ok, error, timeout, skipped
    value: Any = None
    error: str = ""
    duration_ms: int = 0


@dataclass
class EvidenceGraph:
    """Structured evidence collected during an investigation."""

    nodes: list[EvidenceNode] = field(default_factory=list)
    gaps: list[str] = field(default_factory=list)

    def node_map(self) -> dict[str, EvidenceNode]:
        return {n.step_id: n for n in self.nodes}

    def to_markdown(self) -> str:
        lines = ["## Evidence Graph", ""]
        for n in self.nodes:
            val = ""
            if n.value is not None:
                val = str(n.value)
                if len(val) > 200:
                    val = val[:200] + " …"
            status_emoji = {"ok": "✅", "error": "❌", "timeout": "⏱️", "skipped": "⏭️"}.get(n.status, "❓")
            lines.append(f"- {status_emoji} **{n.step_id}** ({n.tool}): {val}")
            if n.error:
                lines.append(f"  - error: {n.error}")
        if self.gaps:
            lines.append("")
            lines.append("### Gaps")
            for g in self.gaps:
                lines.append(f"- ⚠️ {g}")
        return "\n".join(lines)


@dataclass
class Report:
    """Final synthesized investigation report."""

    root_cause: str
    confidence: str
    remediation: list[str]
    evidence_summary: str
    duration_sec: float = 0.0
    template_used: str = ""
    llm_used: bool = False
