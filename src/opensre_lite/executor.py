"""Deterministic DAG executor for evidence templates."""

from __future__ import annotations

import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any

import networkx as nx

from opensre_lite.models import Alert, EvidenceGraph, EvidenceNode, Step, Template
from opensre_lite.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class EvidenceExecutor:
    """Execute a template's DAG using local tools."""

    def __init__(self, registry: ToolRegistry | None = None) -> None:
        self.registry = registry or ToolRegistry()

    def run(self, template: Template, alert: Alert) -> EvidenceGraph:
        graph = EvidenceGraph()
        if not template.steps:
            graph.gaps.append("Template has no steps")
            return graph

        dag = self._build_dag(template)
        if not nx.is_directed_acyclic_graph(dag):
            graph.gaps.append("Template DAG contains cycles")
            return graph

        completed: dict[str, EvidenceNode] = {}
        start_total = time.monotonic()

        for layer in nx.topological_generations(dag):
            # Execute each layer in parallel
            layer_nodes: list[EvidenceNode] = []
            with ThreadPoolExecutor(max_workers=len(layer)) as pool:
                futures = {
                    pool.submit(self._run_step, template.step_map()[sid], alert, completed): sid
                    for sid in layer
                }
                for fut in as_completed(futures):
                    sid = futures[fut]
                    try:
                        node = fut.result()
                    except Exception as exc:
                        logger.exception("Step %s raised unexpectedly", sid)
                        node = EvidenceNode(
                            step_id=sid,
                            tool=template.step_map()[sid].tool,
                            status="error",
                            error=str(exc),
                        )
                    layer_nodes.append(node)
                    completed[sid] = node

            graph.nodes.extend(layer_nodes)

            if time.monotonic() - start_total > template.max_duration_sec:
                graph.gaps.append(f"Template exceeded max_duration_sec={template.max_duration_sec}")
                break

        # Check for gaps: steps that were skipped due to conditions or errors
        for step in template.steps:
            if step.id not in completed:
                graph.gaps.append(f"Step '{step.id}' was never executed")

        return graph

    def _run_step(self, step: Step, alert: Alert, completed: dict[str, EvidenceNode]) -> EvidenceNode:
        start = time.monotonic()

        # Evaluate condition
        if step.condition and not self._eval_condition(step.condition, completed):
            return EvidenceNode(
                step_id=step.id,
                tool=step.tool,
                status="skipped",
                duration_ms=int((time.monotonic() - start) * 1000),
            )

        tool = self.registry.get(step.tool)
        if tool is None:
            return EvidenceNode(
                step_id=step.id,
                tool=step.tool,
                status="error",
                error=f"Tool '{step.tool}' not found in registry",
                duration_ms=int((time.monotonic() - start) * 1000),
            )

        try:
            # Render query/args with Jinja-like substitution from alert
            args = self._render_args(step.args, alert, completed)
            if step.query:
                args["query"] = self._render_str(step.query, alert, completed)

            result = tool.run(**args, timeout=step.timeout)
            return EvidenceNode(
                step_id=step.id,
                tool=step.tool,
                status="ok",
                value=result,
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        except TimeoutError:
            return EvidenceNode(
                step_id=step.id,
                tool=step.tool,
                status="timeout",
                error=f"Timed out after {step.timeout}s",
                duration_ms=int((time.monotonic() - start) * 1000),
            )
        except Exception as exc:
            logger.warning("Tool %s failed: %s", step.tool, exc)
            return EvidenceNode(
                step_id=step.id,
                tool=step.tool,
                status="error",
                error=str(exc),
                duration_ms=int((time.monotonic() - start) * 1000),
            )

    @staticmethod
    def _build_dag(template: Template) -> nx.DiGraph:
        dag = nx.DiGraph()
        for step in template.steps:
            dag.add_node(step.id)
        for step in template.steps:
            for dep in step.depends_on:
                dag.add_edge(dep, step.id)
        return dag

    @staticmethod
    def _eval_condition(condition: str, completed: dict[str, EvidenceNode]) -> bool:
        """Evaluate a simple condition like 'error_rate.value > 0.1'.

        Supports: >, <, >=, <=, ==, != against numeric values or 'true'/'false'.
        """
        import operator

        ops = {
            ">": operator.gt,
            "<": operator.lt,
            ">=": operator.ge,
            "<=": operator.le,
            "==": operator.eq,
            "!=": operator.ne,
        }
        for op_str, op_func in ops.items():
            if op_str in condition:
                left, right = condition.split(op_str, 1)
                left = left.strip()
                right = right.strip()

                # Resolve left side: step_id.value or step_id.status
                left_val = EvidenceExecutor._resolve_ref(left, completed)
                # Resolve right side: literal
                right_val = EvidenceExecutor._resolve_literal(right)

                try:
                    return op_func(float(left_val), float(right_val))  # type: ignore[operator]
                except (ValueError, TypeError):
                    return op_func(str(left_val), str(right_val))  # type: ignore[operator]
        # Fallback: truthiness
        return bool(EvidenceExecutor._resolve_ref(condition, completed))

    @staticmethod
    def _resolve_ref(ref: str, completed: dict[str, EvidenceNode]) -> Any:
        if "." in ref:
            step_id, attr = ref.split(".", 1)
            node = completed.get(step_id)
            if node is None:
                return None
            if attr == "value":
                return node.value
            if attr == "status":
                return node.status
            if isinstance(node.value, dict):
                return node.value.get(attr)
            return None
        return completed.get(ref)

    @staticmethod
    def _resolve_literal(value: str) -> Any:
        value = value.strip().strip('"').strip("'")
        if value.lower() == "true":
            return True
        if value.lower() == "false":
            return False
        if value.lower() == "none":
            return None
        try:
            if "." in value:
                return float(value)
            return int(value)
        except ValueError:
            return value

    @staticmethod
    def _render_args(args: dict[str, Any], alert: Alert, completed: dict[str, EvidenceNode]) -> dict[str, Any]:
        return {k: EvidenceExecutor._render_val(v, alert, completed) for k, v in args.items()}

    @staticmethod
    def _render_val(value: Any, alert: Alert, completed: dict[str, EvidenceNode]) -> Any:
        if isinstance(value, str):
            return EvidenceExecutor._render_str(value, alert, completed)
        if isinstance(value, dict):
            return EvidenceExecutor._render_args(value, alert, completed)
        if isinstance(value, list):
            return [EvidenceExecutor._render_val(v, alert, completed) for v in value]
        return value

    @staticmethod
    def _render_str(text: str, alert: Alert, completed: dict[str, EvidenceNode]) -> str:
        from jinja2 import Template as JinjaTemplate

        try:
            t = JinjaTemplate(text)
            ctx = {
                "alert": alert,
                "labels": alert.labels,
                "annotations": alert.annotations,
            }
            # Inject completed step values as step_id.value
            for sid, node in completed.items():
                ctx[f"{sid}_value"] = node.value
                ctx[f"{sid}_status"] = node.status
            return t.render(**ctx)
        except Exception as exc:
            logger.warning("Jinja render failed for '%s': %s", text, exc)
            return text
