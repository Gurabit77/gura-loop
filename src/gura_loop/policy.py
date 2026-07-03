from __future__ import annotations

from dataclasses import dataclass
from pathlib import PurePosixPath
from typing import Any


SENSITIVE_PATH_KEYWORDS = {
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
}

SECRET_PATH_KEYWORDS = {
    "secret",
    "secrets",
    ".env",
}

TEST_PATH_PARTS = {
    "__tests__",
    "test",
    "tests",
}


@dataclass(frozen=True)
class PolicyDecision:
    needs_human: bool
    reasons: list[str]
    recommended_sandbox: str
    max_attempts: int


def assess_task(task: dict[str, Any], config: dict[str, Any] | None = None) -> PolicyDecision:
    reasons: list[str] = []
    risk_level = task.get("risk_level", "low")
    if risk_level in {"high", "critical"}:
        reasons.append(f"risk_level={risk_level}")

    paths = [
        *task.get("allowed_paths", []),
        *task.get("forbidden_paths", []),
    ]
    sensitive = [path for path in paths if is_sensitive_path(path, config=config)]
    if sensitive:
        reasons.append(f"sensitive paths configured: {', '.join(sensitive)}")

    if not task.get("validation_commands"):
        reasons.append("no validation commands configured")

    if task.get("max_attempts", 1) > 3:
        reasons.append("max_attempts exceeds conservative limit")

    sandbox = "read-only" if reasons else "workspace-write"
    return PolicyDecision(
        needs_human=bool(reasons),
        reasons=reasons,
        recommended_sandbox=sandbox,
        max_attempts=min(int(task.get("max_attempts", 1)), _configured_max_attempts(config)),
    )


def assess_changed_files(
    task: dict[str, Any],
    changed_files: list[str],
    config: dict[str, Any] | None = None,
) -> PolicyDecision:
    reasons: list[str] = []
    allowed = task.get("allowed_paths", [])
    forbidden = task.get("forbidden_paths", [])

    for path in changed_files:
        if forbidden and any(_is_within(path, item) for item in forbidden):
            reasons.append(f"changed forbidden path: {path}")
        if allowed and not any(_is_within(path, item) for item in allowed):
            reasons.append(f"changed outside allowed paths: {path}")
        if is_sensitive_path(path, config=config):
            reasons.append(f"changed sensitive path: {path}")

    return PolicyDecision(
        needs_human=bool(reasons),
        reasons=reasons,
        recommended_sandbox="read-only" if reasons else "workspace-write",
        max_attempts=min(int(task.get("max_attempts", 1)), _configured_max_attempts(config)),
    )


def is_sensitive_path(path: str, config: dict[str, Any] | None = None) -> bool:
    lower = path.lower()
    posix_path = PurePosixPath(lower)
    parts = set(posix_path.parts)
    keywords = _keywords(config, "secret_path_keywords", SECRET_PATH_KEYWORDS)
    if not _is_test_path(posix_path):
        keywords = _keywords(config, "sensitive_path_keywords", SENSITIVE_PATH_KEYWORDS)
    return any(keyword in lower or keyword in parts for keyword in keywords)


def _is_test_path(path: PurePosixPath) -> bool:
    name = path.name
    parts = set(path.parts)
    return bool(
        parts.intersection(TEST_PATH_PARTS)
        or name.startswith("test_")
        or name.endswith("_test.py")
    )


def _is_within(path: str, prefix: str) -> bool:
    path = path.strip("/")
    prefix = prefix.strip("/")
    return path == prefix or path.startswith(prefix + "/")


def _configured_max_attempts(config: dict[str, Any] | None) -> int:
    if not config:
        return 3
    value = config.get("autopilot", {}).get("max_attempts", 3)
    return int(value) if isinstance(value, int) and value > 0 else 3


def _keywords(
    config: dict[str, Any] | None,
    key: str,
    default: set[str],
) -> set[str]:
    if not config:
        return default
    value = config.get("policy", {}).get(key)
    if isinstance(value, list) and all(isinstance(item, str) for item in value):
        return {item.lower() for item in value}
    return default
