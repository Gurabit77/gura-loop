from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path
from typing import Any

from .failure_classifier import classify_verifier_result, repair_strategy_for_failure
from .ledger import Ledger


def run_verifier(
    ledger: Ledger,
    task_id: str,
    attempt_id: str | None = None,
    timeout_seconds: int = 600,
) -> list[dict[str, Any]]:
    task = ledger.get_task(task_id)
    attempt = None
    if attempt_id:
        attempt = ledger.get_attempt(task_id, attempt_id)
    else:
        attempt = ledger.latest_attempt(task_id)

    commands = task["validation_commands"]
    if not commands:
        result = ledger.add_verification(
            task_id=task_id,
            attempt_id=attempt["id"] if attempt else None,
            command="(no validation commands configured)",
            status="skipped",
            exit_code=None,
            duration_ms=0,
            summary="No validation commands configured.",
            log_path=None,
            evidence_level="blocked",
        )
        ledger.update_task_state(task_id, "NEEDS_HUMAN")
        return [result]

    ledger.update_task_state(task_id, "VERIFYING")
    run_dir = _verification_dir(ledger, task_id, attempt)
    run_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict[str, Any]] = []

    for index, command in enumerate(commands, start=1):
        started = time.monotonic()
        proc = subprocess.run(
            command,
            cwd=_execution_dir(ledger, attempt),
            shell=True,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            timeout=timeout_seconds,
        )
        duration_ms = int((time.monotonic() - started) * 1000)
        log_path = run_dir / f"verify-{index:02d}.log"
        output = proc.stdout or ""
        log_path.write_text(output, encoding="utf-8")
        status = "passed" if proc.returncode == 0 else "failed"
        classification = classify_verifier_result(
            status=status,
            command=command,
            exit_code=proc.returncode,
            output=output,
        )
        repair = repair_strategy_for_failure(classification.failure_class)
        summary = _summary(proc.returncode, classification, repair)
        result = ledger.add_verification(
            task_id=task_id,
            attempt_id=attempt["id"] if attempt else None,
            command=command,
            status=status,
            exit_code=proc.returncode,
            duration_ms=duration_ms,
            summary=summary,
            log_path=str(log_path),
            evidence_level="local",
        )
        results.append(
            {
                **result,
                "failure_class": classification.failure_class,
                "retryable": classification.retryable,
                "needs_human": classification.needs_human,
                "repair_strategy": repair,
            }
        )

    all_passed = all(item["status"] == "passed" for item in results)
    ledger.update_task_state(task_id, "READY_FOR_REVIEW" if all_passed else "REPAIRING")
    _write_verify_json(ledger, attempt, results)
    return results


def _summary(returncode: int, classification: Any, repair: dict[str, Any]) -> str:
    parts = [f"exit_code={returncode}"]
    if classification.failure_class:
        parts.append(f"failure_class={classification.failure_class}")
        parts.append(f"repair_action={repair['action']}")
    else:
        parts.append("failure_class=none")
    parts.append(classification.reason)
    return "; ".join(parts)


def _verification_dir(ledger: Ledger, task_id: str, attempt: dict[str, Any] | None) -> Path:
    if attempt:
        return Path(attempt["verify_path"]).parent / "logs"
    return ledger.paths.logs_dir / task_id


def _execution_dir(ledger: Ledger, attempt: dict[str, Any] | None) -> Path:
    if attempt and attempt.get("worktree"):
        return Path(attempt["worktree"])
    return ledger.paths.root


def _write_verify_json(
    ledger: Ledger, attempt: dict[str, Any] | None, results: list[dict[str, Any]]
) -> None:
    if not attempt:
        return
    verify_path = Path(attempt["verify_path"])
    verify_path.write_text(
        json.dumps({"results": results}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
