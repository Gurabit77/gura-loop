from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

from .paths import LoopPaths
from .receipt import append_receipt, now_iso


def collect_file_records(root: Path) -> dict[str, dict[str, Any]]:
    return _current_files(root)


def hash_file(path: Path) -> str:
    return _sha256(path)


def create_baseline(paths: LoopPaths, force: bool = False) -> dict[str, Any]:
    if paths.baseline.exists() and not force:
        raise FileExistsError(f"Baseline already exists: {paths.baseline}")

    files = {
        relative: _file_record(paths.root / relative)
        for relative in _candidate_files(paths.root)
    }
    record = {
        "version": 1,
        "root": str(paths.root),
        "created_at": now_iso(),
        "file_count": len(files),
        "files": files,
    }
    paths.runtime.mkdir(parents=True, exist_ok=True)
    paths.baseline.write_text(
        json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    append_receipt(
        paths.receipts,
        "baseline.snapshot",
        {"path": str(paths.baseline), "file_count": len(files), "force": force},
    )
    return baseline_status(paths)


def baseline_status(paths: LoopPaths) -> dict[str, Any]:
    record = load_baseline(paths)
    current = _current_files(paths.root)
    changed: list[str] = []
    missing: list[str] = []
    new: list[str] = []

    if record:
        baseline_files = record["files"]
        for relative, info in baseline_files.items():
            if relative not in current:
                missing.append(relative)
            elif current[relative]["sha256"] != info["sha256"]:
                changed.append(relative)
        for relative in current:
            if relative not in baseline_files:
                new.append(relative)

    return {
        "path": str(paths.baseline),
        "exists": record is not None,
        "created_at": record.get("created_at") if record else None,
        "file_count": record.get("file_count", 0) if record else 0,
        "changed_files": sorted(changed),
        "missing_files": sorted(missing),
        "new_files": sorted(new),
    }


def load_baseline(paths: LoopPaths) -> dict[str, Any] | None:
    if not paths.baseline.exists():
        return None
    return json.loads(paths.baseline.read_text(encoding="utf-8"))


def filter_baseline_unchanged(
    paths: LoopPaths,
    changed_files: list[str],
    current_root: Path | None = None,
) -> tuple[list[str], dict[str, Any]]:
    if current_root is not None and current_root.resolve() != paths.root.resolve():
        return changed_files, {
            "exists": False,
            "ignored_files": [],
            "reason": "baseline only applies to the primary project root",
        }

    record = load_baseline(paths)
    if not record:
        return changed_files, {"exists": False, "ignored_files": []}

    baseline_files = record["files"]
    kept: list[str] = []
    ignored: list[str] = []
    for relative in changed_files:
        info = baseline_files.get(relative)
        current = paths.root / relative
        if info and current.is_file() and _sha256(current) == info["sha256"]:
            ignored.append(relative)
            continue
        kept.append(relative)

    return kept, {
        "exists": True,
        "path": str(paths.baseline),
        "created_at": record.get("created_at"),
        "file_count": record.get("file_count", 0),
        "ignored_files": sorted(ignored),
    }


def _current_files(root: Path) -> dict[str, dict[str, Any]]:
    return {
        relative: _file_record(root / relative)
        for relative in _candidate_files(root)
    }


def _candidate_files(root: Path) -> list[str]:
    if _is_git_repo(root):
        proc = subprocess.run(
            ["git", "ls-files", "--cached", "--others", "--exclude-standard", "-z"],
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=True,
        )
        return sorted(
            item.decode("utf-8", errors="replace")
            for item in proc.stdout.split(b"\0")
            if item
        )

    files: list[str] = []
    skipped_dirs = {
        ".git",
        ".gura-loop",
        ".gura-loop",
        "__pycache__",
        ".venv",
        "dist",
        "build",
    }
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(root)
        if any(part in skipped_dirs for part in relative.parts):
            continue
        files.append(relative.as_posix())
    return sorted(files)


def _file_record(path: Path) -> dict[str, Any]:
    stat = path.stat()
    return {
        "sha256": _sha256(path),
        "size": stat.st_size,
        "mtime_ns": stat.st_mtime_ns,
    }


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _is_git_repo(root: Path) -> bool:
    proc = subprocess.run(
        ["git", "rev-parse", "--is-inside-work-tree"],
        cwd=root,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
    )
    return proc.returncode == 0 and proc.stdout.strip() == "true"
