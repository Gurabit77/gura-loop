from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .agent_matrix import build_agent_matrix
from .config import load_config, status_from_checks, validate_config
from .paths import LoopPaths


def run_doctor(paths: LoopPaths, *, strict: bool = False) -> dict[str, Any]:
    checks: list[dict[str, str]] = []

    _add(
        checks,
        "python",
        "passed" if sys.version_info >= (3, 10) else "failed",
        f"{sys.executable} {sys.version.split()[0]}",
    )
    _check_loopctl(checks)
    _check_runtime(paths, checks, strict=strict)
    _check_git(paths.root, checks, strict=strict)
    _check_config(paths, checks)

    matrix = build_agent_matrix(paths)
    for row in matrix["agents"]:
        status = _check_status(row["status"])
        if strict and status == "warning":
            status = "failed"
        detail_parts = []
        if row.get("command_path"):
            detail_parts.append(f"command={row['command_path']}")
        detail_parts.append(f"bridge={row['bridge_path']}")
        if row.get("notes"):
            detail_parts.extend(row["notes"])
        _add(checks, f"agent.{row['agent']}", status, "; ".join(detail_parts))

    status = status_from_checks(checks)
    return {
        "type": "doctor_report",
        "root": str(paths.root),
        "mode": "preflight" if strict else "doctor",
        "status": status,
        "checks": checks,
        "agent_matrix": matrix,
    }


def run_preflight(paths: LoopPaths) -> dict[str, Any]:
    return run_doctor(paths, strict=True)


def _check_loopctl(checks: list[dict[str, str]]) -> None:
    command = shutil.which("loopctl")
    if command:
        _add(checks, "loopctl", "passed", command)
    else:
        _add(checks, "loopctl", "warning", "global loopctl is not on PATH; module fallback can still work")


def _check_runtime(paths: LoopPaths, checks: list[dict[str, str]], *, strict: bool) -> None:
    if paths.runtime.exists():
        _add(checks, "runtime.exists", "passed", str(paths.runtime))
    else:
        _add(
            checks,
            "runtime.exists",
            "failed" if strict else "warning",
            f"runtime is not initialized: {paths.runtime}",
        )

    try:
        paths.runtime.mkdir(parents=True, exist_ok=True)
        probe = paths.runtime / ".doctor-write-test"
        probe.write_text("ok\n", encoding="utf-8")
        probe.unlink()
        _add(checks, "runtime.writable", "passed", str(paths.runtime))
    except OSError as exc:
        _add(checks, "runtime.writable", "failed", str(exc))


def _check_git(root: Path, checks: list[dict[str, str]], *, strict: bool) -> None:
    proc = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    if proc.returncode == 0 and proc.stdout.strip() == "true":
        _add(checks, "git.repo", "passed", str(root))
    else:
        _add(checks, "git.repo", "failed" if strict else "warning", "not a git repository")


def _check_config(paths: LoopPaths, checks: list[dict[str, str]]) -> None:
    config = load_config(paths)
    for check in validate_config(config):
        _add(checks, f"config.{check['name']}", check["status"], check["detail"])

    model = config.get("autopilot", {}).get("model")
    if model:
        _add(checks, "config.autopilot.model", "passed", f"model={model}")
    else:
        _add(
            checks,
            "config.autopilot.model",
            "warning",
            "no default model configured; pass --model for Codex worker runs",
        )

    if os.environ.get("OPENAI_API_KEY"):
        _add(checks, "env.OPENAI_API_KEY", "passed", "present")
    else:
        _add(checks, "env.OPENAI_API_KEY", "warning", "not set in current environment")


def _add(checks: list[dict[str, str]], name: str, status: str, detail: str) -> None:
    checks.append({"name": name, "status": status, "detail": detail})


def _check_status(matrix_status: str) -> str:
    if matrix_status == "ready":
        return "passed"
    if matrix_status == "blocked":
        return "failed"
    return "warning"
