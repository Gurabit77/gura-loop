from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .codex_events import extract_session_id, parse_lines, summarize_events
from .failure_classifier import classify_execution
from .ledger import Ledger
from .receipt import append_receipt


@dataclass(frozen=True)
class CodexExecOptions:
    sandbox: str = "workspace-write"
    model: str | None = None
    profile: str | None = None
    output_schema: str | None = None
    skip_git_repo_check: bool = False
    ephemeral: bool = False
    ignore_user_config: bool = False
    ignore_rules: bool = False
    resume_session_id: str | None = None
    resume_last: bool = False
    prompt_text: str | None = None
    prompt_file: str | None = None
    timeout_seconds: int = 1800
    dry_run: bool = False


def resolve_codex_binary() -> str:
    for env_name in ("GURA_CODEX_LOOP_CODEX_BIN", "CODEX_BIN", "AUTO_CODEX_BIN"):
        value = os.environ.get(env_name)
        if value:
            return value
    found = shutil.which("codex")
    if found:
        return found
    raise FileNotFoundError("Could not find codex binary in PATH.")


def build_command(
    codex_bin: str,
    cwd: Path,
    final_path: Path,
    options: CodexExecOptions,
) -> list[str]:
    if options.resume_session_id or options.resume_last:
        cmd = [codex_bin, "exec", "resume"]
        if options.resume_last:
            cmd.append("--last")
        if options.resume_session_id:
            cmd.append(options.resume_session_id)
        cmd.extend(["--json", "-o", str(final_path)])
        if options.skip_git_repo_check:
            cmd.append("--skip-git-repo-check")
        if options.ephemeral:
            cmd.append("--ephemeral")
        if options.ignore_user_config:
            cmd.append("--ignore-user-config")
        if options.ignore_rules:
            cmd.append("--ignore-rules")
        cmd.append("-")
        return cmd

    cmd = [
        codex_bin,
        "exec",
        "--json",
        "-o",
        str(final_path),
        "--cd",
        str(cwd),
        "--sandbox",
        options.sandbox,
    ]
    if options.skip_git_repo_check:
        cmd.append("--skip-git-repo-check")
    if options.ephemeral:
        cmd.append("--ephemeral")
    if options.ignore_user_config:
        cmd.append("--ignore-user-config")
    if options.ignore_rules:
        cmd.append("--ignore-rules")
    if options.model:
        cmd.extend(["--model", options.model])
    if options.profile:
        cmd.extend(["--profile", options.profile])
    if options.output_schema:
        cmd.extend(["--output-schema", options.output_schema])
    cmd.append("-")
    return cmd


def run_codex_attempt(
    ledger: Ledger,
    task_id: str,
    attempt_id: str | None = None,
    options: CodexExecOptions | None = None,
) -> dict[str, Any]:
    options = options or CodexExecOptions()
    attempt = ledger.get_attempt(task_id, attempt_id) if attempt_id else ledger.create_attempt(task_id, mode="codex_exec")
    attempt_id = attempt["id"]
    prompt_path = Path(attempt["prompt_path"])
    final_path = Path(attempt["final_message_path"])
    events_path = Path(attempt["events_path"])
    stdout_path = events_path.with_suffix(".stdout.jsonl")
    stderr_path = events_path.with_suffix(".stderr.log")
    command_path = events_path.with_suffix(".command.json")
    cwd = Path(attempt["worktree"]) if attempt.get("worktree") else ledger.paths.root
    prompt = resolve_prompt(prompt_path, options)
    codex_bin = resolve_codex_binary()
    command = build_command(codex_bin, cwd, final_path, options)

    command_record = {
        "command": command,
        "shell": " ".join(shlex.quote(part) for part in command),
        "cwd": str(cwd),
        "dry_run": options.dry_run,
    }
    command_path.write_text(
        json.dumps(command_record, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    append_receipt(
        ledger.paths.receipts,
        "codex_exec.started",
        {"task_id": task_id, "attempt_id": attempt_id, "dry_run": options.dry_run},
    )

    if options.dry_run:
        events_path.write_text("", encoding="utf-8")
        stdout_path.write_text("", encoding="utf-8")
        stderr_path.write_text("", encoding="utf-8")
        result = {
            "task_id": task_id,
            "attempt_id": attempt_id,
            "returncode": None,
            "dry_run": True,
            "command_path": str(command_path),
            "events_path": str(events_path),
            "final_message_path": str(final_path),
        }
        ledger.record_attempt_execution(
            task_id=task_id,
            attempt_id=attempt_id,
            codex_session_id=None,
            returncode=None,
            stdout_path=str(stdout_path),
            stderr_path=str(stderr_path),
            command_path=str(command_path),
        )
        return result

    try:
        proc = subprocess.run(
            command,
            input=prompt,
            cwd=cwd,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=options.timeout_seconds,
        )
        timed_out = False
        returncode: int | None = proc.returncode
        stdout = proc.stdout or ""
        stderr = proc.stderr or ""
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        returncode = None
        stdout = exc.stdout if isinstance(exc.stdout, str) else ""
        stderr = exc.stderr if isinstance(exc.stderr, str) else ""

    stdout_path.write_text(stdout, encoding="utf-8")
    stderr_path.write_text(stderr, encoding="utf-8")
    events_path.write_text(stdout, encoding="utf-8")
    events = parse_lines(stdout.splitlines())
    session_id = extract_session_id(events)
    summary = summarize_events(events)
    failure = classify_execution(returncode, stdout, stderr, events, timed_out=timed_out)

    ledger.record_attempt_execution(
        task_id=task_id,
        attempt_id=attempt_id,
        codex_session_id=session_id,
        returncode=returncode,
        stdout_path=str(stdout_path),
        stderr_path=str(stderr_path),
        command_path=str(command_path),
    )
    if failure.failure_class:
        ledger.finish_attempt(
            task_id,
            attempt_id,
            state="FAILED",
            summary=failure.reason,
            failure_class=failure.failure_class,
        )

    append_receipt(
        ledger.paths.receipts,
        "codex_exec.finished",
        {
            "task_id": task_id,
            "attempt_id": attempt_id,
            "returncode": returncode,
            "session_id": session_id,
            "failure_class": failure.failure_class,
        },
    )
    return {
        "task_id": task_id,
        "attempt_id": attempt_id,
        "returncode": returncode,
        "session_id": session_id,
        "failure": failure.__dict__,
        "events": summary,
        "command_path": str(command_path),
        "events_path": str(events_path),
        "final_message_path": str(final_path),
        "stdout_path": str(stdout_path),
        "stderr_path": str(stderr_path),
    }


def resolve_prompt(prompt_path: Path, options: CodexExecOptions) -> str:
    if options.prompt_text and options.prompt_file:
        raise ValueError("Use either prompt_text or prompt_file, not both.")
    if options.prompt_file:
        prompt = Path(options.prompt_file).read_text(encoding="utf-8")
    elif options.prompt_text is not None:
        prompt = options.prompt_text
    else:
        return prompt_path.read_text(encoding="utf-8")
    prompt_path.write_text(prompt.rstrip() + "\n", encoding="utf-8")
    return prompt_path.read_text(encoding="utf-8")
