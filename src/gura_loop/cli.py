from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .actions_adapter import actions_log_to_task_args, gh_actions_run_to_task_args
from .agent_matrix import build_agent_matrix
from .autopilot import AutopilotOptions, run_autopilot
from .baseline import baseline_status, create_baseline
from .codex_events import parse_jsonl, summarize_events
from .config import load_config, validate_config
from .codex_executor import CodexExecOptions, run_codex_attempt
from .context_builder import write_context
from .doctor import run_doctor, run_preflight
from .event_verifier import verify_event_log
from .git_gateway import merge_gate
from .github_adapter import (
    gh_issue_to_task_args,
    gh_pr_feedback_to_task_args,
    issue_json_to_task_args,
    pr_feedback_json_to_task_args,
)
from .handoff import build_handoff_report
from .ledger import Ledger
from .paths import get_paths
from .policy import assess_task
from .review_pack import generate_review_pack
from .skill_installer import install_repo_skill
from .status_summary import build_status_summary
from .templates import build_task_from_template, list_templates
from .usage_budget import UsageRates, import_usage_budget
from .verifier import run_verifier
from .worktree import create_worktree


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    ledger = Ledger(get_paths(args.root))

    try:
        result = dispatch(args, ledger)
    except Exception as exc:  # pragma: no cover - CLI boundary
        print(f"error: {exc}", file=sys.stderr)
        return 1

    if result is not None:
        if args.json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        elif isinstance(result, str):
            print(result)
        else:
            print_human(result)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="loopctl")
    parser.add_argument("--root", default=".", help="Project root")
    parser.add_argument("--json", action="store_true", help="Emit JSON")
    sub = parser.add_subparsers(dest="command", required=True)

    init = sub.add_parser("init", help="Initialize .gura-loop")
    init.add_argument("--force", action="store_true")

    task = sub.add_parser("task", help="Task operations")
    task_sub = task.add_subparsers(dest="task_command", required=True)
    create = task_sub.add_parser("create")
    create.add_argument("--title", required=True)
    create.add_argument("--goal", required=True)
    create.add_argument("--source", default="conversation")
    create.add_argument("--acceptance", action="append", default=[])
    create.add_argument("--allowed-path", action="append", default=[])
    create.add_argument("--forbidden-path", action="append", default=[])
    create.add_argument("--validation-command", action="append", default=[])
    create.add_argument("--risk-level", default="low")
    create.add_argument("--max-attempts", type=int, default=2)
    update = task_sub.add_parser("update")
    update.add_argument("task_id")
    update.add_argument("--validation-command", action="append", default=[])
    update.add_argument("--state")
    update.add_argument("--reason", default="")
    repair_verifier = task_sub.add_parser("repair-verifier")
    repair_verifier.add_argument("task_id")
    repair_verifier.add_argument("--validation-command", action="append", required=True)
    repair_verifier.add_argument("--state", default="READY")
    repair_verifier.add_argument("--reason", default="")
    task_sub.add_parser("templates", help="List built-in task templates")
    wizard = task_sub.add_parser("wizard", help="Create a task from a built-in template")
    wizard.add_argument("template")
    wizard.add_argument("--goal", required=True)
    wizard.add_argument("--title")
    wizard.add_argument("--source", default="conversation")
    wizard.add_argument("--acceptance", action="append", default=[])
    wizard.add_argument("--allowed-path", action="append", default=[])
    wizard.add_argument("--forbidden-path", action="append", default=[])
    wizard.add_argument("--validation-command", action="append", default=[])
    wizard.add_argument("--risk-level")
    wizard.add_argument("--max-attempts", type=int)
    wizard.add_argument("--dry-run", action="store_true")
    import_issue = task_sub.add_parser("import-github-issue")
    import_issue.add_argument("issue_json")
    import_pr_feedback = task_sub.add_parser("import-github-pr-feedback")
    import_pr_feedback.add_argument("pr_json")
    import_gh = task_sub.add_parser("import-gh")
    import_gh.add_argument("--repo", required=True)
    import_gh.add_argument("--number", required=True, type=int)
    import_gh_pr_feedback = task_sub.add_parser("import-gh-pr-feedback")
    import_gh_pr_feedback.add_argument("--repo", required=True)
    import_gh_pr_feedback.add_argument("--number", required=True, type=int)
    import_actions_log = task_sub.add_parser("import-github-actions-log")
    import_actions_log.add_argument("log_path")
    import_actions_log.add_argument("--repo")
    import_actions_log.add_argument("--run-id")
    import_actions_log.add_argument("--workflow")
    import_actions_log.add_argument("--job")
    import_actions_log.add_argument("--url")
    import_actions_log.add_argument("--validation-command", action="append", default=[])
    import_gh_actions_run = task_sub.add_parser("import-gh-actions-run")
    import_gh_actions_run.add_argument("--repo", required=True)
    import_gh_actions_run.add_argument("--run-id", required=True)
    import_gh_actions_run.add_argument("--all-logs", action="store_true")
    import_gh_actions_run.add_argument("--validation-command", action="append", default=[])

    status = sub.add_parser("status", help="Show task status")
    status.add_argument("--summary", action="store_true", help="Show product-level project summary")

    handoff = sub.add_parser("handoff", help="Generate a project handoff report")
    handoff.add_argument("--output", help="Optional Markdown output path")

    attempt = sub.add_parser("attempt", help="Attempt operations")
    attempt_sub = attempt.add_subparsers(dest="attempt_command", required=True)
    start = attempt_sub.add_parser("start")
    start.add_argument("task_id")
    start.add_argument("--mode", choices=["inline", "codex_exec"], default="inline")
    start.add_argument("--worktree")
    start.add_argument("--branch")
    start.add_argument("--base-commit")
    finish = attempt_sub.add_parser("finish")
    finish.add_argument("task_id")
    finish.add_argument("attempt_id")
    finish.add_argument("--state", default="READY_FOR_REVIEW")
    finish.add_argument("--summary", required=True)
    finish.add_argument("--failure-class")
    run_codex = attempt_sub.add_parser("run-codex")
    run_codex.add_argument("task_id")
    run_codex.add_argument("--attempt-id")
    run_codex.add_argument("--sandbox", default="workspace-write")
    run_codex.add_argument("--model")
    run_codex.add_argument("--profile")
    run_codex.add_argument("--output-schema")
    run_codex.add_argument("--skip-git-repo-check", action="store_true")
    run_codex.add_argument("--ephemeral", action="store_true")
    run_codex.add_argument("--ignore-user-config", action="store_true")
    run_codex.add_argument("--ignore-rules", action="store_true")
    run_codex.add_argument("--resume-session-id")
    run_codex.add_argument("--resume-last", action="store_true")
    prompt_override = run_codex.add_mutually_exclusive_group()
    prompt_override.add_argument("--prompt-text")
    prompt_override.add_argument("--prompt-file")
    run_codex.add_argument("--timeout-seconds", type=int, default=1800)
    run_codex.add_argument("--dry-run", action="store_true")

    verify = sub.add_parser("verify", help="Run configured validation commands")
    verify.add_argument("task_id")
    verify.add_argument("--attempt-id")
    verify.add_argument("--timeout-seconds", type=int, default=600)

    review = sub.add_parser("review-pack", help="Generate review pack")
    review.add_argument("task_id")

    context = sub.add_parser("context", help="Context operations")
    context_sub = context.add_subparsers(dest="context_command", required=True)
    context_build = context_sub.add_parser("build")
    context_build.add_argument("task_id")
    context_build.add_argument("--output")

    policy = sub.add_parser("policy", help="Policy operations")
    policy_sub = policy.add_subparsers(dest="policy_command", required=True)
    policy_check = policy_sub.add_parser("check")
    policy_check.add_argument("task_id")

    config = sub.add_parser("config", help="Runtime config operations")
    config_sub = config.add_subparsers(dest="config_command", required=True)
    config_sub.add_parser("show")
    config_sub.add_parser("validate")

    doctor = sub.add_parser("doctor", help="Check local Gura Loop readiness")
    doctor.add_argument("--strict", action="store_true")

    sub.add_parser("preflight", help="Strict doctor check before autonomous runs")

    e2e = sub.add_parser("e2e", help="Cross-agent validation matrix")
    e2e_sub = e2e.add_subparsers(dest="e2e_command", required=True)
    e2e_sub.add_parser("matrix")

    events = sub.add_parser("events", help="Codex event operations")
    events_sub = events.add_subparsers(dest="events_command", required=True)
    events_parse = events_sub.add_parser("parse")
    events_parse.add_argument("jsonl_path")
    events_verify = events_sub.add_parser("verify")
    events_verify.add_argument("task_id")
    events_verify.add_argument("--attempt-id")
    events_verify.add_argument("--events-path")
    events_verify.add_argument("--allow-missing-session", action="store_true")
    events_verify.add_argument("--require-final", action="store_true")
    events_verify.add_argument("--require-turn-completed", action="store_true")
    events_verify.add_argument("--allow-errors", action="store_true")
    events_verify.add_argument("--allow-raw-text", action="store_true")

    budget = sub.add_parser("budget", help="Budget operations")
    budget_sub = budget.add_subparsers(dest="budget_command", required=True)
    budget_add = budget_sub.add_parser("add")
    budget_add.add_argument("--kind", required=True)
    budget_add.add_argument("--amount", required=True, type=float)
    budget_add.add_argument("--unit", default="usd")
    budget_add.add_argument("--task-id")
    budget_add.add_argument("--attempt-id")
    budget_add.add_argument("--note", default="")
    budget_status = budget_sub.add_parser("status")
    budget_status.add_argument("--task-id")
    budget_import_usage = budget_sub.add_parser("import-usage")
    budget_import_usage.add_argument("task_id")
    budget_import_usage.add_argument("--attempt-id")
    budget_import_usage.add_argument("--events-path")
    budget_import_usage.add_argument("--model")
    budget_import_usage.add_argument("--input-usd-per-million", type=float)
    budget_import_usage.add_argument("--cached-input-usd-per-million", type=float)
    budget_import_usage.add_argument("--output-usd-per-million", type=float)
    budget_import_usage.add_argument("--note", default="")
    budget_import_usage.add_argument("--allow-duplicate", action="store_true")

    baseline = sub.add_parser("baseline", help="Baseline snapshot operations")
    baseline_sub = baseline.add_subparsers(dest="baseline_command", required=True)
    baseline_snapshot = baseline_sub.add_parser("snapshot")
    baseline_snapshot.add_argument("--force", action="store_true")
    baseline_sub.add_parser("status")

    merge = sub.add_parser("merge-gate", help="Check whether a task is safe to merge/review")
    merge.add_argument("task_id")

    skill = sub.add_parser("skill", help="Skill operations")
    skill_sub = skill.add_subparsers(dest="skill_command", required=True)
    skill_install = skill_sub.add_parser("install")
    skill_install.add_argument("--dest-root")
    skill_install.add_argument("--force", action="store_true")

    worktree = sub.add_parser("worktree", help="Worktree operations")
    worktree_sub = worktree.add_subparsers(dest="worktree_command", required=True)
    worktree_create = worktree_sub.add_parser("create")
    worktree_create.add_argument("task_id")
    worktree_create.add_argument("--base", default="HEAD")

    autopilot = sub.add_parser("autopilot", help="Run bounded unattended loop automation")
    autopilot_sub = autopilot.add_subparsers(dest="autopilot_command", required=True)
    autopilot_run = autopilot_sub.add_parser("run")
    autopilot_run.add_argument("--task-id")
    autopilot_run.add_argument("--title")
    autopilot_run.add_argument("--goal")
    autopilot_run.add_argument("--source", default="conversation")
    autopilot_run.add_argument("--acceptance", action="append", default=[])
    autopilot_run.add_argument("--allowed-path", action="append", default=[])
    autopilot_run.add_argument("--forbidden-path", action="append", default=[])
    autopilot_run.add_argument("--validation-command", action="append", default=[])
    autopilot_run.add_argument("--risk-level", default="low")
    autopilot_run.add_argument("--max-attempts", type=int, default=2)
    autopilot_run.add_argument("--init-if-missing", action="store_true")
    autopilot_run.add_argument("--worker", choices=["none", "codex"], default="none")
    autopilot_run.add_argument("--max-cycles", type=int, default=10)
    autopilot_run.add_argument("--max-tasks", type=int, default=10)
    autopilot_run.add_argument("--timeout-seconds", type=int, default=600)
    autopilot_run.add_argument("--no-review-pack", action="store_true")
    autopilot_run.add_argument("--no-handoff", action="store_true")
    autopilot_run.add_argument("--sandbox", default="workspace-write")
    autopilot_run.add_argument("--model")
    autopilot_run.add_argument("--profile")
    autopilot_run.add_argument("--output-schema")
    autopilot_run.add_argument("--skip-git-repo-check", action="store_true")
    autopilot_run.add_argument("--ephemeral", action="store_true")
    autopilot_run.add_argument("--ignore-user-config", action="store_true")
    autopilot_run.add_argument("--ignore-rules", action="store_true")
    autopilot_run.add_argument("--dry-run", action="store_true")
    prompt_override = autopilot_run.add_mutually_exclusive_group()
    prompt_override.add_argument("--prompt-text")
    prompt_override.add_argument("--prompt-file")

    return parser


