from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


RUNTIME_DIR = ".gura-loop"
LEGACY_RUNTIME_DIR = ".codex-loop"


@dataclass(frozen=True)
class LoopPaths:
    root: Path

    @property
    def runtime(self) -> Path:
        preferred = self.root / RUNTIME_DIR
        legacy = self.legacy_runtime
        if preferred.exists() or not legacy.exists():
            return preferred
        return legacy

    @property
    def legacy_runtime(self) -> Path:
        return self.root / LEGACY_RUNTIME_DIR

    @property
    def config(self) -> Path:
        return self.runtime / "config.json"

    @property
    def ledger(self) -> Path:
        return self.runtime / "ledger.sqlite"

    @property
    def receipts(self) -> Path:
        return self.runtime / "receipts.ndjson"

    @property
    def tasks_dir(self) -> Path:
        return self.runtime / "tasks"

    @property
    def attempts_dir(self) -> Path:
        return self.runtime / "attempts"

    @property
    def context_dir(self) -> Path:
        return self.runtime / "context"

    @property
    def logs_dir(self) -> Path:
        return self.runtime / "logs"

    @property
    def baseline(self) -> Path:
        return self.runtime / "baseline.json"

    @property
    def worktree_base(self) -> Path:
        return self.root.parent / f"{self.root.name}.worktrees"


def resolve_root(root: str | None = None) -> Path:
    return Path(root or ".").expanduser().resolve()


def get_paths(root: str | None = None) -> LoopPaths:
    return LoopPaths(resolve_root(root))
