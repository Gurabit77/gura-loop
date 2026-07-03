from __future__ import annotations

import json
import shlex
import time
from pathlib import Path
from typing import Any

from .codex_events import parse_jsonl, summarize_events
from .ledger import Ledger


def verify_event_log(
    ledger: Ledger,
    task_id: str,
    attempt_id: str | None = None,
    events_path: Path | None = None,
    require_session: bool = True,
    require_final: bool = False,
    require_turn_completed: bool = False,
    allow_errors: bool = False,
    allow_raw_text: bool = False,
) -> dict[str, Any]:
    ledger.get_task(task_id)
    attempt = ledger.get_attempt(task_id, attempt_id) if attempt_id else ledger.latest_attempt(task_id)
    if attempt is None:
        raise ValueError(f"No attempts found for task: {task_id}")

    resolved_events_path = events_path or Path(attempt["events_path"])
    final_path = Path(attempt["final_message_path"])
    ledger.update_task_state(task_id, "VERIFYING")

    started = time.monotonic()
    events = parse_jsonl(resolved_events_path)
    summary = summarize_events(events)
    counts = summary["counts"]
    checks = _build_checks(
        events_path=resolved_events_path,
        events_count=len(events),
        summary=summary,
        final_path=final_path,
        require_session=require_session,
        require_final=require_final,
        require_turn_completed=require_turn_completed,
        allow_errors=allow_errors,
        allow_raw_text=allow_raw_text,
    )
    passed = all(check["passed"] for check in checks)
    status = "passed" if passed else "failed"
    duration_ms = int((time.monotonic() - started) * 1000)

    command = _command_summary(
        task_id=task_id,
        attempt_id=attempt["id"],
        events_path=events_path,
        require_session=require_session,
        require_final=require_final,
        require_turn_completed=require_turn_completed,
        allow_errors=allow_errors,
        allow_raw_text=allow_raw_text,
    )
    evidence = {
        "task_id": task_id,
        "attempt_id": attempt["id"],
        "events_path": str(resolved_events_path),
        "final_message_path": str(final_path),
        "status": status,
        "summary": summary,
        "checks": checks,
    }
    log_path = _verification_log_path(attempt)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(
        json.dumps(evidence, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    result = ledger.add_verification(
        task_id=task_id,
        attempt_id=attempt["id"],
        command=command,
        status=status,
        exit_code=0 if passed else 1,
        duration_ms=duration_ms,
        summary=_human_summary(len(events), counts, summary),
        log_path=str(log_path),
        evidence_level="local",
    )
    _write_verify_json(attempt, result, evidence)
    ledger.update_task_state(task_id, "READY_FOR_REVIEW" if passed else "REPAIRING")
    return {"verification": result, "event_verification": evidence}


def _build_checks(
    events_path: Path,
    events_count: int,
    summary: dict[str, Any],
    final_path: Path,
    require_session: bool,
    require_final: bool,
    require_turn_completed: bool,
    allow_errors: bool,
    allow_raw_text: bool,
) -> list[dict[str, Any]]:
    counts = summary["counts"]
    checks = [
        {
            "name": "events_file_exists",
            "passed": events_path.exists(),
            "detail": str(events_path),
        },
        {
            "name": "events_present",
            "passed": events_count > 0,
            "detail": f"{events_count} events",
        },
    ]
    if require_session:
        checks.append(
            {
                "name": "session_present",
                "passed": bool(summary["session_id"]),
                "detail": summary["session_id"] or "missing",
            }
        )
    if require_turn_completed:
        checks.append(
            {
                "name": "turn_completed",
                "passed": counts.get("turn_completed", 0) > 0,
                "detail": str(counts.get("turn_completed", 0)),
            }
        )
    if require_final:
        checks.append(
            {
                "name": "final_message_present",
                "passed": final_path.exists() and final_path.stat().st_size > 0,
                "detail": str(final_path),
            }
        )
    checks.extend(
        [
            {
                "name": "no_error_events",
                "passed": allow_errors or not summary["last_error"],
                "detail": summary["last_error"] or "none",
            },
            {
                "name": "no_raw_text_events",
                "passed": allow_raw_text or counts.get("raw_text", 0) == 0,
                "detail": str(counts.get("raw_text", 0)),
            },
        ]
    )
    return checks


def _command_summary(
    task_id: str,
    attempt_id: str,
    events_path: Path | None,
    require_session: bool,
    require_final: bool,
    require_turn_completed: bool,
    allow_errors: bool,
    allow_raw_text: bool,
) -> str:
    parts = ["events", "verify", task_id, "--attempt-id", attempt_id]
    if events_path:
        parts.extend(["--events-path", str(events_path)])
    if not require_session:
        parts.append("--allow-missing-session")
    if require_final:
        parts.append("--require-final")
    if require_turn_completed:
        parts.append("--require-turn-completed")
    if allow_errors:
        parts.append("--allow-errors")
    if allow_raw_text:
        parts.append("--allow-raw-text")
    return " ".join(shlex.quote(part) for part in parts)


def _human_summary(
    events_count: int,
    counts: dict[str, int],
    summary: dict[str, Any],
) -> str:
    session = summary["session_id"] or "missing"
    last_error = summary["last_error"] or "none"
    turn_completed = counts.get("turn_completed", 0)
    return (
        f"events={events_count} session={session} "
        f"turn_completed={turn_completed} last_error={last_error}"
    )


def _verification_log_path(attempt: dict[str, Any]) -> Path:
    return Path(attempt["verify_path"]).parent / "logs" / "events-verify.log"


def _write_verify_json(
    attempt: dict[str, Any],
    result: dict[str, Any],
    evidence: dict[str, Any],
) -> None:
    verify_path = Path(attempt["verify_path"])
    verify_path.write_text(
        json.dumps(
            {"results": [result], "event_verification": evidence},
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
