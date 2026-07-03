from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from .git_gateway import merge_gate
from .ledger import Ledger
from .receipt import append_receipt


def generate_review_pack(ledger: Ledger, task_id: str) -> Path:
    task = ledger.get_task(task_id)
    attempts = ledger.list_attempts(task_id)
    verifications = ledger.list_verifications(task_id)
    latest = attempts[-1] if attempts else None
    output_path = (
        Path(latest["review_path"])
        if latest
        else ledger.paths.tasks_dir / f"{task_id}.review.md"
    )

    lines = [
        f"# Review Pack: {task_id}",
        "",
        "## Task",
        "",
        f"- title: {task['title']}",
        f"- state: {task['state']}",
        f"- risk: {task['risk_level']}",
        f"- max_attempts: {task['max_attempts']}",
        "",
        "## Goal",
        "",
        task["goal"],
        "",
        "## Acceptance Criteria",
        "",
        *[f"- {item}" for item in task["acceptance_criteria"]],
        "",
        "## Attempts",
        "",
    ]

    if attempts:
        for attempt in attempts:
            lines.extend(
                [
                    f"### {attempt['id']}",
                    "",
                    f"- state: {attempt['state']}",
                    f"- mode: {attempt['mode']}",
                    f"- branch: {attempt.get('branch') or ''}",
                    f"- worktree: {attempt.get('worktree') or ''}",
                    f"- prompt: {attempt.get('prompt_path') or ''}",
                    f"- final: {attempt.get('final_message_path') or ''}",
                    "",
                ]
            )
    else:
        lines.extend(["No attempts yet.", ""])

    lines.extend(["## Verification", ""])
    if verifications:
        for item in verifications:
            lines.extend(
                [
                    f"- {item['id']}: {item['status']} `{item['command']}`",
                    f"  - exit_code: {item['exit_code']}",
                    f"  - evidence: {item['evidence_level']}",
                    f"  - log: {item.get('log_path') or ''}",
                ]
            )
    else:
        lines.append("No verifier evidence yet.")

    budget = ledger.budget_summary(task_id)
    lines.extend(["", "## Budget", ""])
    if budget["events"]:
        for unit, total in budget["totals"].items():
            lines.append(f"- total {unit}: {total:g}")
        for item in budget["events"]:
            lines.append(
                f"- {item['id']}: {item['kind']} {item['amount']:g} {item['unit']} {item['note']}"
            )
    else:
        lines.append("No budget events recorded.")

    gate = merge_gate(ledger, task_id)
    lines.extend(["", "## Merge Gate", ""])
    lines.append(f"- can_merge: {gate['can_merge']}")
    if gate["reasons"]:
        for reason in gate["reasons"]:
            lines.append(f"- reason: {reason}")
    else:
        lines.append("- reason: none")
    scope = gate.get("attempt_scope", {})
    if scope:
        lines.append(f"- attempt_scope: {scope.get('path') or 'none'}")
        lines.append(
            f"- attempt_scope_ignored_files: {len(scope.get('ignored_files', []))}"
        )
    if gate["changed_files"]:
        lines.append("- changed_files:")
        lines.extend([f"  - {path}" for path in gate["changed_files"]])
    else:
        lines.append("- changed_files: none")

    lines.extend(["", "## Git Evidence", ""])
    lines.extend(_git_evidence(ledger.paths.root))
    lines.extend(["", "## Decision Checklist", ""])
    lines.extend(
        [
            "- [ ] Verifier evidence reviewed",
            "- [ ] Diff reviewed",
            "- [ ] Human gate not required or explicitly approved",
            "- [ ] Next action recorded",
            "",
        ]
    )

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")
    append_receipt(
        ledger.paths.receipts,
        "review_pack.generated",
        {"task_id": task_id, "path": str(output_path)},
    )
    return output_path


def _git_evidence(root: Path) -> list[str]:
    if not (root / ".git").exists():
        return ["Not a git repository."]
    status = _run_git(root, "status", "--short", "--branch")
    diff_stat = _run_git(root, "diff", "--stat")
    lines = ["```text"]
    lines.append("$ git status --short --branch")
    lines.append(status or "(clean)")
    lines.append("")
    lines.append("$ git diff --stat")
    lines.append(diff_stat or "(no unstaged diff)")
    lines.append("```")
    return lines


def _run_git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    return proc.stdout.strip()
