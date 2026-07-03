from __future__ import annotations

from copy import deepcopy
from typing import Any


DEFAULT_UNITTEST = "PYTHONPATH=src python3 -m unittest discover -s tests"
DEFAULT_COMPILE = "PYTHONPATH=src python3 -m compileall -q src tests"


TASK_TEMPLATES: dict[str, dict[str, Any]] = {
    "bugfix": {
        "title_prefix": "Fix",
        "risk_level": "low",
        "max_attempts": 2,
        "allowed_paths": ["src", "tests", "docs"],
        "forbidden_paths": [],
        "validation_commands": [DEFAULT_UNITTEST, DEFAULT_COMPILE],
        "acceptance_criteria": [
            "The reported behavior is fixed.",
            "A regression test or explicit verification evidence exists.",
            "Configured verifiers pass.",
        ],
    },
    "refactor": {
        "title_prefix": "Refactor",
        "risk_level": "medium",
        "max_attempts": 2,
        "allowed_paths": ["src", "tests", "docs"],
        "forbidden_paths": [],
        "validation_commands": [DEFAULT_UNITTEST, DEFAULT_COMPILE],
        "acceptance_criteria": [
            "Behavior is preserved.",
            "The refactor reduces real complexity or duplication.",
            "Configured verifiers pass.",
        ],
    },
    "tests": {
        "title_prefix": "Improve tests for",
        "risk_level": "low",
        "max_attempts": 2,
        "allowed_paths": ["tests", "src"],
        "forbidden_paths": [],
        "validation_commands": [DEFAULT_UNITTEST],
        "acceptance_criteria": [
            "Tests cover the requested behavior or failure mode.",
            "The test suite passes.",
        ],
    },
    "docs": {
        "title_prefix": "Document",
        "risk_level": "low",
        "max_attempts": 1,
        "allowed_paths": ["README.md", "docs", "skills"],
        "forbidden_paths": [],
        "validation_commands": [DEFAULT_COMPILE],
        "acceptance_criteria": [
            "Documentation explains the user-facing workflow.",
            "Examples are runnable or clearly marked as illustrative.",
        ],
    },
    "governance": {
        "title_prefix": "Govern",
        "risk_level": "low",
        "max_attempts": 3,
        "allowed_paths": ["src", "tests", "docs", "README.md", "skills", "scripts"],
        "forbidden_paths": [],
        "validation_commands": [DEFAULT_UNITTEST, DEFAULT_COMPILE],
        "acceptance_criteria": [
            "Loop task, verifier, review pack, merge gate, and handoff evidence are produced.",
            "Human-gate boundaries remain explicit.",
            "Configured verifiers pass.",
        ],
    },
    "dogfood": {
        "title_prefix": "Dogfood",
        "risk_level": "low",
        "max_attempts": 3,
        "allowed_paths": [],
        "forbidden_paths": [],
        "validation_commands": [DEFAULT_UNITTEST, DEFAULT_COMPILE],
        "acceptance_criteria": [
            "The target project is exercised through Gura Loop rather than chat memory.",
            "Verifier and merge-gate evidence are recorded.",
            "Residual blockers are named with stop_reason evidence.",
        ],
    },
}


def list_templates() -> list[dict[str, Any]]:
    return [
        {
            "name": name,
            "risk_level": template["risk_level"],
            "max_attempts": template["max_attempts"],
            "allowed_paths": template["allowed_paths"],
            "validation_commands": template["validation_commands"],
            "acceptance_criteria": template["acceptance_criteria"],
        }
        for name, template in TASK_TEMPLATES.items()
    ]


def build_task_from_template(
    template_name: str,
    *,
    goal: str,
    title: str | None = None,
    source: str = "conversation",
    acceptance_criteria: list[str] | None = None,
    allowed_paths: list[str] | None = None,
    forbidden_paths: list[str] | None = None,
    validation_commands: list[str] | None = None,
    risk_level: str | None = None,
    max_attempts: int | None = None,
) -> dict[str, Any]:
    if template_name not in TASK_TEMPLATES:
        known = ", ".join(sorted(TASK_TEMPLATES))
        raise KeyError(f"Unknown task template: {template_name}. Known templates: {known}")

    template = deepcopy(TASK_TEMPLATES[template_name])
    return {
        "title": title or f"{template['title_prefix']} {goal.strip().splitlines()[0][:64]}",
        "goal": goal,
        "source": source,
        "acceptance_criteria": acceptance_criteria or template["acceptance_criteria"],
        "allowed_paths": allowed_paths if allowed_paths is not None else template["allowed_paths"],
        "forbidden_paths": forbidden_paths
        if forbidden_paths is not None
        else template["forbidden_paths"],
        "validation_commands": validation_commands
        if validation_commands
        else template["validation_commands"],
        "risk_level": risk_level or template["risk_level"],
        "max_attempts": max_attempts or template["max_attempts"],
    }
