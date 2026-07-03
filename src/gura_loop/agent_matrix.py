from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Any

from .config import load_config
from .paths import LoopPaths


def build_agent_matrix(paths: LoopPaths, *, path_env: str | None = None) -> dict[str, Any]:
    config = load_config(paths)
    bridges = config.get("agents", {}).get("bridges", {})
    rows: list[dict[str, Any]] = []

    for name, bridge in bridges.items():
        command = str(bridge.get("command", name))
        command_path = shutil.which(command, path=path_env or os.environ.get("PATH"))
        bridge_path = Path(str(bridge.get("path", ""))).expanduser()
        required_text = str(bridge.get("required_text", "Gura Loop"))
        bridge_exists = bridge_path.exists()
        bridge_has_trigger = False
        if bridge_exists and bridge_path.is_file():
            try:
                bridge_has_trigger = required_text in bridge_path.read_text(encoding="utf-8")
            except UnicodeDecodeError:
                bridge_has_trigger = False

        status = "ready"
        notes: list[str] = []
        if not command_path:
            status = "blocked"
            notes.append(f"missing command: {command}")
        if not bridge_exists:
            status = "blocked" if status == "blocked" else "warning"
            notes.append(f"missing bridge file: {bridge_path}")
        elif not bridge_has_trigger:
            status = "blocked" if status == "blocked" else "warning"
            notes.append(f"bridge file lacks trigger text: {required_text}")

        if name == "hermes":
            model = _hermes_model_hint()
            if model:
                notes.append(f"hermes model hint: {model}")
            else:
                status = "blocked" if status == "blocked" else "warning"
                notes.append("hermes provider/model not verified by static matrix")

        rows.append(
            {
                "agent": name,
                "command": command,
                "command_path": command_path,
                "bridge_path": str(bridge_path),
                "bridge_exists": bridge_exists,
                "bridge_has_trigger": bridge_has_trigger,
                "static_status": status,
                "live_status": "not_recorded",
                "status": status,
                "notes": notes,
            }
        )

    return {
        "type": "agent_matrix",
        "root": str(paths.root),
        "status": _matrix_status(rows),
        "agents": rows,
    }


def _matrix_status(rows: list[dict[str, Any]]) -> str:
    statuses = {row["status"] for row in rows}
    if "blocked" in statuses:
        return "blocked"
    if "warning" in statuses:
        return "ready_with_warnings"
    return "ready"


def _hermes_model_hint() -> str | None:
    config_path = Path.home() / ".hermes" / "config.yaml"
    if not config_path.exists():
        return None
    try:
        text = config_path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        return None
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("model:") or stripped.startswith("default_model:"):
            value = stripped.split(":", 1)[1].strip().strip("'\"")
            if value:
                return stripped
    return None
