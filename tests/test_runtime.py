from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from gura_loop.config import CONFIG_VERSION, load_config
from gura_loop.ledger import Ledger
from gura_loop.paths import get_paths
from gura_loop.review_pack import generate_review_pack
from gura_loop.verifier import run_verifier
from gura_loop.autopilot import AutopilotOptions, run_autopilot


class RuntimeTests(unittest.TestCase):
    def test_init_task_attempt_verify_review_pack(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(get_paths(str(root)))
            ledger.init()

            self.assertTrue((root / ".gura-loop" / "ledger.sqlite").exists())
            self.assertTrue((root / ".gura-loop" / "receipts.ndjson").exists())

            task = ledger.create_task(
                title="Fix failing tests",
                goal="Make the local verifier pass.",
                source="test",
                acceptance_criteria=["Verifier passes."],
                allowed_paths=["src", "tests"],
                forbidden_paths=["secrets"],
                validation_commands=["python3 -c 'print(42)'"],
                risk_level="low",
                max_attempts=2,
            )
            self.assertEqual(task["id"], "TASK-001")
            self.assertEqual(task["state"], "NEW")

            attempt = ledger.create_attempt(task["id"])
            self.assertEqual(attempt["id"], "ATTEMPT-001")
            self.assertTrue(Path(attempt["prompt_path"]).exists())

            results = run_verifier(ledger, task["id"], attempt["id"])
            self.assertEqual(results[0]["status"], "passed")
            self.assertEqual(ledger.get_task(task["id"])["state"], "READY_FOR_REVIEW")

            pack = generate_review_pack(ledger, task["id"])
            self.assertTrue(pack.exists())
            self.assertIn("Review Pack: TASK-001", pack.read_text(encoding="utf-8"))

    def test_missing_validation_commands_requires_human(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            task = ledger.create_task(
                title="No verifier",
                goal="Demonstrate blocked verifier.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=[],
                forbidden_paths=[],
                validation_commands=[],
                risk_level="low",
                max_attempts=1,
            )

            results = run_verifier(ledger, task["id"])
            self.assertEqual(results[0]["status"], "skipped")
            self.assertEqual(results[0]["evidence_level"], "blocked")
            self.assertEqual(ledger.get_task(task["id"])["state"], "NEEDS_HUMAN")

    def test_attempt_ids_are_globally_unique_across_tasks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            first = ledger.create_task(
                title="First",
                goal="First task.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=[],
                forbidden_paths=[],
                validation_commands=["python3 -c 'print(1)'"],
                risk_level="low",
                max_attempts=1,
            )
            second = ledger.create_task(
                title="Second",
                goal="Second task.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=[],
                forbidden_paths=[],
                validation_commands=["python3 -c 'print(1)'"],
                risk_level="low",
                max_attempts=1,
            )

            first_attempt = ledger.create_attempt(first["id"])
            second_attempt = ledger.create_attempt(second["id"])
            self.assertEqual(first_attempt["id"], "ATTEMPT-001")
            self.assertEqual(second_attempt["id"], "ATTEMPT-002")

    def test_finish_attempt_preserves_worker_final_and_updates_task_state(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            task = ledger.create_task(
                title="Worker final",
                goal="Preserve the worker final message.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=[],
                forbidden_paths=[],
                validation_commands=["python3 -c 'print(1)'"],
                risk_level="low",
                max_attempts=1,
            )
            attempt = ledger.create_attempt(task["id"])
            final_path = Path(attempt["final_message_path"])
            final_path.write_text("Original worker final.\n", encoding="utf-8")

            finished = ledger.finish_attempt(
                task["id"],
                attempt["id"],
                state="FAILED",
                summary="Classifier summary.",
                failure_class="context_window",
            )

            self.assertEqual(finished["state"], "FAILED")
            self.assertEqual(ledger.get_task(task["id"])["state"], "FAILED")
            final_text = final_path.read_text(encoding="utf-8")
            self.assertIn("Original worker final.", final_text)
            self.assertIn("## Loop Attempt Summary", final_text)
            self.assertIn("Classifier summary.", final_text)

    def test_update_task_validation_commands_records_auditable_repair(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            task = ledger.create_task(
                title="Bad verifier",
                goal="Repair the verifier command.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=[],
                forbidden_paths=[],
                validation_commands=["python3 -c 'raise SystemExit(1)'"],
                risk_level="low",
                max_attempts=1,
            )

            repaired = ledger.update_task_validation_commands(
                task["id"],
                ["python3 -c 'print(1)'"],
                reason="Use a passing local smoke command.",
                state="READY",
            )

            self.assertEqual(repaired["validation_commands"], ["python3 -c 'print(1)'"])
            self.assertEqual(repaired["state"], "READY")
            task_markdown = root / ".gura-loop" / "tasks" / f"{task['id']}.md"
            self.assertIn(
                "python3 -c 'print(1)'",
                task_markdown.read_text(encoding="utf-8"),
            )
            receipts = [
                json.loads(line)
                for line in (root / ".gura-loop" / "receipts.ndjson")
                .read_text(encoding="utf-8")
                .splitlines()
            ]
            repair_receipt = [
                item for item in receipts if item["type"] == "task.validation_commands_updated"
            ][-1]
            self.assertEqual(
                repair_receipt["payload"]["old_validation_commands"],
                ["python3 -c 'raise SystemExit(1)'"],
            )
            self.assertEqual(
                repair_receipt["payload"]["new_validation_commands"],
                ["python3 -c 'print(1)'"],
            )
            self.assertEqual(repair_receipt["payload"]["state"], "READY")

    def test_autopilot_completes_low_risk_task_with_local_verifier(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_clean_git_repo(root)
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            task = ledger.create_task(
                title="Autopilot smoke",
                goal="Run a local smoke verifier.",
                source="test",
                acceptance_criteria=["Verifier passes."],
                allowed_paths=[],
                forbidden_paths=[],
                validation_commands=["python3 -c 'print(1)'"],
                risk_level="low",
                max_attempts=2,
            )

            result = run_autopilot(
                ledger,
                AutopilotOptions(task_id=task["id"], worker="none", generate_handoff=False),
            )

            self.assertEqual(result["stop_reason"], "completed")
            self.assertEqual(result["steps"][0]["status"], "completed")
            self.assertEqual(ledger.get_task(task["id"])["state"], "READY_FOR_REVIEW")
            self.assertTrue(
                Path(ledger.latest_attempt(task["id"])["review_path"]).exists()
            )

    def test_autopilot_stops_on_human_gate_without_verifier(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_clean_git_repo(root)
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            task = ledger.create_task(
                title="No verifier",
                goal="This should not run without verifier evidence.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=[],
                forbidden_paths=[],
                validation_commands=[],
                risk_level="low",
                max_attempts=2,
            )

            result = run_autopilot(
                ledger,
                AutopilotOptions(task_id=task["id"], worker="none", generate_handoff=False),
            )

            self.assertEqual(result["stop_reason"], "human_gate")
            self.assertIn("no validation commands", result["stop_detail"])
            self.assertEqual(ledger.get_task(task["id"])["state"], "NEEDS_HUMAN")

    def test_autopilot_reports_typed_verifier_repair_strategy(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _init_clean_git_repo(root)
            ledger = Ledger(get_paths(tmp))
            ledger.init()
            task = ledger.create_task(
                title="Failing tests",
                goal="Surface a typed verifier failure.",
                source="test",
                acceptance_criteria=[],
                allowed_paths=[],
                forbidden_paths=[],
                validation_commands=["python3 -c 'raise AssertionError(\"boom\")'"],
                risk_level="low",
                max_attempts=2,
            )

            result = run_autopilot(
                ledger,
                AutopilotOptions(task_id=task["id"], worker="none", generate_handoff=False),
            )

            self.assertEqual(result["stop_reason"], "repair_needed")
            self.assertIn("failure_class=test_failure", result["stop_detail"])
            self.assertIn("repair_code_or_tests", result["stop_detail"])
            self.assertEqual(ledger.latest_attempt(task["id"])["failure_class"], "test_failure")

    def test_config_migrates_legacy_shape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paths = get_paths(tmp)
            (root / ".gura-loop").mkdir()
            (root / ".gura-loop" / "config.json").write_text(
                json.dumps(
                    {
                        "version": 1,
                        "default_max_attempts": 5,
                        "default_risk_level": "medium",
                        "worktree_base": "/tmp/worktrees",
                        "human_gate_paths": ["auth"],
                    }
                )
                + "\n",
                encoding="utf-8",
            )

            config = load_config(paths)

            self.assertEqual(config["version"], CONFIG_VERSION)
            self.assertEqual(config["runtime"]["default_max_attempts"], 5)
            self.assertEqual(config["runtime"]["default_risk_level"], "medium")
            self.assertEqual(config["policy"]["human_gate_paths"], ["auth"])
            self.assertIn("autopilot", config)


def _init_clean_git_repo(root: Path) -> None:
    import subprocess

    subprocess.run(["git", "init"], cwd=root, check=True, stdout=subprocess.DEVNULL)
    (root / ".gitignore").write_text(".gura-loop/\n", encoding="utf-8")
    (root / "README.md").write_text("# Example\n", encoding="utf-8")
    subprocess.run(["git", "add", "."], cwd=root, check=True)
    subprocess.run(
        [
            "git",
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.com",
            "commit",
            "-m",
            "initial",
        ],
        cwd=root,
        check=True,
        stdout=subprocess.DEVNULL,
    )


if __name__ == "__main__":
    unittest.main()
