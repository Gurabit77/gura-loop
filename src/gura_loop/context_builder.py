from __future__ import annotations

from pathlib import Path
from typing import Any

from .ledger import Ledger
from .config import load_config
from .policy import assess_task


def build_context(ledger: Ledger, task_id: str) -> str:
    task = ledger.get_task(task_id)
    attempts = ledger.list_attempts(task_id)
    verifications = ledger.list_verifications(task_id)
    policy = assess_task(task, config=load_config(ledger.paths))

    lines = [
        "# Gura Loop Context",
        "",
        f"task_id: {task['id']}",
        f"title: {task['title']}",
        f"state: {task['state']}",
        f"risk_level: {task['risk_level']}",
        f"max_attempts: {task['max_attempts']}",
        f"needs_human: {policy.needs_human}",
        "",
        "## Goal",
        task["goal"],
        "",
        "## Acceptance Criteria",
        *[f"- {item}" for item in task["acceptance_criteria"]],
        "",
        "## Allowed Paths",
        *[f"- {item}" for item in task["allowed_paths"]],
        "",
        "## Forbidden Paths",
        *[f"- {item}" for item in task["forbidden_paths"]],
        "",
        "## Validation Commands",
        *[f"- `{item}`" for item in task["validation_commands"]],
        "",
        "## Policy",
        f"- recommended_sandbox: {policy.recommended_sandbox}",
        *[f"- human_gate_reason: {reason}" for reason in policy.reasons],
        "",
        "## Prior Attempts",
    ]

    if attempts:
        for attempt in attempts:
            lines.extend(
                [
                    f"- {attempt['id']}: {attempt['state']} mode={attempt['mode']}",
                ]
            )
    else:
        lines.append("- none")

    lines.extend(["", "## Verifier Evidence"])
    if verifications:
        for verification in verifications:
            lines.append(
                f"- {verification['id']}: {verification['status']} `{verification['command']}`"
            )
    else:
        lines.append("- none")

    return "\n".join(lines).rstrip() + "\n"


def write_context(ledger: Ledger, task_id: str, output: Path | None = None) -> Path:
    output = output or ledger.paths.context_dir / f"{task_id}.md"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(build_context(ledger, task_id), encoding="utf-8")
    return output