def dispatch(args: argparse.Namespace, ledger: Ledger) -> Any:
    if args.command == "init":
        ledger.init(force=args.force)
        return {"runtime": str(ledger.paths.runtime), "ledger": str(ledger.paths.ledger)}

    if args.command == "task" and args.task_command == "create":
        return ledger.create_task(
            title=args.title,
            goal=args.goal,
            source=args.source,
            acceptance_criteria=args.acceptance,
            allowed_paths=args.allowed_path,
            forbidden_paths=args.forbidden_path,
            validation_commands=args.validation_command,
            risk_level=args.risk_level,
            max_attempts=args.max_attempts,
        )

    if args.command == "task" and args.task_command == "update":
        if not args.validation_command:
            raise ValueError("task update requires at least one --validation-command")
        return ledger.update_task_validation_commands(
            args.task_id,
            args.validation_command,
            reason=args.reason,
            state=args.state,
        )

    if args.command == "task" and args.task_command == "repair-verifier":
        return ledger.update_task_validation_commands(
            args.task_id,
            args.validation_command,
            reason=args.reason,
            state=args.state,
        )

    if args.command == "task" and args.task_command == "templates":
        return {"type": "task_templates", "templates": list_templates()}

    if args.command == "task" and args.task_command == "wizard":
        task_args = build_task_from_template(
            args.template,
            goal=args.goal,
            title=args.title,
            source=args.source,
            acceptance_criteria=args.acceptance or None,
            allowed_paths=args.allowed_path or None,
            forbidden_paths=args.forbidden_path or None,
            validation_commands=args.validation_command or None,
            risk_level=args.risk_level,
            max_attempts=args.max_attempts,
        )
        if args.dry_run:
            return {"type": "task_wizard_preview", "template": args.template, "task": task_args}
        return ledger.create_task(**task_args)

    if args.command == "task" and args.task_command == "import-github-issue":
        task_args = issue_json_to_task_args(Path(args.issue_json))
        return ledger.create_task(**task_args)

    if args.command == "task" and args.task_command == "import-github-pr-feedback":
        task_args = pr_feedback_json_to_task_args(Path(args.pr_json))
        return ledger.create_task(**task_args)

    if args.command == "task" and args.task_command == "import-gh":
        task_args = gh_issue_to_task_args(args.repo, args.number)
        return ledger.create_task(**task_args)

    if args.command == "task" and args.task_command == "import-gh-pr-feedback":
        task_args = gh_pr_feedback_to_task_args(args.repo, args.number)
        return ledger.create_task(**task_args)

    if args.command == "task" and args.task_command == "import-github-actions-log":
        task_args = actions_log_to_task_args(
            Path(args.log_path),
            repo=args.repo,
            run_id=args.run_id,
            workflow=args.workflow,
            job=args.job,
            url=args.url,
            validation_commands=args.validation_command,
        )
        return ledger.create_task(**task_args)

    if args.command == "task" and args.task_command == "import-gh-actions-run":
        task_args = gh_actions_run_to_task_args(
            args.repo,
            args.run_id,
            failed_only=not args.all_logs,
            validation_commands=args.validation_command,
        )
        return ledger.create_task(**task_args)

    if args.command == "status":
        if args.summary:
            return build_status_summary(ledger)
        tasks = ledger.list_tasks()
        return {
            "root": str(ledger.paths.root),
            "tasks": [
                {
                    **task,
                    "attempts": ledger.list_attempts(task["id"]),
                    "verifications": ledger.list_verifications(task["id"]),
                }
                for task in tasks
            ],
        }

    if args.command == "handoff":
        return build_handoff_report(
            ledger,
            output=Path(args.output) if args.output else None,
        )

    if args.command == "attempt" and args.attempt_command == "start":
        return ledger.create_attempt(
            task_id=args.task_id,
            mode=args.mode,
            worktree=args.worktree,
            branch=args.branch,
            base_commit=args.base_commit,
        )

    if args.command == "attempt" and args.attempt_command == "finish":
        return ledger.finish_attempt(
            task_id=args.task_id,
            attempt_id=args.attempt_id,
            state=args.state,
            summary=args.summary,
            failure_class=args.failure_class,
        )

    if args.command == "attempt" and args.attempt_command == "run-codex":
        return run_codex_attempt(
            ledger,
            task_id=args.task_id,
            attempt_id=args.attempt_id,
            options=CodexExecOptions(
                sandbox=args.sandbox,
                model=args.model,
                profile=args.profile,
                output_schema=args.output_schema,
                skip_git_repo_check=args.skip_git_repo_check,
                ephemeral=args.ephemeral,
                ignore_user_config=args.ignore_user_config,
                ignore_rules=args.ignore_rules,
                resume_session_id=args.resume_session_id,
                resume_last=args.resume_last,
                prompt_text=args.prompt_text,
                prompt_file=args.prompt_file,
                timeout_seconds=args.timeout_seconds,
                dry_run=args.dry_run,
            ),
        )

    if args.command == "verify":
        return run_verifier(
            ledger,
            task_id=args.task_id,
            attempt_id=args.attempt_id,
            timeout_seconds=args.timeout_seconds,
        )

    if args.command == "review-pack":
        path = generate_review_pack(ledger, args.task_id)
        return {"review_pack": str(path)}

    if args.command == "context" and args.context_command == "build":
        path = write_context(
            ledger,
            args.task_id,
            output=Path(args.output) if args.output else None,
        )
        return {"context": str(path)}

    if args.command == "policy" and args.policy_command == "check":
        task = ledger.get_task(args.task_id)
        decision = assess_task(task, config=load_config(ledger.paths))
        return {
            "task_id": args.task_id,
            "needs_human": decision.needs_human,
            "reasons": decision.reasons,
            "recommended_sandbox": decision.recommended_sandbox,
            "max_attempts": decision.max_attempts,
        }

    if args.command == "config" and args.config_command == "show":
        return {"type": "runtime_config", "config": load_config(ledger.paths)}

    if args.command == "config" and args.config_command == "validate":
        checks = validate_config(load_config(ledger.paths))
        return {"type": "config_validation", "checks": checks}

    if args.command == "doctor":
        return run_doctor(ledger.paths, strict=args.strict)

    if args.command == "preflight":
        return run_preflight(ledger.paths)

    if args.command == "e2e" and args.e2e_command == "matrix":
        return build_agent_matrix(ledger.paths)

    if args.command == "events" and args.events_command == "parse":
        parsed = parse_jsonl(Path(args.jsonl_path))
        summary = summarize_events(parsed)
        return {
            "events": [event.__dict__ for event in parsed],
            "summary": summary,
        }

    if args.command == "events" and args.events_command == "verify":
        return verify_event_log(
            ledger,
            task_id=args.task_id,
            attempt_id=args.attempt_id,
            events_path=Path(args.events_path) if args.events_path else None,
            require_session=not args.allow_missing_session,
            require_final=args.require_final,
            require_turn_completed=args.require_turn_completed,
            allow_errors=args.allow_errors,
            allow_raw_text=args.allow_raw_text,
        )

    if args.command == "budget" and args.budget_command == "add":
        return ledger.add_budget_event(
            kind=args.kind,
            amount=args.amount,
            unit=args.unit,
            task_id=args.task_id,
            attempt_id=args.attempt_id,
            note=args.note,
        )

    if args.command == "budget" and args.budget_command == "status":
        return ledger.budget_summary(task_id=args.task_id)

    if args.command == "budget" and args.budget_command == "import-usage":
        return import_usage_budget(
            ledger,
            task_id=args.task_id,
            attempt_id=args.attempt_id,
            events_path=Path(args.events_path) if args.events_path else None,
            rates=UsageRates(
                input_usd_per_million=args.input_usd_per_million,
                cached_input_usd_per_million=args.cached_input_usd_per_million,
                output_usd_per_million=args.output_usd_per_million,
            ),
            model=args.model,
            note=args.note,
            allow_duplicate=args.allow_duplicate,
        )

    if args.command == "baseline" and args.baseline_command == "snapshot":
        return create_baseline(ledger.paths, force=args.force)

    if args.command == "baseline" and args.baseline_command == "status":
        return baseline_status(ledger.paths)

    if args.command == "merge-gate":
        return merge_gate(ledger, args.task_id)

    if args.command == "skill" and args.skill_command == "install":
        return install_repo_skill(
            ledger.paths.root,
            dest_root=Path(args.dest_root) if args.dest_root else None,
            force=args.force,
        )

    if args.command == "worktree" and args.worktree_command == "create":
        return create_worktree(ledger, args.task_id, base=args.base)

    if args.command == "autopilot" and args.autopilot_command == "run":
        return run_autopilot(
            ledger,
            AutopilotOptions(
                task_id=args.task_id,
                title=args.title,
                goal=args.goal,
                source=args.source,
                acceptance_criteria=tuple(args.acceptance),
                allowed_paths=tuple(args.allowed_path),
                forbidden_paths=tuple(args.forbidden_path),
                validation_commands=tuple(args.validation_command),
                risk_level=args.risk_level,
                max_attempts=args.max_attempts,
                init_if_missing=args.init_if_missing,
                worker=args.worker,
                max_cycles=args.max_cycles,
                max_tasks=args.max_tasks,
                timeout_seconds=args.timeout_seconds,
                generate_review=not args.no_review_pack,
                generate_handoff=not args.no_handoff,
                codex_options=CodexExecOptions(
                    sandbox=args.sandbox,
                    model=args.model,
                    profile=args.profile,
                    output_schema=args.output_schema,
                    skip_git_repo_check=args.skip_git_repo_check,
                    ephemeral=args.ephemeral,
                    ignore_user_config=args.ignore_user_config,
                    ignore_rules=args.ignore_rules,
                    prompt_text=args.prompt_text,
                    prompt_file=args.prompt_file,
                    timeout_seconds=args.timeout_seconds,
                    dry_run=args.dry_run,
                ),
            ),
        )

    raise ValueError(f"Unsupported command: {args.command}")


