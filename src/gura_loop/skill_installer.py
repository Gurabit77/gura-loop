from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any


def install_repo_skill(
    repo_root: Path,
    dest_root: Path | None = None,
    skill_name: str = "gura-loop",
    force: bool = False,
) -> dict[str, Any]:
    source = repo_root / "skills" / skill_name
    if not source.exists():
        raise FileNotFoundError(f"Skill source not found: {source}")
    if not (source / "SKILL.md").exists():
        raise FileNotFoundError(f"Skill is missing SKILL.md: {source}")

    dest_root = dest_root or Path.home() / ".codex" / "skills"
    destination = dest_root.expanduser().resolve() / skill_name
    if destination.exists():
        if not force:
            raise FileExistsError(
                f"Destination already exists: {destination}. Use --force to replace it."
            )
        shutil.rmtree(destination)

    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(source, destination)
    return {
        "source": str(source),
        "destination": str(destination),
        "installed": True,
        "force": force,
    }
