from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .ledger import Ledger
from .status_summary import build_status_summary


def build_handoff_report(ledger: Ledger, output: Path | None = None) -> dict[str, Any]:
    summary = build_status_summary(ledger)
    tasks = ledger.list_tasks()
    handoff_state = _handoff_state(summary)
    latest_verifiers = _latest_verifier_counts(ledger, tasks)
    release_readiness = ledger.paths.root / "docs" / "release-readiness.md"

    lines = [
        "# Gura Loop Handoff",
        "",
        f"- generated_at: {datetime.now(timezone.utc).isoformat(timespec='seconds')}",
        f"- root: {ledger.paths.root}",
        f"- handoff_state: {handoff_state}",
        f"- project_state: {summary['project_state']}",
        f"- summary: {summary['summary']}",
        f"- next_action: {summary['next_action']}",
        "",
        "## Completion Answer",
        "",
        _completion_answer(summary, handoff_state),
        "",
        "## Git State",
        "",
        *_git_lines(summary),
        "",
        "## Task Ledger",
        "",
        *_task_lines(summary, latest_verifiers),
        "",
        "## Blocked Task Interpretation",
        "",
        *_blocked_lines(summary),
        "",
        "## Handoff Boundary",
        "",
        "- `.gura-loop/` is local audit evidence and should remain uncommitted.",
        "- Remote push, pull request creation, merge, deploy, and credential setup require explicit human approval.",
        "- New product expansion should start as a new Loop task with its own verifier evidence.",
        "",
        "## Reference",
        "",
        f"- release_readiness: {_relative_or_missing(ledger.paths.root, release_readiness)}",
        "- status_command: `loopctl status --summary`",
        "- audit_command: `loopctl status`",
        "",
    ]
    report = "\n".join(lines)

    output_path = None
    if output is not None:
        output_path = output if output.is_absolute() else ledger.paths.root / output
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_text(report, encoding="utf-8")

    return {
        "type": "handoff_report",
        "handoff_state": handoff_state,
        "output": str(output_path) if output_path else None,
        "report": report,
        "summary": summary,
    }


def _handoff_state(summary: dict[str, Any]) -> str:
    if summary["running_tasks"]:
        return "in_progress"
    if summary["attention_tasks"]:
        return "needs_attention"
    if summary["git"]["tracked_changes"]:
        return "local_changes_need_review"
    if summary["latest_commit"]:
        return "local_committed_handoff_ready"
    if summary["counts"]["total"]:
        return "ready_for_review_no_commit"
    return "no_loop_tasks"


def _completion_answer(summary: dict[str, Any], handoff_state: str) -> str:
    answers = {
        "in_progress": "Not complete yet: at least one Loop attempt is still running.",
        "needs_attention": "Not complete yet: one or more tasks need human attention or repair.",
        "local_changes_need_review": "Not complete yet: the repository has uncommitted tracked changes.",
        "local_committed_handoff_ready": (
            "The local Loop work is complete and committed locally. Remaining actions are "
            "optional governance steps, such as author metadata cleanup or pushing after "
            "explicit approval."
        ),
        "ready_for_review_no_commit": (
            "The Loop has task evidence, but there is no local commit yet. Review the evidence "
            "and commit intentionally before handoff."
        ),
        "no_loop_tasks": "No Loop task has been created yet.",
    }
    return answers[handoff_state]


def _git_lines(summary: dict[str, Any]) -> list[str]:
    git = summary["git"]
    lines: list[str] = []
    if not git["is_git_repo"]:
        return ["- git_repo: false"]

    commit = summary["latest_commit"]
    if commit:
        lines.append(f"- latest_commit: {commit['short']} {commit['subject']}")
    else:
        lines.append("- latest_commit: none")
    lines.append(f"- tracked_changes: {len(git['tracked_changes'])}")
    if git["tracked_changes"]:
        lines.extend([f"  - {path}" for path in git["tracked_changes"]])
    lines.append(f"- ignored_paths: {_format_paths(git['ignored_paths'])}")
    return lines


def _task_lines(
    summary: dict[str, Any], latest_verifiers: dict[str, int]
) -> list[str]:
    counts = summary["counts"]
    lines = [
        f"- total: {counts['total']}",
        f"- running: {counts['running']}",
        f"- ready_for_review: {counts['ready_for_review']}",
        f"- blocked: {counts['blocked']}",
        f"- needs_attention: {counts['needs_attention']}",
        f"- latest_verifier_passed_tasks: {latest_verifiers['passed']}/{latest_verifiers['with_verifier']}",
    ]
    if summary["running_tasks"]:
        lines.append("- running_tasks:")
        lines.extend([f"  - {task['id']} {task['title']}" for task in summary["running_tasks"]])
    if summary["attention_tasks"]:
        lines.append("- attention_tasks:")
        lines.extend(
            [f"  - {task['id']} {task['title']}" for task in summary["attention_tasks"]]
        )
    return lines


def _blocked_lines(summary: dict[str, Any]) -> list[str]:
    blocked = summary["blocked_tasks"]
    if not blocked:
        return ["- blocked_tasks: none"]
    lines = [
        "- blocked_tasks:",
        *[f"  - {task['id']} {task['title']}" for task in blocked],
        (
            "- interpretation: Blocked tasks are audit evidence. They require new work only "
            "when they also appear as current attention/running work or when the next action "
            "says human review is required."
        ),
    ]
    return lines


def _latest_verifier_counts(ledger: Ledger, tasks: list[dict[str, Any]]) -> dict[str, int]:
    with_verifier = 0
    passed = 0
    for task in tasks:
        verifications = ledger.list_verifications(task["id"])
        if not verifications:
            continue
        with_verifier += 1
        if verifications[-1]["status"] == "passed":
            passed += 1
    return {"with_verifier": with_verifier, "passed": passed}


def _format_paths(paths: list[str], limit: int = 8) -> str:
    if not paths:
        return "none"
    shown = paths[:limit]
    suffix = "" if len(paths) <= limit else f", ... (+{len(paths) - limit} more)"
    return ", ".join(shown) + suffix


def _relative_or_missing(root: Path, path: Path) -> str:
    if not path.exists():
        return "missing"
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)
