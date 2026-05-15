"""Template loader from YAML files."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from opensre_lite.models import Step, Template

logger = logging.getLogger(__name__)

DEFAULT_TEMPLATE_DIR = Path(__file__).parent / "templates"


def load_template(path: Path) -> Template:
    """Load a single template from a YAML file."""
    data = yaml.safe_load(path.read_text())
    steps = []
    for s in data.get("steps", []):
        steps.append(
            Step(
                id=s["id"],
                tool=s["tool"],
                query=s.get("query", ""),
                args=s.get("args", {}),
                depends_on=s.get("depends_on", []),
                condition=s.get("if"),
                optional=s.get("optional", False),
                timeout=s.get("timeout", 10),
            )
        )
    return Template(
        name=data["name"],
        description=data.get("description", ""),
        max_duration_sec=data.get("max_duration_sec", 30),
        steps=steps,
    )


def load_all_templates(directory: Path | None = None) -> dict[str, Template]:
    """Load all templates from a directory."""
    directory = directory or DEFAULT_TEMPLATE_DIR
    templates: dict[str, Template] = {}
    if not directory.exists():
        logger.warning("Template directory does not exist: %s", directory)
        return templates
    for path in sorted(directory.glob("*.yaml")):
        try:
            t = load_template(path)
            templates[t.name] = t
        except Exception as exc:
            logger.warning("Failed to load template %s: %s", path, exc)
    return templates
