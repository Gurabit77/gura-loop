from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from .baseline import filter_baseline_unchanged
from .change_scope import filter_unchanged_since_attempt
from .config import load_config
from .failure_classifier import classify_verifier
from .ledger import Ledger
from .policy import assess_changed_files


def merge_gate(ledger: Ledger, task_id: str) -> dict[str, Any]:
    task = ledger.get_task(task_id)
    attempt = ledger.latest_attempt(task_id)
    config = load_config(ledger.paths)
    root = Path(attempt["worktree"]) if attempt and attempt.get("worktree") else ledger.paths.root

    reasons: list[str] = []
    raw_changed_files = _changed_files(root)
    changed_files, baseline = filter_baseline_unchanged(
        ledger.paths,
        raw_changed_files,
        current_root=root,
    )
    changed_files, attempt_scope = filter_unchanged_since_attempt(
        attempt,
        changed_files,
        current_root=root,
    )
    policy = assess_changed_files(task, changed_files, config=config)
    reasons.extend(policy.reasons)

    verifications = _verifications_for_gate(ledger, task_id, attempt["id"] if attempt else None)
    verifier_statuses = [item["status"] for item in verifications]
    verifier = classify_verifier(verifier_statuses)
    if verifier.failure_class:
        reasons.append(verifier.reason)

    if not _is_git_repo(root):
        reasons.append(f"not a git repository: {root}")

    return {
        "task_id": task_id,
        "attempt_id": attempt["id"] if attempt else None,
        "root": str(root),
        "can_merge": not reasons,
        "reasons": reasons,
        "changed_files": changed_files,
        "raw_changed_files": raw_changed_files,
        "baseline": baseline,
        "attempt_scope": attempt_scope,
        "verifications": verifications,
        "verifier": verifier.__dict__,
        "policy": policy.__dict__,
    }


def _verifications_for_gate(
    ledger: Ledger, task_id: str, attempt_id: str | None
) -> list[dict[str, Any]]:
    verifications = ledger.list_verifications(task_id)
    if attempt_id is None:
        return verifications
    return [item for item in verifications if item.get("attempt_id") == attempt_id]


def _is_git_repo(root: Path) -> bool:
    proc = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    return proc.returncode == 0 and proc.stdout.strip() == "true"


def _changed_files(root: Path) -> list[str]:
    if not _is_git_repo(root):
        return []
    proc = subprocess.run(
        ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    files: list[str] = []
    fields = [field for field in proc.stdout.split(b"\0") if field]
    index = 0
    while index < len(fields):
        field = fields[index]
        if len(field) < 4:
            index += 1
            continue
        status = field[:2].decode("ascii", errors="replace")
        path = field[3:].decode("utf-8", errors="replace")
        if status.startswith("R") or status.startswith("C"):
            index += 1
            if index < len(fields):
                path = fields[index].decode("utf-8", errors="replace")
        files.append(path)
        index += 1
    return sorted(files)
