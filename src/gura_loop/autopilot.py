from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .codex_executor import CodexExecOptions, run_codex_attempt
from .config import load_config
from .failure_classifier import repair_strategy_for_failure
from .git_gateway import merge_gate
from .handoff import build_handoff_report
from .ledger import Ledger
from .policy import assess_task
from .receipt import append_receipt, now_iso
from .review_pack import generate_review_pack
from .status_summary import build_status_summary
from .verifier import run_verifier


ACTIVE_STATES = {"NEW", "READY", "RUNNING", "VERIFYING", "REPAIRING", "FAILED"}
TERMINAL_ATTENTION_STATES = {"NEEDS_HUMAN", "BLOCKED"}


@dataclass(frozen=True)
class AutopilotOptions:
    task_id: str | None = None
    title: str | None = None
    goal: str | None = None
    source: str = "conversation"
    acceptance_criteria: tuple[str, ...] = ()
    allowed_paths: tuple[str, ...] = ()
    forbidden_paths: tuple[str, ...] = ()
    validation_commands: tuple[str, ...] = ()
    risk_level: str = "low"
    max_attempts: int = 2
    init_if_missing: bool = False
    worker: str = "none"
    max_cycles: int = 10
    max_tasks: int = 10
    timeout_seconds: int = 600
    generate_review: bool = True
    generate_handoff: bool = True
    codex_options: CodexExecOptions | None = None


def run_autopilot(ledger: Ledger, options: AutopilotOptions) -> dict[str, Any]:
    """Run bounded unattended loop governance until a stop condition is reached."""

    if not ledger.paths.ledger.exists():
        if options.init_if_missing or options.goal:
            ledger.init()
        else:
            raise FileNotFoundError(
                f"Loop runtime is not initialized: {ledger.paths.ledger}"
            )

    config = load_config(ledger.paths)
    options = _apply_config_defaults(options, config)

    created_task = None
    if options.goal:
        created_task = ledger.create_task(
            title=options.title or _title_from_goal(options.goal),
            goal=options.goal,
            source=options.source,
            acceptance_criteria=list(options.acceptance_criteria),
            allowed_paths=list(options.allowed_paths),
            forbidden_paths=list(options.forbidden_paths),
            validation_commands=list(options.validation_commands),
            risk_level=options.risk_level,
            max_attempts=options.max_attempts,
        )

    run_id = f"AUTOPILOT-{now_iso().replace(':', '').replace('+', 'Z')}"
    append_receipt(
        ledger.paths.receipts,
        "autopilot.started",
        {
            "run_id": run_id,
            "task_id": options.task_id,
            "created_task_id": created_task["id"] if created_task else None,
            "worker": options.worker,
            "max_cycles": options.max_cycles,
            "max_tasks": options.max_tasks,
        },
    )

    steps: list[dict[str, Any]] = []
    processed_tasks: set[str] = set()
    stop_reason = "completed"
    stop_detail = "All selected tasks reached governed completion."

    for cycle in range(1, options.max_cycles + 1):
        task = _next_task(ledger, options, processed_tasks, created_task)
        if task is None:
            if steps and all(step.get("status") == "completed" for step in steps):
                stop_reason = "completed"
                stop_detail = "All selected tasks reached governed completion."
            else:
                stop_reason = "no_work"
                stop_detail = "No active or reviewable tasks remain."
            break

        if len(processed_tasks) >= options.max_tasks and task["id"] not in processed_tasks:
            stop_reason = "max_tasks"
            stop_detail = f"Reached max_tasks={options.max_tasks}."
            break

        step = _run_task_cycle(ledger, task, options, cycle, config)
        steps.append(step)
        append_receipt(
            ledger.paths.receipts,
            "autopilot.step",
            {"run_id": run_id, "cycle": cycle, **_receipt_step(step)},
        )

        if step["status"] == "completed":
            processed_tasks.add(task["id"])
            continue

        stop_reason = step["status"]
        stop_detail = step["detail"]
        break
    else:
        stop_reason = "max_cycles"
        stop_detail = f"Reached max_cycles={options.max_cycles}."

    summary = build_status_summary(ledger)
    handoff = build_handoff_report(ledger) if options.generate_handoff else None
    result = {
        "type": "autopilot_report",
        "run_id": run_id,
        "root": str(ledger.paths.root),
        "worker": options.worker,
        "created_task": created_task,
        "stop_reason": stop_reason,
        "stop_detail": stop_detail,
        "steps": steps,
        "status_summary": summary,
        "handoff": handoff,
    }
    append_receipt(
        ledger.paths.receipts,
        "autopilot.finished",
        {
            "run_id": run_id,
            "stop_reason": stop_reason,
            "stop_detail": stop_detail,
            "steps": len(steps),
        },
    )
    return result


