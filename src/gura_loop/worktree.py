from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from .ledger import Ledger


def create_worktree(ledger: Ledger, task_id: str, base: str = "HEAD") -> dict[str, Any]:
    task = ledger.get_task(task_id)
    root = ledger.paths.root
    _ensure_git_repo(root)
    branch = f"codex/{task_id.lower()}-{_slug(task['title'])}"
    worktree = ledger.paths.worktree_base / task_id
    worktree.parent.mkdir(parents=True, exist_ok=True)

    if worktree.exists():
        raise FileExistsError(f"Worktree already exists: {worktree}")

    base_commit = _git(root, "rev-parse", base)
    _git(root, "worktree", "add", "-b", branch, str(worktree), base)
    ledger.update_task_state(task_id, "READY")
    return {
        "task_id": task_id,
        "branch": branch,
        "worktree": str(worktree),
        "base_commit": base_commit,
    }


def _ensure_git_repo(root: Path) -> None:
    try:
        _git(root, "rev-parse", "--is-inside-work-tree")
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"Not a git repository: {root}") from exc


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    return proc.stdout.strip()


def _slug(value: str) -> str:
    chars = []
    for char in value.lower():
        if char.isalnum():
            chars.append(char)
        elif chars and chars[-1] != "-":
            chars.append("-")
    slug = "".join(chars).strip("-")
    return slug[:40] or "task"

