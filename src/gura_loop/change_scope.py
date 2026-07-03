from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .baseline import collect_file_records, hash_file
from .paths import LoopPaths
from .receipt import append_receipt, now_iso


CHANGE_SCOPE_FILENAME = "change-scope.json"


def create_change_scope(
    paths: LoopPaths,
    task_id: str,
    attempt_id: str,
    attempt_dir: Path,
    root: Path,
    branch: str | None = None,
    base_commit: str | None = None,
) -> dict[str, Any]:
    files = collect_file_records(root)
    record = {
        "version": 1,
        "kind": "attempt_change_scope",
        "task_id": task_id,
        "attempt_id": attempt_id,
        "root": str(root),
        "branch": branch,
        "base_commit": base_commit,
        "created_at": now_iso(),
        "file_count": len(files),
        "files": files,
    }
    attempt_dir.mkdir(parents=True, exist_ok=True)
    path = attempt_dir / CHANGE_SCOPE_FILENAME
    path.write_text(
        json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    append_receipt(
        paths.receipts,
        "attempt.change_scope_snapshot",
        {
            "task_id": task_id,
            "attempt_id": attempt_id,
            "path": str(path),
            "root": str(root),
            "file_count": len(files),
        },
    )
    return record


def change_scope_path(attempt: dict[str, Any]) -> Path:
    prompt_path = attempt.get("prompt_path")
    if prompt_path:
        return Path(prompt_path).parent / CHANGE_SCOPE_FILENAME
    return Path(attempt["review_path"]).parent / CHANGE_SCOPE_FILENAME


def filter_unchanged_since_attempt(
    attempt: dict[str, Any] | None,
    changed_files: list[str],
    current_root: Path,
) -> tuple[list[str], dict[str, Any]]:
    if not attempt:
        return changed_files, {"exists": False, "ignored_files": []}

    path = change_scope_path(attempt)
    if not path.exists():
        return changed_files, {
            "exists": False,
            "path": str(path),
            "ignored_files": [],
            "reason": "attempt change scope snapshot is missing",
        }

    record = json.loads(path.read_text(encoding="utf-8"))
    recorded_root = Path(record.get("root", ""))
    if recorded_root.resolve() != current_root.resolve():
        return changed_files, {
            "exists": True,
            "path": str(path),
            "root": str(recorded_root),
            "ignored_files": [],
            "reason": "attempt change scope root does not match merge-gate root",
        }

    before = record.get("files", {})
    kept: list[str] = []
    ignored: list[str] = []
    for relative in changed_files:
        previous = before.get(relative)
        current = current_root / relative
        if (
            previous
            and current.is_file()
            and hash_file(current) == previous.get("sha256")
        ):
            ignored.append(relative)
            continue
        kept.append(relative)

    return kept, {
        "exists": True,
        "path": str(path),
        "root": str(recorded_root),
        "created_at": record.get("created_at"),
        "file_count": record.get("file_count", 0),
        "ignored_files": sorted(ignored),
        "changed_files": sorted(kept),
    }
