"""CLI entrypoint for OpenSRE Lite."""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

import click

from opensre_lite.classifier import AlertClassifier
from opensre_lite.executor import EvidenceExecutor
from opensre_lite.loader import load_all_templates
from opensre_lite.models import Alert
from opensre_lite.synthesize import SynthesisEngine
from opensre_lite.tools.registry import default_registry

logging.basicConfig(
    level=logging.INFO,
    format="%(message)s",
    stream=sys.stderr,
)


@click.group()
@click.option("--verbose", "-v", is_flag=True, help="Enable debug logging")
@click.option("--static", is_flag=True, envvar="OPENSRE_LITE_STATIC", help="Use static/mock tools")
@click.pass_context
def cli(ctx: click.Context, verbose: bool, static: bool) -> None:
    """OpenSRE Lite — deterministic, template-driven SRE investigation."""
    if verbose:
        logging.getLogger().setLevel(logging.DEBUG)
    ctx.ensure_object(dict)
    ctx.obj["static"] = static


@cli.command()
@click.argument("alert_path", type=click.Path(exists=True, path_type=Path))
@click.option("--template-dir", type=click.Path(exists=True, path_type=Path), help="Custom template directory")
@click.option("--output", "-o", type=click.Path(path_type=Path), help="Write report to file")
@click.option("--provider", default="ollama", help="LLM provider for synthesis")
@click.option("--model", default=None, help="LLM model name")
@click.option("--json-output", is_flag=True, help="Output raw JSON instead of markdown")
@click.pass_context
def investigate(
    ctx: click.Context,
    alert_path: Path,
    template_dir: Path | None,
    output: Path | None,
    provider: str,
    model: str | None,
    json_output: bool,
) -> None:
    """Run an investigation from an alert JSON file."""
    alert_data = json.loads(alert_path.read_text())
    alert = Alert.from_dict(alert_data)

    # Classify
    classifier = AlertClassifier()
    template_name = classifier.classify(alert)

    # Load templates
    templates = load_all_templates(template_dir)
    template = templates.get(template_name)
    if template is None:
        click.echo(f"⚠️  No template found for '{template_name}', using fallback 'unknown'", err=True)
        template = templates.get("unknown")
        if template is None:
            click.echo("❌ No 'unknown' fallback template available.", err=True)
            sys.exit(1)

    # Execute
    registry = default_registry(use_static=ctx.obj["static"])
    executor = EvidenceExecutor(registry)
    graph = executor.run(template, alert)

    # Synthesize
    synthesizer = SynthesisEngine(provider=provider, model=model)
    report = synthesizer.synthesize(alert, graph, template.name)

    # Render
    if json_output:
        payload = {
            "alert": {"name": alert.name, "source": alert.source, "severity": alert.severity},
            "template": template.name,
            "evidence": {
                "nodes": [
                    {"id": n.step_id, "tool": n.tool, "status": n.status, "value": n.value, "error": n.error}
                    for n in graph.nodes
                ],
                "gaps": graph.gaps,
            },
            "report": {
                "root_cause": report.root_cause,
                "confidence": report.confidence,
                "remediation": report.remediation,
                "evidence_summary": report.evidence_summary,
                "duration_sec": round(report.duration_sec, 2),
                "template_used": report.template_used,
                "llm_used": report.llm_used,
            },
        }
        text = json.dumps(payload, indent=2, default=str)
    else:
        text = _render_markdown_report(alert, template, graph, report)

    if output:
        output.write_text(text)
        click.echo(f"Report written to {output}")
    else:
        click.echo(text)


@cli.command()
@click.argument("alert_path", type=click.Path(exists=True, path_type=Path))
@click.pass_context
def classify(ctx: click.Context, alert_path: Path) -> None:
    """Show which template an alert would be assigned to."""
    alert_data = json.loads(alert_path.read_text())
    alert = Alert.from_dict(alert_data)
    classifier = AlertClassifier()
    template_name = classifier.classify(alert)
    click.echo(f"Alert: {alert.name}")
    click.echo(f"Source: {alert.source}")
    click.echo(f"Severity: {alert.severity}")
    click.echo(f"Template: {template_name}")


@cli.command()
@click.option("--template-dir", type=click.Path(exists=True, path_type=Path))
def list_templates(template_dir: Path | None) -> None:
    """List available investigation templates."""
    templates = load_all_templates(template_dir)
    for name, t in templates.items():
        click.echo(f"{name}: {t.description} ({len(t.steps)} steps)")


@cli.command()
@click.argument("suite_dir", type=click.Path(exists=True, path_type=Path), default=Path("tests/alerts"))
@click.option("--template-dir", type=click.Path(exists=True, path_type=Path))
@click.option("--static", is_flag=True, envvar="OPENSRE_LITE_STATIC", help="Use static/mock tools")
def test(suite_dir: Path, template_dir: Path | None, static: bool) -> None:
    """Run the regression test suite against all alerts in a directory."""
    templates = load_all_templates(template_dir)
    registry = default_registry(use_static=static)
    executor = EvidenceExecutor(registry)
    synthesizer = SynthesisEngine()
    classifier = AlertClassifier()

    alert_files = sorted(suite_dir.glob("*.json"))
    if not alert_files:
        click.echo(f"No alert JSON files found in {suite_dir}")
        sys.exit(1)

    passed = 0
    failed = 0
    for path in alert_files:
        alert_data = json.loads(path.read_text())
        alert = Alert.from_dict(alert_data)
        template_name = classifier.classify(alert)
        template = templates.get(template_name, templates.get("unknown"))
        if template is None:
            click.echo(f"  SKIP {path.stem}: no template")
            failed += 1
            continue
        try:
            graph = executor.run(template, alert)
            report = synthesizer.synthesize(alert, graph, template.name)
            ok = report.confidence in ("high", "medium") and bool(report.root_cause)
            mark = "✅" if ok else "⚠️"
            click.echo(f"  {mark} {path.stem}: template={template_name} confidence={report.confidence}")
            if ok:
                passed += 1
            else:
                failed += 1
        except Exception as exc:
            click.echo(f"  ❌ {path.stem}: {exc}")
            failed += 1

    click.echo(f"\n{passed}/{len(alert_files)} passed")
    sys.exit(0 if failed == 0 else 1)


def _render_markdown_report(alert: Alert, template: Any, graph: Any, report: Any) -> str:
    lines = [
        "# OpenSRE Lite Investigation Report",
        "",
        f"**Alert:** {alert.name}",
        f"**Source:** {alert.source}",
        f"**Severity:** {alert.severity}",
        f"**Template:** {template.name}",
        f"**Duration:** {report.duration_sec:.2f}s",
        "",
        "---",
        "",
        graph.to_markdown(),
        "",
        "---",
        "",
        "## Root Cause",
        "",
        report.root_cause,
        "",
        f"**Confidence:** {report.confidence}",
        "",
        "## Remediation",
        "",
    ]
    for i, step in enumerate(report.remediation, 1):
        lines.append(f"{i}. {step}")
    lines.extend([
        "",
        "## Evidence Summary",
        "",
        report.evidence_summary,
    ])
    return "\n".join(lines)


def main() -> None:
    cli()


if __name__ == "__main__":
    main()