def _run_task_cycle(
    ledger: Ledger,
    task: dict[str, Any],
    options: AutopilotOptions,
    cycle: int,
    config: dict[str, Any],
) -> dict[str, Any]:
    task_id = task["id"]
    step: dict[str, Any] = {
        "cycle": cycle,
        "task_id": task_id,
        "task_state": task["state"],
        "actions": [],
    }

    if task["state"] in TERMINAL_ATTENTION_STATES:
        return {
            **step,
            "status": "human_gate",
            "detail": f"Task is already in {task['state']}.",
        }

    policy = assess_task(task, config=config)
    step["policy"] = policy.__dict__
    if policy.needs_human:
        ledger.update_task_state(task_id, "NEEDS_HUMAN")
        return {
            **step,
            "status": "human_gate",
            "detail": "; ".join(policy.reasons),
        }

    attempts = ledger.list_attempts(task_id)
    max_attempts = min(int(task["max_attempts"]), policy.max_attempts)
    if task["state"] != "READY_FOR_REVIEW" and len(attempts) >= max_attempts:
        ledger.update_task_state(task_id, "NEEDS_HUMAN")
        return {
            **step,
            "status": "max_attempts",
            "detail": f"Reached max_attempts={max_attempts}.",
        }

    attempt = ledger.latest_attempt(task_id)
    if task["state"] != "READY_FOR_REVIEW":
        if options.worker == "codex":
            codex_result = run_codex_attempt(
                ledger,
                task_id=task_id,
                options=options.codex_options or CodexExecOptions(),
            )
            step["actions"].append("codex_worker")
            step["codex"] = codex_result
            failure = codex_result.get("failure", {})
            if failure.get("needs_human"):
                ledger.update_task_state(task_id, "NEEDS_HUMAN")
                return {
                    **step,
                    "status": "human_gate",
                    "detail": failure.get("reason", "Codex worker requested human attention."),
                }
            if failure.get("failure_class"):
                latest_attempts = ledger.list_attempts(task_id)
                if len(latest_attempts) >= max_attempts:
                    ledger.update_task_state(task_id, "NEEDS_HUMAN")
                    return {
                        **step,
                        "status": "max_attempts",
                        "detail": failure.get("reason", "Codex worker failed."),
                    }
                return {
                    **step,
                    "status": "continue",
                    "detail": failure.get("reason", "Codex worker failed; retry allowed."),
                }
            attempt = ledger.latest_attempt(task_id)
        elif attempt is None or attempt["state"] != "RUNNING":
            attempt = ledger.create_attempt(task_id)
            step["actions"].append("inline_attempt")

        verification = run_verifier(
            ledger,
            task_id=task_id,
            attempt_id=attempt["id"] if attempt else None,
            timeout_seconds=options.timeout_seconds,
        )
        step["actions"].append("verify")
        step["verification"] = verification
        latest_attempt = ledger.latest_attempt(task_id)
        if all(item["status"] == "passed" for item in verification):
            if latest_attempt:
                ledger.finish_attempt(
                    task_id,
                    latest_attempt["id"],
                    state="READY_FOR_REVIEW",
                    summary="Autopilot verifier passed.",
                )
        else:
            failure = _primary_verifier_failure(verification)
            if latest_attempt:
                ledger.finish_attempt(
                    task_id,
                    latest_attempt["id"],
                    state="REPAIRING",
                    summary=_verifier_failure_detail(failure),
                    failure_class=failure["failure_class"],
                )
            if failure["needs_human"] or any(item["status"] == "skipped" for item in verification):
                ledger.update_task_state(task_id, "NEEDS_HUMAN")
                return {
                    **step,
                    "status": "human_gate",
                    "detail": _verifier_failure_detail(failure),
                }
            if options.worker == "codex" and len(ledger.list_attempts(task_id)) < max_attempts:
                return {
                    **step,
                    "status": "continue",
                    "detail": _verifier_failure_detail(failure),
                }
            return {
                **step,
                "status": "repair_needed",
                "detail": _verifier_failure_detail(failure),
            }

    if options.generate_review:
        review_path = generate_review_pack(ledger, task_id)
        step["actions"].append("review_pack")
        step["review_pack"] = str(review_path)

    gate = merge_gate(ledger, task_id)
    step["actions"].append("merge_gate")
    step["merge_gate"] = gate
    if not gate["can_merge"]:
        ledger.update_task_state(task_id, "NEEDS_HUMAN")
        return {
            **step,
            "status": "human_gate",
            "detail": "; ".join(gate["reasons"]) or "Merge gate requires attention.",
        }

    return {
        **step,
        "status": "completed",
        "detail": "Verifier, review pack, and merge gate passed.",
    }


