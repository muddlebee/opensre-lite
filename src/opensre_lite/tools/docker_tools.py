"""Docker and container inspection tools."""

from __future__ import annotations

import json
import logging
import subprocess
from typing import Any

logger = logging.getLogger(__name__)


class DockerEventsTool:
    """Query recent Docker events."""

    name = "docker_events"

    def run(self, since: str = "30m", filters: dict[str, str] | None = None, timeout: int = 10) -> dict[str, Any]:
        try:
            cmd = ["docker", "events", "--since", since, "--format", "json"]
            if filters:
                for k, v in filters.items():
                    cmd.extend(["--filter", f"{k}={v}"])
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            lines = [l for l in proc.stdout.strip().splitlines() if l.strip()]
            events = []
            for line in lines[:20]:
                try:
                    events.append(json.loads(line))
                except json.JSONDecodeError:
                    events.append({"raw": line})
            return {"count": len(events), "recent": events}
        except subprocess.TimeoutExpired:
            return {"error": "timeout", "count": 0, "recent": []}
        except FileNotFoundError:
            return {"error": "docker not found", "count": 0, "recent": []}
        except Exception as exc:
            logger.warning("Docker events error: %s", exc)
            return {"error": str(exc), "count": 0, "recent": []}


class DockerInspectTool:
    """Inspect a Docker container."""

    name = "docker_inspect"

    def run(self, container: str, timeout: int = 10) -> dict[str, Any]:
        try:
            proc = subprocess.run(
                ["docker", "inspect", container],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            if proc.returncode != 0:
                return {"error": proc.stderr.strip(), "container": container}
            data = json.loads(proc.stdout)
            info = data[0] if isinstance(data, list) and data else {}
            state = info.get("State", {})
            config = info.get("Config", {})
            return {
                "container": container,
                "status": state.get("Status"),
                "exit_code": state.get("ExitCode"),
                "image": config.get("Image"),
                "restart_count": info.get("RestartCount", 0),
            }
        except subprocess.TimeoutExpired:
            return {"error": "timeout", "container": container}
        except FileNotFoundError:
            return {"error": "docker not found", "container": container}
        except Exception as exc:
            logger.warning("Docker inspect error: %s", exc)
            return {"error": str(exc), "container": container}