def print_human(result: Any) -> None:
    if isinstance(result, dict) and result.get("type") == "handoff_report":
        print(result["report"])
        if result.get("output"):
            print(f"handoff_report: {result['output']}")
        return

    if isinstance(result, dict) and result.get("type") == "status_summary":
        print("Status Summary")
        print(f"- state: {result['project_state']}")
        print(f"- summary: {result['summary']}")
        counts = result["counts"]
        print(
            "- tasks: "
            f"total={counts['total']} running={counts['running']} "
            f"ready_for_review={counts['ready_for_review']} "
            f"blocked={counts['blocked']} needs_attention={counts['needs_attention']}"
        )
        commit = result.get("latest_commit")
        if commit:
            print(f"- latest_commit: {commit['short']} {commit['subject']}")
        else:
            print("- latest_commit: none")
        git = result["git"]
        if git["is_git_repo"]:
            tracked = git["tracked_changes"]
            ignored = git["ignored_paths"]
            print(f"- tracked_changes: {len(tracked)}")
            print(f"- ignored_paths: {', '.join(ignored) if ignored else 'none'}")
        else:
            print("- git: not a repository")
        if result["running_tasks"]:
            print("- running_tasks:")
            for task in result["running_tasks"]:
                print(f"  - {task['id']} {task['title']}")
        else:
            print("- running_tasks: none")
        if result["blocked_tasks"]:
            print("- blocked_tasks:")
            for task in result["blocked_tasks"]:
                print(f"  - {task['id']} {task['title']}")
        else:
            print("- blocked_tasks: none")
        print(f"- next_action: {result['next_action']}")
        return

    if isinstance(result, dict) and result.get("type") == "autopilot_report":
        print("Autopilot Report")
        print(f"- run_id: {result['run_id']}")
        print(f"- root: {result['root']}")
        print(f"- worker: {result['worker']}")
        print(f"- stop_reason: {result['stop_reason']}")
        print(f"- stop_detail: {result['stop_detail']}")
        created = result.get("created_task")
        if created:
            print(f"- created_task: {created['id']} {created['title']}")
        if result["steps"]:
            print("- steps:")
            for step in result["steps"]:
                actions = ", ".join(step.get("actions", [])) or "none"
                print(
                    f"  - cycle={step['cycle']} task={step['task_id']} "
                    f"status={step['status']} actions={actions}"
                )
                print(f"    detail: {step['detail']}")
        else:
            print("- steps: none")
        summary = result["status_summary"]
        print(f"- project_state: {summary['project_state']}")
        print(f"- next_action: {summary['next_action']}")
        return

    if isinstance(result, dict) and result.get("type") == "doctor_report":
        print("Gura Loop Doctor")
        print(f"- mode: {result['mode']}")
        print(f"- status: {result['status']}")
        for check in result["checks"]:
            print(f"- {check['status']}: {check['name']} - {check['detail']}")
        return

    if isinstance(result, dict) and result.get("type") == "agent_matrix":
        print("Gura Loop Agent Matrix")
        print(f"- status: {result['status']}")
        for row in result["agents"]:
            notes = "; ".join(row["notes"]) if row["notes"] else "ok"
            print(
                f"- {row['status']}: {row['agent']} command={row['command']} "
                f"live={row['live_status']} notes={notes}"
            )
        return

    if isinstance(result, dict) and result.get("type") == "task_templates":
        print("Gura Loop Task Templates")
        for template in result["templates"]:
            print(
                f"- {template['name']}: risk={template['risk_level']} "
                f"max_attempts={template['max_attempts']}"
            )
        return

    if isinstance(result, dict) and result.get("type") == "task_wizard_preview":
        task = result["task"]
        print(f"Task Wizard Preview: {result['template']}")
        print(f"- title: {task['title']}")
        print(f"- risk_level: {task['risk_level']}")
        print(f"- validation_commands: {len(task['validation_commands'])}")
        return

    if isinstance(result, dict) and result.get("type") == "runtime_config":
        print(json.dumps(result["config"], ensure_ascii=False, indent=2))
        return

    if isinstance(result, dict) and result.get("type") == "config_validation":
        print("Gura Loop Config Validation")
        for check in result["checks"]:
            print(f"- {check['status']}: {check['name']} - {check['detail']}")
        return

    if isinstance(result, dict) and "tasks" in result:
        print(f"root: {result['root']}")
        if not result["tasks"]:
            print("tasks: none")
            return
        for task in result["tasks"]:
            print(f"{task['id']} [{task['state']}] {task['title']}")
            print(f"  risk: {task['risk_level']} attempts: {len(task['attempts'])}")
            latest_verify = task["verifications"][-1] if task["verifications"] else None
            if latest_verify:
                print(
                    "  latest verifier: "
                    f"{latest_verify['status']} {latest_verify['command']}"
                )
        return

    if isinstance(result, dict):
        for key, value in result.items():
            print(f"{key}: {value}")
        return

    if isinstance(result, list):
        for item in result:
            print_human(item)
        return

    print(result)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