def _next_task(
    ledger: Ledger,
    options: AutopilotOptions,
    processed_tasks: set[str],
    created_task: dict[str, Any] | None,
) -> dict[str, Any] | None:
    if options.task_id:
        task = ledger.get_task(options.task_id)
        return None if task["id"] in processed_tasks else task
    if created_task and created_task["id"] not in processed_tasks:
        return ledger.get_task(created_task["id"])
    for task in ledger.list_tasks():
        if task["id"] in processed_tasks:
            continue
        if task["state"] in ACTIVE_STATES or task["state"] == "READY_FOR_REVIEW":
            return task
        if task["state"] in TERMINAL_ATTENTION_STATES:
            return task
    return None


def _title_from_goal(goal: str) -> str:
    first_line = goal.strip().splitlines()[0] if goal.strip() else "Autopilot task"
    return first_line[:80] or "Autopilot task"


def _apply_config_defaults(
    options: AutopilotOptions,
    config: dict[str, Any],
) -> AutopilotOptions:
    autopilot = config.get("autopilot", {})
    codex_flags = autopilot.get("codex_flags", {})
    codex_options = options.codex_options or CodexExecOptions()
    if options.codex_options is None:
        codex_options = CodexExecOptions(
            sandbox=str(codex_flags.get("sandbox", codex_options.sandbox)),
            model=autopilot.get("model") or codex_options.model,
            skip_git_repo_check=bool(
                codex_flags.get("skip_git_repo_check", codex_options.skip_git_repo_check)
            ),
            ephemeral=bool(codex_flags.get("ephemeral", codex_options.ephemeral)),
            ignore_user_config=bool(
                codex_flags.get("ignore_user_config", codex_options.ignore_user_config)
            ),
            ignore_rules=bool(codex_flags.get("ignore_rules", codex_options.ignore_rules)),
            timeout_seconds=codex_options.timeout_seconds,
            dry_run=codex_options.dry_run,
        )
    configured_worker = str(autopilot.get("worker", "none"))
    return AutopilotOptions(
        task_id=options.task_id,
        title=options.title,
        goal=options.goal,
        source=options.source,
        acceptance_criteria=options.acceptance_criteria,
        allowed_paths=options.allowed_paths,
        forbidden_paths=options.forbidden_paths,
        validation_commands=options.validation_commands,
        risk_level=options.risk_level,
        max_attempts=options.max_attempts,
        init_if_missing=options.init_if_missing,
        worker=options.worker if options.worker != "none" else configured_worker,
        max_cycles=options.max_cycles
        if options.max_cycles != 10
        else int(autopilot.get("max_cycles", 10)),
        max_tasks=options.max_tasks
        if options.max_tasks != 10
        else int(autopilot.get("max_tasks", 10)),
        timeout_seconds=options.timeout_seconds
        if options.timeout_seconds != 600
        else int(autopilot.get("timeout_seconds", 600)),
        generate_review=options.generate_review,
        generate_handoff=options.generate_handoff,
        codex_options=codex_options,
    )


def _primary_verifier_failure(verification: list[dict[str, Any]]) -> dict[str, Any]:
    failed = [item for item in verification if item.get("status") != "passed"]
    if not failed:
        return {
            "failure_class": None,
            "needs_human": False,
            "repair_strategy": repair_strategy_for_failure(None),
            "summary": "Verifier passed.",
        }
    priority = {
        "missing_verifier": 0,
        "auth": 1,
        "permission_denied": 2,
        "model_unsupported": 3,
        "command_not_found": 4,
        "environment_missing": 5,
        "verifier_config_error": 6,
        "test_failure": 7,
        "lint_failure": 8,
        "typecheck_failure": 9,
        "verifier_failed": 10,
    }
    primary = sorted(
        failed,
        key=lambda item: priority.get(str(item.get("failure_class")), 99),
    )[0]
    failure_class = primary.get("failure_class") or "verifier_failed"
    return {
        "failure_class": failure_class,
        "needs_human": bool(primary.get("needs_human")),
        "repair_strategy": primary.get("repair_strategy")
        or repair_strategy_for_failure(str(failure_class)),
        "summary": primary.get("summary", "Verifier failed."),
    }


def _verifier_failure_detail(failure: dict[str, Any]) -> str:
    strategy = failure.get("repair_strategy") or repair_strategy_for_failure(
        failure.get("failure_class")
    )
    return (
        f"Verifier failed: failure_class={failure.get('failure_class')}; "
        f"repair_action={strategy.get('action')}; {strategy.get('detail')}"
    )


def _receipt_step(step: dict[str, Any]) -> dict[str, Any]:
    return {
        "task_id": step.get("task_id"),
        "status": step.get("status"),
        "detail": step.get("detail"),
        "actions": step.get("actions", []),
    }
