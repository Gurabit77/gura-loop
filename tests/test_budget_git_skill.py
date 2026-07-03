from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from gura_loop.actions_adapter import (
    actions_log_to_task_args,
    gh_actions_run_to_task_args,
)
from gura_loop.baseline import create_baseline
from gura_loop.change_scope import change_scope_path
from gura_loop.cli import build_parser, dispatch
from gura_loop.git_gateway import merge_gate
from gura_loop.github_adapter import (
    gh_issue_to_task_args,
    gh_pr_feedback_to_task_args,
    pr_feedback_json_to_task_args,
)
from gura_loop.ledger import Ledger
from gura_loop.paths import get_paths
from gura_loop.review_pack import generate_review_pack
from gura_loop.usage_budget import UsageRates, import_usage_budget


class BudgetGitSkillTests(unittest.TestCase):
    def test_budget_events_and_review_pack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            task = _task(ledger)
            attempt = ledger.create_attempt(task["id"])
            ledger.add_verification(
                task_id=task["id"],
                attempt_id=attempt["id"],
                command="python3 -c 'print(1)'",
                status="passed",
                exit_code=0,
                duration_ms=1,
                summary="ok",
                log_path=None,
            )
            ledger.add_budget_event(
                task_id=task["id"],
                attempt_id=attempt["id"],
                kind="estimated_usd",
                amount=0.25,
                unit="usd",
                note="planned worker run",
            )
            summary = ledger.budget_summary(task["id"])
            self.assertEqual(summary["totals"]["usd"], 0.25)

            pack = generate_review_pack(ledger, task["id"])
            text = pack.read_text(encoding="utf-8")
            self.assertIn("## Budget", text)
            self.assertIn("estimated_usd", text)
            self.assertIn("## Merge Gate", text)

    def test_usage_budget_import_records_tokens_and_estimated_usd(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            task = _task(ledger)
            attempt = ledger.create_attempt(task["id"], mode="codex_exec")
            Path(attempt["events_path"]).write_text(
                json.dumps(
                    {
                        "type": "turn.completed",
                        "usage": {
                            "input_tokens": 1000,
                            "cached_input_tokens": 200,
                            "output_tokens": 100,
                            "reasoning_output_tokens": 30,
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            result = import_usage_budget(
                ledger,
                task["id"],
                attempt_id=attempt["id"],
                rates=UsageRates(
                    input_usd_per_million=10.0,
                    cached_input_usd_per_million=1.0,
                    output_usd_per_million=30.0,
                ),
                model="example-model",
            )

            self.assertEqual(result["usage"]["input_tokens"], 1000)
            self.assertEqual(result["usage"]["total_tokens"], 1100)
            self.assertEqual(result["estimated_usd"], 0.0112)
            summary = ledger.budget_summary(task["id"])
            self.assertEqual(summary["by_kind"]["usage_input_tokens"], 1000)
            self.assertEqual(summary["by_kind"]["usage_cached_input_tokens"], 200)
            self.assertEqual(summary["by_kind"]["usage_output_tokens"], 100)
            self.assertEqual(summary["by_kind"]["usage_reasoning_output_tokens"], 30)
            self.assertEqual(summary["by_kind"]["estimated_usd"], 0.0112)
            self.assertEqual(summary["totals"]["tokens"], 1100)
            self.assertEqual(summary["totals"]["input_tokens"], 1000)
            self.assertEqual(summary["totals"]["output_tokens"], 100)

    def test_cli_usage_budget_import_does_not_estimate_cost_without_rates(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = _task(ledger)
            attempt = ledger.create_attempt(task["id"], mode="codex_exec")
            Path(attempt["events_path"]).write_text(
                json.dumps(
                    {
                        "type": "response.completed",
                        "payload": {
                            "usage": {
                                "prompt_tokens": 50,
                                "completion_tokens": 25,
                            }
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            args = build_parser().parse_args(
                [
                    "--root",
                    str(root),
                    "budget",
                    "import-usage",
                    task["id"],
                    "--attempt-id",
                    attempt["id"],
                ]
            )
            result = dispatch(args, ledger)

            self.assertIsNone(result["estimated_usd"])
            summary = ledger.budget_summary(task["id"])
            self.assertEqual(summary["by_kind"]["usage_input_tokens"], 50)
            self.assertEqual(summary["by_kind"]["usage_output_tokens"], 25)
            self.assertNotIn("estimated_usd", summary["by_kind"])

    def test_usage_budget_import_is_idempotent_for_same_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            task = _task(ledger)
            attempt = ledger.create_attempt(task["id"], mode="codex_exec")
            Path(attempt["events_path"]).write_text(
                json.dumps(
                    {
                        "type": "turn.completed",
                        "usage": {
                            "input_tokens": 100,
                            "cached_input_tokens": 10,
                            "output_tokens": 20,
                        },
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            first = import_usage_budget(
                ledger,
                task["id"],
                attempt_id=attempt["id"],
                rates=UsageRates(input_usd_per_million=10, output_usd_per_million=30),
            )
            second = import_usage_budget(
                ledger,
                task["id"],
                attempt_id=attempt["id"],
                rates=UsageRates(input_usd_per_million=10, output_usd_per_million=30),
            )

            self.assertGreater(len(first["budget_events"]), 0)
            self.assertEqual(second["budget_events"], [])
            self.assertEqual(
                len(second["skipped_budget_events"]),
                len(first["budget_events"]),
            )
            summary = ledger.budget_summary(task["id"])
            self.assertEqual(summary["by_kind"]["usage_input_tokens"], 100)
            self.assertEqual(summary["by_kind"]["usage_output_tokens"], 20)
            self.assertEqual(summary["totals"]["tokens"], 120)

    def test_cli_usage_budget_import_can_allow_audit_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = _task(ledger)
            attempt = ledger.create_attempt(task["id"], mode="codex_exec")
            Path(attempt["events_path"]).write_text(
                json.dumps(
                    {
                        "type": "turn.completed",
                        "usage": {"input_tokens": 7, "output_tokens": 3},
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            base = [
                "--root",
                str(root),
                "budget",
                "import-usage",
                task["id"],
                "--attempt-id",
                attempt["id"],
            ]
            dispatch(build_parser().parse_args(base), ledger)
            duplicate = dispatch(
                build_parser().parse_args([*base, "--allow-duplicate"]),
                ledger,
            )

            self.assertEqual(len(duplicate["skipped_budget_events"]), 0)
            summary = ledger.budget_summary(task["id"])
            self.assertEqual(summary["by_kind"]["usage_input_tokens"], 14)
            self.assertEqual(summary["by_kind"]["usage_output_tokens"], 6)
            self.assertEqual(summary["totals"]["tokens"], 20)

    def test_usage_budget_import_rejects_conflicting_existing_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            task = _task(ledger)
            attempt = ledger.create_attempt(task["id"], mode="codex_exec")
            Path(attempt["events_path"]).write_text(
                json.dumps(
                    {
                        "type": "turn.completed",
                        "usage": {"input_tokens": 12, "output_tokens": 4},
                    }
                )
                + "\n",
                encoding="utf-8",
            )
            first = import_usage_budget(ledger, task["id"], attempt_id=attempt["id"])
            input_event = next(
                event
                for event in first["budget_events"]
                if event["kind"] == "usage_input_tokens"
            )
            ledger.add_budget_event(
                task_id=task["id"],
                attempt_id=attempt["id"],
                kind="usage_input_tokens",
                amount=99,
                unit="input_tokens",
                note=input_event["note"],
            )

            with self.assertRaises(ValueError):
                import_usage_budget(ledger, task["id"], attempt_id=attempt["id"])

    def test_merge_gate_detects_verifier_and_changed_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, stdout=subprocess.DEVNULL)
            (root / ".gitignore").write_text(".gura-loop/\n", encoding="utf-8")
            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = ledger.create_task(
                title="Merge gate",
                goal="Check changed files.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=["src"],
                forbidden_paths=["secrets"],
                validation_commands=["python3 -c 'print(1)'"],
                risk_level="low",
                max_attempts=1,
            )
            ledger.create_attempt(task["id"])
            (root / "secrets").mkdir()
            (root / "secrets" / "token.txt").write_text("x", encoding="utf-8")

            gate = merge_gate(ledger, task["id"])
            self.assertFalse(gate["can_merge"])
            self.assertTrue(any("sensitive" in reason for reason in gate["reasons"]))

    def test_merge_gate_allows_sensitive_topic_names_in_test_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, stdout=subprocess.DEVNULL)
            (root / ".gitignore").write_text(".gura-loop/\n", encoding="utf-8")
            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = ledger.create_task(
                title="Test auth path",
                goal="Allow auth-named tests without a human gate.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=["tests"],
                forbidden_paths=["secrets"],
                validation_commands=["python3 -c 'print(1)'"],
                risk_level="low",
                max_attempts=1,
            )
            attempt = ledger.create_attempt(task["id"])
            ledger.add_verification(
                task_id=task["id"],
                attempt_id=attempt["id"],
                command="python3 -c 'print(1)'",
                status="passed",
                exit_code=0,
                duration_ms=1,
                summary="ok",
                log_path=None,
            )

            (root / "tests").mkdir()
            (root / "tests" / "test_api_auth.py").write_text("def test_auth(): pass\n", encoding="utf-8")

            gate = merge_gate(ledger, task["id"])
            self.assertTrue(gate["can_merge"])
            self.assertEqual(gate["changed_files"], ["tests/test_api_auth.py"])

    def test_baseline_snapshot_ignores_unchanged_fresh_repo_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, stdout=subprocess.DEVNULL)
            (root / ".gitignore").write_text(".gura-loop/\n", encoding="utf-8")
            (root / "README.md").write_text("hello\n", encoding="utf-8")
            (root / "src").mkdir()
            (root / "src" / "app.py").write_text("print(1)\n", encoding="utf-8")

            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            baseline = create_baseline(ledger.paths)
            self.assertTrue(baseline["exists"])
            self.assertEqual(baseline["changed_files"], [])

            task = ledger.create_task(
                title="Baseline",
                goal="Check baseline filtering.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=["src"],
                forbidden_paths=["secrets"],
                validation_commands=["python3 -c 'print(1)'"],
                risk_level="low",
                max_attempts=1,
            )
            attempt = ledger.create_attempt(task["id"])
            ledger.add_verification(
                task_id=task["id"],
                attempt_id=attempt["id"],
                command="python3 -c 'print(1)'",
                status="passed",
                exit_code=0,
                duration_ms=1,
                summary="ok",
                log_path=None,
            )

            gate = merge_gate(ledger, task["id"])
            self.assertTrue(gate["can_merge"])
            self.assertEqual(gate["changed_files"], [])
            self.assertIn("README.md", gate["baseline"]["ignored_files"])

            (root / "README.md").write_text("changed\n", encoding="utf-8")
            gate = merge_gate(ledger, task["id"])
            self.assertFalse(gate["can_merge"])
            self.assertIn("README.md", gate["changed_files"])

    def test_attempt_start_records_change_scope_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, stdout=subprocess.DEVNULL)
            (root / ".gitignore").write_text(".gura-loop/\n", encoding="utf-8")
            (root / "README.md").write_text("hello\n", encoding="utf-8")

            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = _task(ledger)
            attempt = ledger.create_attempt(task["id"])

            scope_path = change_scope_path(attempt)
            self.assertTrue(scope_path.exists())
            scope = json.loads(scope_path.read_text(encoding="utf-8"))
            self.assertEqual(scope["kind"], "attempt_change_scope")
            self.assertEqual(scope["root"], str(root.resolve()))
            self.assertIn("README.md", scope["files"])

    def test_merge_gate_ignores_files_unchanged_since_attempt_start(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, stdout=subprocess.DEVNULL)
            (root / ".gitignore").write_text(".gura-loop/\n", encoding="utf-8")
            (root / "legacy.txt").write_text("already dirty\n", encoding="utf-8")
            (root / "src").mkdir()

            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = ledger.create_task(
                title="Attempt scope",
                goal="Ignore pre-existing dirty files.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=["src"],
                forbidden_paths=["secrets"],
                validation_commands=["python3 -c 'print(1)'"],
                risk_level="low",
                max_attempts=1,
            )
            attempt = ledger.create_attempt(task["id"])
            ledger.add_verification(
                task_id=task["id"],
                attempt_id=attempt["id"],
                command="python3 -c 'print(1)'",
                status="passed",
                exit_code=0,
                duration_ms=1,
                summary="ok",
                log_path=None,
            )

            (root / "src" / "app.py").write_text("print(1)\n", encoding="utf-8")
            gate = merge_gate(ledger, task["id"])

            self.assertTrue(gate["can_merge"])
            self.assertEqual(gate["changed_files"], ["src/app.py"])
            self.assertIn("legacy.txt", gate["attempt_scope"]["ignored_files"])

            (root / "secrets").mkdir()
            (root / "secrets" / "token.txt").write_text("x", encoding="utf-8")
            gate = merge_gate(ledger, task["id"])
            self.assertFalse(gate["can_merge"])
            self.assertIn("secrets/token.txt", gate["changed_files"])
            self.assertTrue(any("sensitive" in reason for reason in gate["reasons"]))

    def test_merge_gate_uses_attempt_worktree_change_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "primary"
            worker = Path(tmp) / "worker"
            root.mkdir()
            worker.mkdir()
            subprocess.run(["git", "init"], cwd=root, check=True, stdout=subprocess.DEVNULL)
            subprocess.run(["git", "init"], cwd=worker, check=True, stdout=subprocess.DEVNULL)
            (root / ".gitignore").write_text(".gura-loop/\n", encoding="utf-8")
            (worker / ".gitignore").write_text(".gura-loop/\n", encoding="utf-8")
            (worker / "legacy.txt").write_text("worker dirty\n", encoding="utf-8")
            (worker / "src").mkdir()

            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = ledger.create_task(
                title="Worktree scope",
                goal="Gate changes from the attempt worktree.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=["src"],
                forbidden_paths=[],
                validation_commands=["python3 -c 'print(1)'"],
                risk_level="low",
                max_attempts=1,
            )
            attempt = ledger.create_attempt(task["id"], worktree=str(worker))
            ledger.add_verification(
                task_id=task["id"],
                attempt_id=attempt["id"],
                command="python3 -c 'print(1)'",
                status="passed",
                exit_code=0,
                duration_ms=1,
                summary="ok",
                log_path=None,
            )

            (worker / "src" / "worker_app.py").write_text("print(2)\n", encoding="utf-8")
            gate = merge_gate(ledger, task["id"])

            self.assertTrue(gate["can_merge"])
            self.assertEqual(gate["root"], str(worker))
            self.assertEqual(gate["changed_files"], ["src/worker_app.py"])
            self.assertIn("legacy.txt", gate["attempt_scope"]["ignored_files"])

    def test_merge_gate_uses_latest_attempt_verifier_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, stdout=subprocess.DEVNULL)
            (root / ".gitignore").write_text(".gura-loop/\n", encoding="utf-8")
            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            task = _task(ledger)
            failed_attempt = ledger.create_attempt(task["id"])
            ledger.add_verification(
                task_id=task["id"],
                attempt_id=failed_attempt["id"],
                command="python3 -c 'raise SystemExit(1)'",
                status="failed",
                exit_code=1,
                duration_ms=1,
                summary="failed",
                log_path=None,
            )
            passed_attempt = ledger.create_attempt(task["id"])
            ledger.add_verification(
                task_id=task["id"],
                attempt_id=passed_attempt["id"],
                command="python3 -c 'print(1)'",
                status="passed",
                exit_code=0,
                duration_ms=1,
                summary="ok",
                log_path=None,
            )

            gate = merge_gate(ledger, task["id"])

            self.assertTrue(gate["can_merge"])
            self.assertEqual(gate["attempt_id"], passed_attempt["id"])
            self.assertEqual([item["id"] for item in gate["verifications"]], ["VERIFY-002"])
            self.assertEqual(gate["verifier"]["reason"], "Verifier passed.")

    def test_gh_issue_adapter_uses_gh_output(self) -> None:
        completed = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=json.dumps(
                {
                    "number": 5,
                    "title": "Security fix",
                    "body": "- [ ] patched",
                    "labels": [{"name": "security"}],
                    "url": "https://github.com/acme/repo/issues/5",
                }
            ),
            stderr="",
        )
        with patch("subprocess.run", return_value=completed):
            args = gh_issue_to_task_args("acme/repo", 5)
        self.assertEqual(args["source"], "github_issue:acme/repo#5")
        self.assertEqual(args["risk_level"], "high")

    def test_pr_feedback_json_import_summarizes_ci_and_reviews(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pr_json = root / "pr.json"
            pr_json.write_text(
                json.dumps(
                    {
                        "number": 42,
                        "title": "Fix API",
                        "body": "PR body",
                        "url": "https://github.com/acme/repo/pull/42",
                        "labels": [{"name": "ci"}],
                        "baseRefName": "main",
                        "headRefName": "fix-api",
                        "reviewDecision": "CHANGES_REQUESTED",
                        "statusCheckRollup": [
                            {
                                "name": "unit",
                                "status": "COMPLETED",
                                "conclusion": "FAILURE",
                                "detailsUrl": "https://ci/unit",
                            },
                            {
                                "name": "lint",
                                "status": "COMPLETED",
                                "conclusion": "SUCCESS",
                            },
                        ],
                        "reviews": [
                            {
                                "author": {"login": "alice"},
                                "state": "CHANGES_REQUESTED",
                                "body": "Please simplify this.",
                            }
                        ],
                        "comments": [
                            {
                                "author": {"login": "bob"},
                                "path": "src/api.py",
                                "line": 12,
                                "body": "This branch misses the error case.",
                            }
                        ],
                        "files": [{"path": "src/api.py"}, {"path": "tests/test_api.py"}],
                        "validation_commands": ["python3 -m unittest"],
                    }
                ),
                encoding="utf-8",
            )

            args = pr_feedback_json_to_task_args(pr_json)

            self.assertEqual(args["title"], "PR #42 feedback: Fix API")
            self.assertEqual(args["source"], "github_pr_feedback:42")
            self.assertEqual(args["risk_level"], "medium")
            self.assertEqual(args["validation_commands"], ["python3 -m unittest"])
            self.assertEqual(args["allowed_paths"], ["src/api.py", "tests/test_api.py"])
            self.assertIn("Treat PR metadata", args["goal"])
            self.assertIn("unit [COMPLETED/FAILURE]", args["goal"])
            self.assertIn("bob at src/api.py:12", args["goal"])
            self.assertIn("Resolve or document blocker for failed check: unit", args["acceptance_criteria"])

    def test_cli_import_github_pr_feedback_creates_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            pr_json = root / "pr.json"
            pr_json.write_text(
                json.dumps({"number": 9, "title": "No feedback", "files": ["README.md"]}),
                encoding="utf-8",
            )

            args = build_parser().parse_args(
                [
                    "--root",
                    str(root),
                    "task",
                    "import-github-pr-feedback",
                    str(pr_json),
                ]
            )
            task = dispatch(args, ledger)

            self.assertEqual(task["source"], "github_pr_feedback:9")
            self.assertEqual(task["allowed_paths"], ["README.md"])
            self.assertIn("Confirm PR feedback has no actionable", task["acceptance_criteria"][0])

    def test_gh_pr_feedback_adapter_uses_gh_output(self) -> None:
        completed = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=json.dumps(
                {
                    "number": 42,
                    "title": "Fix CI",
                    "body": "",
                    "labels": [{"name": "security"}],
                    "url": "https://github.com/acme/repo/pull/42",
                    "statusCheckRollup": [
                        {"name": "security-scan", "conclusion": "FAILURE"}
                    ],
                }
            ),
            stderr="",
        )
        with patch("subprocess.run", return_value=completed) as run:
            args = gh_pr_feedback_to_task_args("acme/repo", 42)
        command = run.call_args.args[0]
        self.assertEqual(command[:3], ["gh", "pr", "view"])
        self.assertEqual(args["source"], "github_pr_feedback:acme/repo#42")
        self.assertEqual(args["risk_level"], "high")

    def test_actions_log_import_extracts_failure_evidence_and_repair_plan(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            log_path = root / "actions.log"
            log_path.write_text(
                "\n".join(
                    [
                        "test\tpytest\t2026-06-20T00:00:00Z ::error file=src/app.py,line=12,col=4::AssertionError: expected 2",
                        "test\tpytest\t2026-06-20T00:00:01Z FAILED tests/test_app.py::test_total - AssertionError",
                        "test\tpytest\t2026-06-20T00:00:02Z Process completed with exit code 1.",
                    ]
                )
                + "\n",
                encoding="utf-8",
            )

            args = actions_log_to_task_args(
                log_path,
                repo="acme/repo",
                run_id="123",
                workflow="CI",
                validation_commands=["python3 -m unittest"],
            )

            self.assertEqual(args["source"], f"github_actions_log:{log_path}")
            self.assertEqual(args["risk_level"], "medium")
            self.assertEqual(args["validation_commands"], ["python3 -m unittest"])
            self.assertIn("src/app.py", args["allowed_paths"])
            self.assertIn("tests/test_app.py", args["allowed_paths"])
            self.assertIn("Treat GitHub Actions logs", args["goal"])
            self.assertIn("Repair plan:", args["goal"])
            self.assertTrue(any("src/app.py:12" in item for item in args["acceptance_criteria"]))

    def test_cli_import_github_actions_log_creates_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(get_paths(str(root)))
            ledger.init()
            log_path = root / "actions.log"
            log_path.write_text(
                "build\ttest\t2026-06-20T00:00:00Z src/app.py:9: error: bad value\n",
                encoding="utf-8",
            )

            args = build_parser().parse_args(
                [
                    "--root",
                    str(root),
                    "task",
                    "import-github-actions-log",
                    str(log_path),
                    "--repo",
                    "acme/repo",
                    "--run-id",
                    "77",
                    "--validation-command",
                    "python3 -m unittest",
                ]
            )
            task = dispatch(args, ledger)

            self.assertEqual(task["source"], f"github_actions_log:{log_path}")
            self.assertEqual(task["allowed_paths"], ["src/app.py"])
            self.assertEqual(task["validation_commands"], ["python3 -m unittest"])

    def test_gh_actions_run_adapter_fetches_metadata_and_failed_log(self) -> None:
        metadata = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout=json.dumps(
                {
                    "databaseId": 123,
                    "displayTitle": "Fix API",
                    "workflowName": "CI",
                    "status": "completed",
                    "conclusion": "failure",
                    "url": "https://github.com/acme/repo/actions/runs/123",
                }
            ),
            stderr="",
        )
        log = subprocess.CompletedProcess(
            args=[],
            returncode=0,
            stdout="test\tpytest\t2026-06-20T00:00:00Z ::error file=src/app.py,line=4::boom\n",
            stderr="",
        )

        with patch("subprocess.run", side_effect=[metadata, log]) as run:
            args = gh_actions_run_to_task_args(
                "acme/repo",
                "123",
                validation_commands=["python3 -m unittest"],
            )

        first_command = run.call_args_list[0].args[0]
        second_command = run.call_args_list[1].args[0]
        self.assertEqual(first_command[:3], ["gh", "run", "view"])
        self.assertIn("--json", first_command)
        self.assertIn("--log-failed", second_command)
        self.assertEqual(args["source"], "github_actions_run:acme/repo#123")
        self.assertIn("Actions run 123: CI failure for Fix API", args["title"])
        self.assertEqual(args["allowed_paths"], ["src/app.py"])


def _task(ledger: Ledger) -> dict:
    return ledger.create_task(
        title="Budget",
        goal="Track budget.",
        source="test",
        acceptance_criteria=[],
        allowed_paths=[],
        forbidden_paths=[],
        validation_commands=["python3 -c 'print(1)'"],
        risk_level="low",
        max_attempts=1,
    )


if __name__ == "__main__":
    unittest.main()
