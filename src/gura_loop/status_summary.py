from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from .ledger import Ledger


ATTENTION_STATES = {"NEEDS_HUMAN", "REPAIRING"}


def build_status_summary(ledger: Ledger) -> dict[str, Any]:
    tasks = ledger.list_tasks()
    counts = _state_counts(tasks)
    running = _tasks_in_state(tasks, "RUNNING")
    blocked = _tasks_in_state(tasks, "BLOCKED")
    attention = [task for task in tasks if task["state"] in ATTENTION_STATES]
    ready = _tasks_in_state(tasks, "READY_FOR_REVIEW")
    git = _git_state(ledger.paths.root)
    latest_commit = _latest_commit(ledger.paths.root)
    project_state = _project_state(
        tasks=tasks,
        running=running,
        attention=attention,
        tracked_changes=git["tracked_changes"],
        latest_commit=latest_commit,
    )

    return {
        "type": "status_summary",
        "root": str(ledger.paths.root),
        "project_state": project_state,
        "summary": _summary_text(project_state),
        "counts": {
            "total": len(tasks),
            "running": len(running),
            "ready_for_review": len(ready),
            "blocked": len(blocked),
            "needs_attention": len(attention),
            "by_state": counts,
        },
        "running_tasks": _task_refs(running),
        "blocked_tasks": _task_refs(blocked),
        "attention_tasks": _task_refs(attention),
        "latest_commit": latest_commit,
        "git": git,
        "next_action": _next_action(project_state),
    }


def _state_counts(tasks: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for task in tasks:
        state = task["state"]
        counts[state] = counts.get(state, 0) + 1
    return counts


def _tasks_in_state(tasks: list[dict[str, Any]], state: str) -> list[dict[str, Any]]:
    return [task for task in tasks if task["state"] == state]


def _task_refs(tasks: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [{"id": task["id"], "title": task["title"], "state": task["state"]} for task in tasks]


def _project_state(
    tasks: list[dict[str, Any]],
    running: list[dict[str, Any]],
    attention: list[dict[str, Any]],
    tracked_changes: list[str],
    latest_commit: dict[str, str] | None,
) -> str:
    if running:
        return "IN_PROGRESS"
    if attention:
        return "NEEDS_ATTENTION"
    if tracked_changes:
        return "LOCAL_CHANGES"
    if latest_commit and tasks:
        return "LOCAL_COMMITTED"
    if tasks:
        return "READY_FOR_REVIEW"
    return "NO_TASKS"


def _summary_text(project_state: str) -> str:
    summaries = {
        "IN_PROGRESS": "A loop attempt is currently running.",
        "NEEDS_ATTENTION": "One or more tasks need human attention or repair.",
        "LOCAL_CHANGES": "Runtime work exists and the repository has uncommitted tracked changes.",
        "LOCAL_COMMITTED": "Runtime work is committed locally; ignored audit state may remain in .gura-loop/.",
        "READY_FOR_REVIEW": "Runtime work is ready for human review but has no local commit yet.",
        "NO_TASKS": "No loop tasks have been created yet.",
    }
    return summaries[project_state]


def _next_action(project_state: str) -> str:
    actions = {
        "IN_PROGRESS": "Finish or inspect the running attempt.",
        "NEEDS_ATTENTION": "Review attention tasks before continuing.",
        "LOCAL_CHANGES": "Review changes, run verification, then commit or discard intentionally.",
        "LOCAL_COMMITTED": "Optional: amend author metadata or push after explicit approval.",
        "READY_FOR_REVIEW": "Review evidence and commit after approval.",
        "NO_TASKS": "Create a task or import external feedback.",
    }
    return actions[project_state]


def _git_state(root: Path) -> dict[str, Any]:
    if not _is_git_repo(root):
        return {
            "is_git_repo": False,
            "tracked_changes": [],
            "ignored_paths": [],
            "ignored_audit_only": False,
        }

    proc = subprocess.run(
        ["git", "status", "--porcelain=v1", "--ignored"],
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    tracked_changes: list[str] = []
    ignored_paths: list[str] = []
    for line in proc.stdout.splitlines():
        if len(line) < 4:
            continue
        path = line[3:]
        if line.startswith("!! "):
            ignored_paths.append(path)
        else:
            tracked_changes.append(path)

    return {
        "is_git_repo": True,
        "tracked_changes": sorted(tracked_changes),
        "ignored_paths": sorted(ignored_paths),
        "ignored_audit_only": bool(ignored_paths) and not tracked_changes,
    }


def _latest_commit(root: Path) -> dict[str, str] | None:
    if not _is_git_repo(root):
        return None
    proc = subprocess.run(
        ["git", "show", "-s", "--format=%H%x00%h%x00%s", "HEAD"],
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    if proc.returncode != 0:
        return None
    full_hash, short_hash, subject = proc.stdout.rstrip("\n").split("\0", 2)
    return {"hash": full_hash, "short": short_hash, "subject": subject}


def _is_git_repo(root: Path) -> bool:
    proc = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    return proc.returncode == 0 and proc.stdout.strip() == "true"
