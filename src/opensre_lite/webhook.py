"""FastAPI webhook receiver for SigNoz (and generic) alerts."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
import time
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from opensre_lite.classifier import AlertClassifier
from opensre_lite.executor import EvidenceExecutor
from opensre_lite.knowledge import KnowledgeBase
from opensre_lite.loader import load_all_templates
from opensre_lite.models import Alert
from opensre_lite.synthesize import SynthesisEngine
from opensre_lite.tools.registry import default_registry

logger = logging.getLogger(__name__)
_DB_PATH = os.getenv("OPENSRE_DB", "/data/opensre.db")


def get_db() -> KnowledgeBase:
    return KnowledgeBase(_DB_PATH)


@asynccontextmanager
async def lifespan(app: FastAPI):
    os.makedirs(os.path.dirname(_DB_PATH) or ".", exist_ok=True)
    kb = get_db()
    kb.init_schema()
    yield


app = FastAPI(title="OpenSRE Webhook", lifespan=lifespan)


@app.post("/webhooks/signoz")
async def signoz_webhook(request: Request) -> JSONResponse:
    """Receive SigNoz Alertmanager webhook and auto-investigate."""
    payload = await request.json()
    logger.info("Received SigNoz webhook with %d alerts", len(payload.get("alerts", [])))

    results = []
    for alert_raw in payload.get("alerts", []):
        result = await _investigate_alert(alert_raw, source="signoz")
        results.append(result)

    return JSONResponse({"status": "processed", "investigations": results})


@app.post("/webhooks/generic")
async def generic_webhook(request: Request) -> JSONResponse:
    """Receive generic alert JSON and auto-investigate."""
    payload = await request.json()
    result = await _investigate_alert(payload, source="generic")
    return JSONResponse(result)


@app.get("/health")
async def health() -> JSONResponse:
    return JSONResponse({"status": "ok"})


@app.get("/incidents")
async def list_incidents(service: str | None = None, limit: int = 50) -> JSONResponse:
    kb = get_db()
    incidents = kb.list_incidents(service=service, limit=limit)
    return JSONResponse({"incidents": incidents, "count": len(incidents)})


@app.get("/incidents/{fingerprint}")
async def get_similar(fingerprint: str) -> JSONResponse:
    kb = get_db()
    similar = kb.find_similar(fingerprint, days=30)
    stats = kb.stats_for_fingerprint(fingerprint, days=30)
    return JSONResponse({"fingerprint": fingerprint, "similar": similar, "stats": stats})


async def _investigate_alert(alert_raw: dict[str, Any], source: str) -> dict[str, Any]:
    start = time.monotonic()
    alert = Alert.from_dict(alert_raw)
    if alert.source == "unknown" and source:
        alert.source = source

    # Classify
    classifier = AlertClassifier()
    template_name = classifier.classify(alert)

    # Load templates
    templates = load_all_templates()
    template = templates.get(template_name, templates.get("unknown"))
    if template is None:
        return {"status": "error", "reason": "no_template", "alert": alert.name}

    # Check for recent duplicates
    fingerprint = _fingerprint(alert)
    kb = get_db()
    recent = kb.find_similar(fingerprint, days=1)
    if recent:
        logger.info("Found %d recent similar incidents for %s", len(recent), alert.name)

    # Execute
    static = os.getenv("OPENSRE_LITE_STATIC", "0") == "1"
    registry = default_registry(use_static=static)
    executor = EvidenceExecutor(registry)
    graph = executor.run(template, alert)

    # Synthesize
    synthesizer = SynthesisEngine()
    report = synthesizer.synthesize(alert, graph, template.name)

    # Store in knowledge base
    kb.store_incident(
        fingerprint=fingerprint,
        alert_name=alert.name,
        service=alert.labels.get("service_name", "unknown"),
        source=alert.source,
        template=template.name,
        root_cause=report.root_cause,
        confidence=report.confidence,
        evidence=json.dumps({"nodes": [{"id": n.step_id, "status": n.status, "value": n.value} for n in graph.nodes]}),
        duration_sec=report.duration_sec,
    )

    duration = time.monotonic() - start
    logger.info("Investigated %s in %.2fs (template=%s)", alert.name, duration, template.name)

    return {
        "status": "investigated",
        "investigation_id": fingerprint,
        "alert": alert.name,
        "template": template.name,
        "confidence": report.confidence,
        "duration_sec": round(duration, 2),
        "historical_context": {
            "similar_incidents_30d": len(recent),
            "most_common_fix": stats_most_common_fix(kb, fingerprint) if recent else None,
        },
    }


def _fingerprint(alert: Alert) -> str:
    import hashlib

    key = f"{alert.name}:{alert.labels.get('service_name', 'unknown')}:{alert.source}"
    return hashlib.sha256(key.encode()).hexdigest()[:16]


def stats_most_common_fix(kb: KnowledgeBase, fingerprint: str) -> dict[str, Any] | None:
    stats = kb.stats_for_fingerprint(fingerprint, days=30)
    if not stats or stats["count"] == 0:
        return None
    return {
        "total_occurrences": stats["count"],
        "most_common_root_cause": stats.get("most_common_root_cause"),
        "fix_success_rate": stats.get("fix_success_rate"),
    }


def main() -> None:
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    host = os.getenv("HOST", "0.0.0.0")
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    main()
