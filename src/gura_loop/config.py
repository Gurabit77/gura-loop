from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

from .paths import LoopPaths


CONFIG_VERSION = 2


def default_config(paths: LoopPaths) -> dict[str, Any]:
    """Return the structured runtime policy config for a project."""

    home = Path.home()

    return {
        "version": CONFIG_VERSION,
        "runtime": {
            "default_max_attempts": 2,
            "default_risk_level": "low",
            "worktree_base": str(paths.worktree_base),
        },
        "autopilot": {
            "worker": "none",
            "model": None,
            "max_attempts": 3,
            "max_cycles": 10,
            "max_tasks": 10,
            "timeout_seconds": 600,
            "budget": {
                "max_estimated_usd": None,
                "max_worker_runs": 3,
            },
            "codex_flags": {
                "sandbox": "workspace-write",
                "ephemeral": True,
                "ignore_user_config": True,
                "ignore_rules": True,
                "skip_git_repo_check": True,
            },
        },
        "policy": {
            "human_gate_paths": [
                "auth",
                "payment",
                "security",
                "infra",
                "deploy",
                "migration",
                "secrets",
            ],
            "sensitive_path_keywords": [
                "auth",
                "payment",
                "security",
                "infra",
                "deploy",
                "deployment",
                "migration",
                "migrations",
                "secret",
                "secrets",
                ".env",
            ],
            "secret_path_keywords": ["secret", "secrets", ".env"],
            "default_allowed_paths": [],
            "default_forbidden_paths": [],
        },
        "verifiers": {
            "default_commands": [],
            "template_commands": {
                "python_unittest": "PYTHONPATH=src python3 -m unittest discover -s tests",
                "compileall": "PYTHONPATH=src python3 -m compileall -q src tests",
                "skill_validate": "python3 -c \"from pathlib import Path; assert Path('skills/gura-loop/SKILL.md').exists()\"",
            },
        },
        "agents": {
            "bridges": {
                "codex": {
                    "command": "codex",
                    "path": str(home / ".codex" / "skills" / "gura-loop" / "SKILL.md"),
                    "required_text": "Gura Loop",
                },
                "claude_code": {
                    "command": "claude",
                    "path": str(home / ".claude" / "CLAUDE.md"),
                    "required_text": "Gura Loop",
                },
                "mimo": {
                    "command": "mimo",
                    "path": str(home / ".mimo" / "CLAUDE.md"),
                    "required_text": "Gura Loop",
                },
                "mimo_code": {
                    "command": "mimo-code",
                    "path": str(home / ".mimo" / "CLAUDE.md"),
                    "required_text": "Gura Loop",
                },
                "hermes": {
                    "command": "hermes",
                    "path": str(home / ".hermes" / "CLAUDE.md"),
                    "required_text": "Gura Loop",
                },
            }
        },
    }


def load_config(paths: LoopPaths) -> dict[str, Any]:
    if not paths.config.exists():
        return default_config(paths)
    raw = json.loads(paths.config.read_text(encoding="utf-8"))
    return normalize_config(raw, paths)


def save_config(paths: LoopPaths, config: dict[str, Any]) -> None:
    paths.runtime.mkdir(parents=True, exist_ok=True)
    paths.config.write_text(
        json.dumps(normalize_config(config, paths), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def normalize_config(raw: dict[str, Any] | None, paths: LoopPaths) -> dict[str, Any]:
    config = default_config(paths)
    raw = raw or {}
    _deep_update(config, raw)

    # Migrate the legacy v1 flat keys into the structured schema.
    runtime = config.setdefault("runtime", {})
    policy = config.setdefault("policy", {})
    if "default_max_attempts" in raw:
        runtime["default_max_attempts"] = raw["default_max_attempts"]
    if "default_risk_level" in raw:
        runtime["default_risk_level"] = raw["default_risk_level"]
    if "worktree_base" in raw:
        runtime["worktree_base"] = raw["worktree_base"]
    if "human_gate_paths" in raw:
        policy["human_gate_paths"] = raw["human_gate_paths"]

    config["version"] = CONFIG_VERSION
    return config


def validate_config(config: dict[str, Any]) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []

    def add(name: str, status: str, detail: str) -> None:
        checks.append({"name": name, "status": status, "detail": detail})

    if config.get("version") == CONFIG_VERSION:
        add("version", "passed", f"version={CONFIG_VERSION}")
    else:
        add("version", "failed", f"expected version={CONFIG_VERSION}")

    runtime = config.get("runtime", {})
    if isinstance(runtime.get("default_max_attempts"), int):
        add("runtime.default_max_attempts", "passed", "integer configured")
    else:
        add("runtime.default_max_attempts", "failed", "must be an integer")

    autopilot = config.get("autopilot", {})
    worker = autopilot.get("worker")
    if worker in {"none", "codex"}:
        add("autopilot.worker", "passed", f"worker={worker}")
    else:
        add("autopilot.worker", "failed", "must be none or codex")

    for key in ("max_attempts", "max_cycles", "max_tasks", "timeout_seconds"):
        value = autopilot.get(key)
        if isinstance(value, int) and value > 0:
            add(f"autopilot.{key}", "passed", f"{key}={value}")
        else:
            add(f"autopilot.{key}", "failed", "must be a positive integer")

    policy = config.get("policy", {})
    for key in ("human_gate_paths", "sensitive_path_keywords", "secret_path_keywords"):
        value = policy.get(key)
        if isinstance(value, list) and all(isinstance(item, str) for item in value):
            add(f"policy.{key}", "passed", f"{len(value)} entries")
        else:
            add(f"policy.{key}", "failed", "must be a list of strings")

    verifiers = config.get("verifiers", {})
    commands = verifiers.get("default_commands", [])
    if isinstance(commands, list) and all(isinstance(item, str) for item in commands):
        add("verifiers.default_commands", "passed", f"{len(commands)} commands")
    else:
        add("verifiers.default_commands", "failed", "must be a list of strings")

    return checks


def status_from_checks(checks: list[dict[str, str]]) -> str:
    statuses = {check["status"] for check in checks}
    if "failed" in statuses:
        return "blocked"
    if "warning" in statuses:
        return "ready_with_warnings"
    return "ready"


def _deep_update(target: dict[str, Any], source: dict[str, Any]) -> None:
    for key, value in source.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_update(target[key], value)
        else:
            target[key] = deepcopy(value)
