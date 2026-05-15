"""Single-shot synthesis engine. Uses one LLM call to generate the final report."""

from __future__ import annotations

import json
import logging
import os
import time
from typing import Any

from opensre_lite.models import Alert, EvidenceGraph, Report

logger = logging.getLogger(__name__)

_DEFAULT_SYNTHESIS_PROMPT = """You are an experienced SRE reviewing evidence collected by a deterministic investigation pipeline.

Do not guess. Only cite evidence from the evidence graph below. If evidence is missing or contradictory, say so.

Alert: {alert_name}
Severity: {alert_severity}
Source: {alert_source}

{evidence_markdown}

Write a concise RCA report with these exact sections:

## Root Cause
2-3 sentences maximum. State what failed and why, supported by evidence.

## Confidence
One word: high, medium, or low. Base this on evidence completeness and contradictions.

## Remediation
Numbered list of concrete actions to fix the issue.

## Evidence Summary
One paragraph summarizing which evidence supports the conclusion.
"""


class SynthesisEngine:
    """Synthesize a report from an evidence graph using a single LLM call."""

    def __init__(self, provider: str | None = None, model: str | None = None) -> None:
        self.provider = provider or os.getenv("LLM_PROVIDER", "ollama")
        self.model = model or os.getenv("OLLAMA_MODEL", "llama3.2")

    def synthesize(self, alert: Alert, graph: EvidenceGraph, template_name: str = "") -> Report:
        start = time.monotonic()
        prompt = _DEFAULT_SYNTHESIS_PROMPT.format(
            alert_name=alert.name,
            alert_severity=alert.severity,
            alert_source=alert.source,
            evidence_markdown=graph.to_markdown(),
        )
        try:
            raw = self._call_llm(prompt)
            parsed = self._parse_response(raw)
            return Report(
                root_cause=parsed.get("root_cause", "Unable to determine root cause."),
                confidence=parsed.get("confidence", "low"),
                remediation=parsed.get("remediation", []),
                evidence_summary=parsed.get("evidence_summary", ""),
                duration_sec=time.monotonic() - start,
                template_used=template_name,
                llm_used=True,
            )
        except Exception as exc:
            logger.warning("Synthesis failed, falling back to deterministic report: %s", exc)
            return self._fallback_report(alert, graph, template_name, time.monotonic() - start)

    def _call_llm(self, prompt: str) -> str:
        if self.provider == "ollama":
            return self._call_ollama(prompt)
        if self.provider in ("anthropic", "claude"):
            return self._call_anthropic(prompt)
        if self.provider == "openai":
            return self._call_openai(prompt)
        raise ValueError(f"Unsupported provider: {self.provider}")

    def _call_ollama(self, prompt: str) -> str:
        import httpx

        host = os.getenv("OLLAMA_HOST", "http://localhost:11434")
        resp = httpx.post(
            f"{host}/api/generate",
            json={
                "model": self.model,
                "prompt": prompt,
                "stream": False,
                "options": {"temperature": 0.2, "num_predict": 512},
            },
            timeout=120.0,
        )
        resp.raise_for_status()
        return str(resp.json().get("response", ""))

    def _call_anthropic(self, prompt: str) -> str:
        import httpx

        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY not set")
        resp = httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": key, "anthropic-version": "2023-06-01"},
            json={
                "model": self.model or "claude-3-5-haiku-20241022",
                "max_tokens": 1024,
                "temperature": 0.2,
                "messages": [{"role": "user", "content": prompt}],
            },
            timeout=120.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return str(data["content"][0]["text"])

    def _call_openai(self, prompt: str) -> str:
        import httpx

        key = os.getenv("OPENAI_API_KEY")
        if not key:
            raise RuntimeError("OPENAI_API_KEY not set")
        resp = httpx.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": self.model or "gpt-4o-mini",
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0.2,
                "max_tokens": 1024,
            },
            timeout=120.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return str(data["choices"][0]["message"]["content"])

    @staticmethod
    def _parse_response(text: str) -> dict[str, Any]:
        """Extract sections from markdown response."""
        import re

        result: dict[str, Any] = {}

        root_match = re.search(r"## Root Cause\s*\n+(.*?)(?=\n## |\Z)", text, re.DOTALL)
        result["root_cause"] = root_match.group(1).strip() if root_match else ""

        conf_match = re.search(r"## Confidence\s*\n+(\w+)", text, re.IGNORECASE)
        result["confidence"] = (conf_match.group(1).lower() if conf_match else "low")

        rem_match = re.search(r"## Remediation\s*\n+(.*?)(?=\n## |\Z)", text, re.DOTALL)
        if rem_match:
            lines = [l.strip().lstrip("- ").lstrip("* ").lstrip("0123456789. ") for l in rem_match.group(1).strip().splitlines() if l.strip()]
            result["remediation"] = lines
        else:
            result["remediation"] = []

        sum_match = re.search(r"## Evidence Summary\s*\n+(.*?)(?=\n## |\Z)", text, re.DOTALL)
        result["evidence_summary"] = sum_match.group(1).strip() if sum_match else ""

        return result

    @staticmethod
    def _fallback_report(alert: Alert, graph: EvidenceGraph, template_name: str, duration: float) -> Report:
        """Deterministic fallback when LLM is unavailable."""
        ok_nodes = [n for n in graph.nodes if n.status == "ok" and n.value is not None]
        error_nodes = [n for n in graph.nodes if n.status in ("error", "timeout")]
        gaps = graph.gaps

        parts = [f"Investigation of '{alert.name}' using template '{template_name}'."]
        if ok_nodes:
            parts.append("Evidence collected:")
            for n in ok_nodes:
                parts.append(f"  - {n.step_id}: {n.value}")
        if error_nodes:
            parts.append("Errors encountered:")
            for n in error_nodes:
                parts.append(f"  - {n.step_id}: {n.error}")
        if gaps:
            parts.append("Gaps in evidence:")
            for g in gaps:
                parts.append(f"  - {g}")

        confidence = "high" if (len(ok_nodes) >= 3 and not error_nodes) else "medium" if ok_nodes else "low"

        return Report(
            root_cause="\n".join(parts),
            confidence=confidence,
            remediation=["Review collected evidence and determine next steps."],
            evidence_summary=f"Collected {len(ok_nodes)} evidence nodes, {len(error_nodes)} errors, {len(gaps)} gaps.",
            duration_sec=duration,
            template_used=template_name,
            llm_used=False,
        )
