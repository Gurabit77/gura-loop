from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gura_loop.codex_events import extract_session_id, parse_lines, summarize_events
from gura_loop.codex_executor import CodexExecOptions, build_command, resolve_prompt, run_codex_attempt
from gura_loop.cli import build_parser, dispatch
from gura_loop.context_builder import write_context
from gura_loop.event_verifier import verify_event_log
from gura_loop.failure_classifier import (
    classify_execution,
    classify_verifier,
    classify_verifier_result,
    repair_strategy_for_failure,
)
from gura_loop.github_adapter import issue_json_to_task_args
from gura_loop.ledger import Ledger
from gura_loop.paths import get_paths
from gura_loop.policy import assess_changed_files, assess_task


class EventPolicyExecutorTests(unittest.TestCase):
    def test_codex_event_parser_extracts_session_and_errors(self) -> None:
        lines = [
            json.dumps({"type": "thread.started", "id": "session-1"}),
            json.dumps({"type": "agent_message", "message": {"content": "hello"}}),
            json.dumps({"type": "command_execution", "command": "pytest", "status": "completed"}),
            json.dumps({"type": "run_error", "message": "boom"}),
        ]

        events = parse_lines(lines)
        self.assertEqual(extract_session_id(events), "session-1")
        summary = summarize_events(events)
        self.assertEqual(summary["counts"]["session_started"], 1)
        self.assertEqual(summary["counts"]["error"], 1)

    def test_failure_classifier_and_policy(self) -> None:
        auth = classify_execution(1, stderr="Invalid API key")
        self.assertEqual(auth.failure_class, "auth")
        self.assertTrue(auth.needs_human)

        model = classify_execution(
            1,
            stderr="The 'gpt-5.3-codex' model is not supported when using Codex with a ChatGPT account.",
        )
        self.assertEqual(model.failure_class, "model_unsupported")
        self.assertTrue(model.retryable)

        verifier = classify_verifier(["failed"])
        self.assertEqual(verifier.failure_class, "verifier_failed")
        self.assertTrue(verifier.retryable)

        task = {
            "risk_level": "low",
            "allowed_paths": ["src"],
            "forbidden_paths": ["secrets"],
            "validation_commands": ["python3 -m unittest"],
            "max_attempts": 2,
        }
        decision = assess_changed_files(task, ["src/app.py", "secrets/token.txt"])
        self.assertTrue(decision.needs_human)

    def test_typed_verifier_failure_classifier(self) -> None:
        missing = classify_verifier_result(
            status="failed",
            command="not-a-real-command",
            exit_code=127,
            output="not-a-real-command: command not found",
        )
        self.assertEqual(missing.failure_class, "command_not_found")
        self.assertTrue(missing.needs_human)
        self.assertEqual(
            repair_strategy_for_failure(missing.failure_class)["action"],
            "human_gate_install_or_repair_command",
        )

        tests = classify_verifier_result(
            status="failed",
            command="python3 -m unittest",
            exit_code=1,
            output="AssertionError: boom",
        )
        self.assertEqual(tests.failure_class, "test_failure")
        self.assertTrue(tests.retryable)
        self.assertEqual(
            repair_strategy_for_failure(tests.failure_class)["action"],
            "repair_code_or_tests",
        )

    def test_policy_does_not_treat_test_topic_names_as_sensitive_paths(self) -> None:
        task = {
            "risk_level": "low",
            "allowed_paths": [],
            "forbidden_paths": [],
            "validation_commands": ["python3 -m unittest"],
            "max_attempts": 2,
        }

        tests_decision = assess_changed_files(
            task,
            [
                "tests/test_api_auth.py",
                "tests/test_deploy_plan.py",
                "__tests__/migration_test.py",
            ],
        )
        self.assertFalse(tests_decision.needs_human)

        production_decision = assess_changed_files(task, ["src/app/auth.py"])
        self.assertTrue(production_decision.needs_human)

        fixture_decision = assess_changed_files(task, ["tests/fixtures/secrets/token.txt"])
        self.assertTrue(fixture_decision.needs_human)

    def test_task_policy_detects_missing_verifier(self) -> None:
        decision = assess_task(
            {
                "risk_level": "low",
                "allowed_paths": [],
                "forbidden_paths": [],
                "validation_commands": [],
                "max_attempts": 2,
            }
        )
        self.assertTrue(decision.needs_human)
        self.assertIn("no validation commands configured", decision.reasons)

    def test_build_command_and_dry_run_codex_attempt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = ledger.create_task(
                title="Worker",
                goal="Exercise worker dry run.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=[],
                forbidden_paths=[],
                validation_commands=["python3 -c 'print(1)'"],
                risk_level="low",
                max_attempts=2,
            )

            command = build_command(
                "codex",
                root,
                root / "final.md",
                CodexExecOptions(skip_git_repo_check=True),
            )
            self.assertIn("--json", command)
            self.assertIn("-o", command)
            self.assertEqual(command[-1], "-")

            ephemeral_command = build_command(
                "codex",
                root,
                root / "final.md",
                CodexExecOptions(
                    skip_git_repo_check=True,
                    ephemeral=True,
                    ignore_user_config=True,
                    ignore_rules=True,
                ),
            )
            self.assertIn("--ephemeral", ephemeral_command)
            self.assertIn("--ignore-user-config", ephemeral_command)
            self.assertIn("--ignore-rules", ephemeral_command)

            resume_command = build_command(
                "codex",
                root,
                root / "final.md",
                CodexExecOptions(
                    resume_last=True,
                    ephemeral=True,
                    ignore_user_config=True,
                    ignore_rules=True,
                ),
            )
            self.assertIn("resume", resume_command)
            self.assertIn("--ephemeral", resume_command)
            self.assertIn("--ignore-user-config", resume_command)
            self.assertIn("--ignore-rules", resume_command)

            with patch("gura_loop.codex_executor.resolve_codex_binary", return_value="codex"):
                result = run_codex_attempt(
                    ledger,
                    task["id"],
                    options=CodexExecOptions(
                        dry_run=True,
                        skip_git_repo_check=True,
                        prompt_text="Read README.md only and return one line.",
                    ),
                )
            self.assertTrue(result["dry_run"])
            attempt = ledger.get_attempt(task["id"], result["attempt_id"])
            self.assertTrue(Path(attempt["command_path"]).exists())
            self.assertEqual(
                Path(attempt["prompt_path"]).read_text(encoding="utf-8"),
                "Read README.md only and return one line.\n",
            )

    def test_prompt_file_override_is_written_to_attempt_artifact(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            prompt_path = root / "prompt.md"
            source = root / "source.md"
            prompt_path.write_text("default prompt\n", encoding="utf-8")
            source.write_text("file prompt\n", encoding="utf-8")

            prompt = resolve_prompt(
                prompt_path,
                CodexExecOptions(prompt_file=str(source)),
            )

            self.assertEqual(prompt, "file prompt\n")
            self.assertEqual(prompt_path.read_text(encoding="utf-8"), "file prompt\n")

    def test_event_verifier_records_successful_worker_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = _task(ledger)
            attempt = ledger.create_attempt(task["id"], mode="codex_exec")
            events_path = Path(attempt["events_path"])
            events_path.write_text(
                "\n".join(
                    [
                        json.dumps({"type": "thread.started", "id": "session-1"}),
                        json.dumps({"type": "agent_message", "message": {"content": "ok"}}),
                        json.dumps({"type": "turn.completed"}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )
            Path(attempt["final_message_path"]).write_text("status ok\n", encoding="utf-8")

            result = verify_event_log(
                ledger,
                task["id"],
                attempt_id=attempt["id"],
                require_final=True,
                require_turn_completed=True,
            )

            verification = result["verification"]
            self.assertEqual(verification["status"], "passed")
            self.assertEqual(ledger.get_task(task["id"])["state"], "READY_FOR_REVIEW")
            self.assertTrue(Path(verification["log_path"]).exists())
            verify_json = json.loads(Path(attempt["verify_path"]).read_text(encoding="utf-8"))
            self.assertEqual(verify_json["event_verification"]["summary"]["session_id"], "session-1")

    def test_cli_event_verifier_records_failed_worker_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = _task(ledger)
            attempt = ledger.create_attempt(task["id"], mode="codex_exec")
            Path(attempt["events_path"]).write_text(
                "\n".join(
                    [
                        json.dumps({"type": "thread.started", "id": "session-1"}),
                        json.dumps({"type": "run_error", "message": "boom"}),
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            parser = build_parser()
            args = parser.parse_args(
                [
                    "--root",
                    str(root),
                    "events",
                    "verify",
                    task["id"],
                    "--attempt-id",
                    attempt["id"],
                ]
            )
            result = dispatch(args, ledger)

            verification = result["verification"]
            self.assertEqual(verification["status"], "failed")
            self.assertEqual(verification["exit_code"], 1)
            self.assertIn("last_error=boom", verification["summary"])
            self.assertEqual(ledger.get_task(task["id"])["state"], "REPAIRING")

    def test_github_issue_import_and_context(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            issue = root / "issue.json"
            issue.write_text(
                json.dumps(
                    {
                        "number": 7,
                        "title": "Fix CI",
                        "body": "- [ ] tests pass",
                        "labels": [{"name": "ci"}],
                        "validation_commands": "python3 -m unittest",
                    }
                ),
                encoding="utf-8",
            )
            args = issue_json_to_task_args(issue)
            self.assertEqual(args["source"], "github_issue:7")
            self.assertEqual(args["risk_level"], "medium")

            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = ledger.create_task(**args)
            context_path = write_context(ledger, task["id"])
            text = context_path.read_text(encoding="utf-8")
            self.assertIn("Resolve GitHub issue #7", text)


def _task(ledger: Ledger) -> dict:
    return ledger.create_task(
        title="Worker events",
        goal="Verify worker event evidence.",
        source="test",
        acceptance_criteria=[],
        allowed_paths=[],
        forbidden_paths=[],
        validation_commands=["python3 -c 'print(1)'"],
        risk_level="low",
        max_attempts=2,
    )


if __name__ == "__main__":
    unittest.main()
