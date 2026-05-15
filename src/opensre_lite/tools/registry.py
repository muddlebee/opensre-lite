"""Default tool registry setup."""

from __future__ import annotations

import os

from opensre_lite.tools import ToolRegistry
from opensre_lite.tools.prometheus import PrometheusQueryTool
from opensre_lite.tools.loki import LokiQueryTool
from opensre_lite.tools.docker_tools import DockerEventsTool, DockerInspectTool
from opensre_lite.tools.static import StaticPrometheusTool, StaticLokiTool, StaticDockerTool


def default_registry(use_static: bool = False) -> ToolRegistry:
    """Return a registry with default tools.

    If OPENSRE_LITE_STATIC=1 or use_static=True, use mock tools that don't
    require live infrastructure.
    """
    static = use_static or os.getenv("OPENSRE_LITE_STATIC", "0") == "1"
    reg = ToolRegistry()
    if static:
        reg.register(StaticPrometheusTool())
        reg.register(StaticLokiTool())
        reg.register(StaticDockerTool())
    else:
        reg.register(PrometheusQueryTool())
        reg.register(LokiQueryTool())
        reg.register(DockerEventsTool())
        reg.register(DockerInspectTool())
    return reg
