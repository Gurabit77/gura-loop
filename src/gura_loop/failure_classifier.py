from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .codex_events import NormalizedEvent


@dataclass(frozen=True)
class FailureClassification:
    failure_class: str | None
    retryable: bool
    needs_human: bool
    reason: str


def classify_execution(
    returncode: int | None,
    stdout: str = "",
    stderr: str = "",
    events: Iterable[NormalizedEvent] = (),
    timed_out: bool = False,
) -> FailureClassification:
    combined = "\n".join([stdout, stderr, *[event.summary for event in events]]).lower()

    if timed_out:
        return FailureClassification("timeout", True, False, "Execution timed out.")

    if "context window" in combined or "maximum context" in combined:
        return FailureClassification(
            "context_window", True, False, "Context window limit was reached."
        )

    if "invalid api key" in combined or "unauthorized" in combined or "authentication" in combined:
        return FailureClassification(
            "auth", False, True, "Authentication or API credentials failed."
        )

    if "model is not supported" in combined or "not supported when using codex" in combined:
        return FailureClassification(
            "model_unsupported",
            True,
            False,
            "Configured model is not supported by the current account.",
        )

    if "rate limit" in combined or "429" in combined:
        return FailureClassification("rate_limit", True, False, "Rate limit encountered.")

    if returncode is not None and returncode != 0:
        return FailureClassification(
            "runtime_error", True, False, f"Process exited with code {returncode}."
        )

    if not stdout.strip() and not stderr.strip():
        return FailureClassification("empty_output", True, False, "No output captured.")

    has_error_event = any(event.kind == "error" for event in events)
    if has_error_event:
        return FailureClassification("codex_error", True, False, "Codex emitted an error event.")

    return FailureClassification(None, False, False, "No execution failure detected.")


def classify_verifier(statuses: list[str]) -> FailureClassification:
    if not statuses:
        return FailureClassification(
            "missing_verifier", False, True, "No verifier evidence is available."
        )
    if all(status == "passed" for status in statuses):
        return FailureClassification(None, False, False, "Verifier passed.")
    if any(status == "skipped" for status in statuses):
        return FailureClassification(
            "verifier_blocked", False, True, "Verifier was skipped or blocked."
        )
    return FailureClassification("verifier_failed", True, False, "Verifier failed.")


def classify_verifier_result(
    *,
    status: str,
    command: str,
    exit_code: int | None,
    output: str = "",
) -> FailureClassification:
    if status == "passed":
        return FailureClassification(None, False, False, "Verifier passed.")
    if status == "skipped":
        return FailureClassification(
            "missing_verifier", False, True, "Verifier was skipped or unavailable."
        )

    combined = f"{command}\n{output}".lower()
    if exit_code == 127 or "command not found" in combined or "not found:" in combined:
        return FailureClassification(
            "command_not_found",
            False,
            True,
            "Verifier command is not available in the current environment.",
        )
    if "permission denied" in combined or "operation not permitted" in combined:
        return FailureClassification(
            "permission_denied",
            False,
            True,
            "Verifier hit an operating-system permission boundary.",
        )
    if "no module named" in combined or "modulenotfounderror" in combined:
        return FailureClassification(
            "environment_missing",
            False,
            True,
            "Verifier dependency or Python module is missing.",
        )
    if "cannot find module" in combined or "package not found" in combined:
        return FailureClassification(
            "environment_missing",
            False,
            True,
            "Verifier dependency is missing.",
        )
    if "invalid api key" in combined or "unauthorized" in combined or "authentication" in combined:
        return FailureClassification(
            "auth",
            False,
            True,
            "Verifier requires authentication or valid credentials.",
        )
    if "model is not supported" in combined or "not supported when using codex" in combined:
        return FailureClassification(
            "model_unsupported",
            False,
            True,
            "Verifier or worker model is unsupported by the current account.",
        )
    if _looks_like_lint(command, combined):
        return FailureClassification(
            "lint_failure",
            True,
            False,
            "Lint or static analysis verifier failed.",
        )
    if _looks_like_typecheck(command, combined):
        return FailureClassification(
            "typecheck_failure",
            True,
            False,
            "Type-check verifier failed.",
        )
    if _looks_like_test_failure(command, combined):
        return FailureClassification(
            "test_failure",
            True,
            False,
            "Test verifier failed.",
        )
    if "usage:" in combined and ("error:" in combined or "unrecognized arguments" in combined):
        return FailureClassification(
            "verifier_config_error",
            False,
            True,
            "Verifier command appears misconfigured.",
        )
    return FailureClassification(
        "verifier_failed",
        True,
        False,
        f"Verifier exited with code {exit_code}.",
    )


def repair_strategy_for_failure(failure_class: str | None) -> dict[str, object]:
    strategies: dict[str, dict[str, object]] = {
        "test_failure": {
            "action": "repair_code_or_tests",
            "autonomous": True,
            "needs_human": False,
            "detail": "Inspect failing tests, patch the scoped code or tests, then rerun verifier.",
        },
        "lint_failure": {
            "action": "repair_format_or_static_issue",
            "autonomous": True,
            "needs_human": False,
            "detail": "Fix lint/static-analysis findings and rerun verifier.",
        },
        "typecheck_failure": {
            "action": "repair_types",
            "autonomous": True,
            "needs_human": False,
            "detail": "Fix type errors and rerun verifier.",
        },
        "command_not_found": {
            "action": "human_gate_install_or_repair_command",
            "autonomous": False,
            "needs_human": True,
            "detail": "Install the missing command or repair the verifier command.",
        },
        "environment_missing": {
            "action": "human_gate_install_dependency",
            "autonomous": False,
            "needs_human": True,
            "detail": "Install missing dependencies or choose an available environment.",
        },
        "permission_denied": {
            "action": "human_gate_permissions",
            "autonomous": False,
            "needs_human": True,
            "detail": "Grant permissions or choose a verifier that does not cross this boundary.",
        },
        "auth": {
            "action": "human_gate_credentials",
            "autonomous": False,
            "needs_human": True,
            "detail": "Fix credentials outside the autonomous loop.",
        },
        "model_unsupported": {
            "action": "human_gate_model_config",
            "autonomous": False,
            "needs_human": True,
            "detail": "Select a model supported by the current account.",
        },
        "verifier_config_error": {
            "action": "repair_verifier_command",
            "autonomous": False,
            "needs_human": True,
            "detail": "Use task repair-verifier or update the validation command.",
        },
        "missing_verifier": {
            "action": "human_gate_add_verifier",
            "autonomous": False,
            "needs_human": True,
            "detail": "Add a verifier command before marking work complete.",
        },
    }
    return strategies.get(
        failure_class or "",
        {
            "action": "inspect_failure",
            "autonomous": True,
            "needs_human": False,
            "detail": "Inspect verifier logs and decide whether to repair code or verifier.",
        },
    )


def _looks_like_lint(command: str, combined: str) -> bool:
    command_lower = command.lower()
    return any(token in command_lower for token in ("ruff", "eslint", "flake8", "black --check"))


def _looks_like_typecheck(command: str, combined: str) -> bool:
    command_lower = command.lower()
    return any(token in command_lower for token in ("mypy", "tsc", "pyright", "typecheck"))


def _looks_like_test_failure(command: str, combined: str) -> bool:
    command_lower = command.lower()
    if any(token in command_lower for token in ("pytest", "unittest", " test", "tests")):
        return True
    return any(
        token in combined
        for token in (
            "assertionerror",
            "failed (failures=",
            "failed (errors=",
            "== failures ==",
            "=== failed",
            "e   assert",
        )
    )
