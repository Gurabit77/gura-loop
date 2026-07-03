from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from gura_loop.cli import main


class CliTests(unittest.TestCase):
    def test_cli_init_create_status_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(main(["--root", str(root), "init"]), 0)
            self.assertTrue((root / ".gura-loop").exists())

            code = main(
                [
                    "--root",
                    str(root),
                    "task",
                    "create",
                    "--title",
                    "Example",
                    "--goal",
                    "Create an example task.",
                    "--validation-command",
                    "python3 -c 'print(1)'",
                ]
            )
            self.assertEqual(code, 0)

            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(main(["--root", str(root), "status"]), 0)
            self.assertIn("TASK-001", out.getvalue())

    def test_init_adds_runtime_dirs_to_gitignore_in_git_repo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(["git", "init"], cwd=root, check=True, stdout=subprocess.DEVNULL)

            self.assertEqual(main(["--root", str(root), "init"]), 0)

            gitignore = (root / ".gitignore").read_text(encoding="utf-8")
            self.assertIn(".gura-loop/", gitignore)

    def test_status_summary_reports_local_committed_handoff(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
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

            self.assertEqual(main(["--root", str(root), "init"]), 0)
            self.assertEqual(
                main(
                    [
                        "--root",
                        str(root),
                        "task",
                        "create",
                        "--title",
                        "Example",
                        "--goal",
                        "Create an example task.",
                        "--validation-command",
                        "python3 -c 'print(1)'",
                    ]
                ),
                0,
            )
            self.assertEqual(main(["--root", str(root), "attempt", "start", "TASK-001"]), 0)
            self.assertEqual(
                main(["--root", str(root), "verify", "TASK-001", "--attempt-id", "ATTEMPT-001"]),
                0,
            )

            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(
                    main(["--root", str(root), "--json", "status", "--summary"]),
                    0,
                )
            summary = json.loads(out.getvalue())
            self.assertEqual(summary["project_state"], "LOCAL_COMMITTED")
            self.assertEqual(summary["counts"]["ready_for_review"], 1)
            self.assertEqual(summary["git"]["tracked_changes"], [])
            self.assertIn(".gura-loop/", summary["git"]["ignored_paths"])

    def test_handoff_report_is_read_only_and_can_write_markdown(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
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

            self.assertEqual(main(["--root", str(root), "init"]), 0)
            self.assertEqual(
                main(
                    [
                        "--root",
                        str(root),
                        "task",
                        "create",
                        "--title",
                        "Example",
                        "--goal",
                        "Create an example task.",
                        "--validation-command",
                        "python3 -c 'print(1)'",
                    ]
                ),
                0,
            )
            self.assertEqual(main(["--root", str(root), "attempt", "start", "TASK-001"]), 0)
            self.assertEqual(
                main(["--root", str(root), "verify", "TASK-001", "--attempt-id", "ATTEMPT-001"]),
                0,
            )

            receipts_path = root / ".gura-loop" / "receipts.ndjson"
            receipts_before = receipts_path.read_text(encoding="utf-8")
            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(main(["--root", str(root), "handoff"]), 0)
            report = out.getvalue()
            self.assertIn("# Gura Loop Handoff", report)
            self.assertIn("handoff_state: local_committed_handoff_ready", report)
            self.assertIn("latest_commit:", report)
            self.assertIn("latest_verifier_passed_tasks: 1/1", report)
            self.assertEqual(receipts_path.read_text(encoding="utf-8"), receipts_before)

            output_path = root / "handoff.md"
            self.assertEqual(
                main(["--root", str(root), "handoff", "--output", str(output_path)]),
                0,
            )
            self.assertIn(
                "handoff_state: local_committed_handoff_ready",
                output_path.read_text(encoding="utf-8"),
            )

    def test_cli_repair_verifier_updates_same_task_and_allows_verify(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(main(["--root", str(root), "init"]), 0)
            self.assertEqual(
                main(
                    [
                        "--root",
                        str(root),
                        "task",
                        "create",
                        "--title",
                        "Repair verifier",
                        "--goal",
                        "Fix a misconfigured verifier command.",
                        "--validation-command",
                        "python3 -c 'raise SystemExit(1)'",
                    ]
                ),
                0,
            )
            self.assertEqual(main(["--root", str(root), "attempt", "start", "TASK-001"]), 0)
            self.assertEqual(
                main(["--root", str(root), "verify", "TASK-001", "--attempt-id", "ATTEMPT-001"]),
                0,
            )

            self.assertEqual(
                main(
                    [
                        "--root",
                        str(root),
                        "task",
                        "repair-verifier",
                        "TASK-001",
                        "--validation-command",
                        "python3 -c 'print(1)'",
                        "--reason",
                        "Original command was intentionally broken.",
                    ]
                ),
                0,
            )
            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(
                    main(
                        [
                            "--root",
                            str(root),
                            "--json",
                            "verify",
                            "TASK-001",
                            "--attempt-id",
                            "ATTEMPT-001",
                        ]
                    ),
                    0,
                )
            results = json.loads(out.getvalue())
            self.assertEqual(results[0]["status"], "passed")

            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(main(["--root", str(root), "--json", "status"]), 0)
            status = json.loads(out.getvalue())
            task = status["tasks"][0]
            self.assertEqual(task["id"], "TASK-001")
            self.assertEqual(task["state"], "READY_FOR_REVIEW")
            self.assertEqual(task["validation_commands"], ["python3 -c 'print(1)'"])
            self.assertEqual(len(task["verifications"]), 2)

    def test_cli_autopilot_run_can_create_and_complete_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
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

            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(
                    main(
                        [
                            "--root",
                            str(root),
                            "--json",
                            "autopilot",
                            "run",
                            "--goal",
                            "Run a smoke verifier.",
                            "--validation-command",
                            "python3 -c 'print(1)'",
                            "--init-if-missing",
                            "--no-handoff",
                        ]
                    ),
                    0,
                )
            result = json.loads(out.getvalue())
            self.assertEqual(result["type"], "autopilot_report")
            self.assertEqual(result["steps"][0]["status"], "completed")
            self.assertEqual(result["status_summary"]["counts"]["ready_for_review"], 1)

    def test_cli_task_templates_and_wizard_create_task(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(main(["--root", str(root), "init"]), 0)

            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(main(["--root", str(root), "--json", "task", "templates"]), 0)
            templates = json.loads(out.getvalue())
            self.assertIn("bugfix", {item["name"] for item in templates["templates"]})

            self.assertEqual(
                main(
                    [
                        "--root",
                        str(root),
                        "task",
                        "wizard",
                        "bugfix",
                        "--goal",
                        "Fix the smoke failure.",
                    ]
                ),
                0,
            )
            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(main(["--root", str(root), "--json", "status"]), 0)
            task = json.loads(out.getvalue())["tasks"][0]
            self.assertEqual(task["risk_level"], "low")
            self.assertIn("src", task["allowed_paths"])
            self.assertTrue(task["validation_commands"])

    def test_cli_doctor_config_and_agent_matrix(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertEqual(main(["--root", str(root), "init"]), 0)

            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(main(["--root", str(root), "--json", "config", "validate"]), 0)
            validation = json.loads(out.getvalue())
            self.assertEqual(validation["type"], "config_validation")
            self.assertTrue(validation["checks"])

            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(main(["--root", str(root), "--json", "doctor"]), 0)
            doctor = json.loads(out.getvalue())
            self.assertEqual(doctor["type"], "doctor_report")
            self.assertIn(doctor["status"], {"ready", "ready_with_warnings", "blocked"})

            out = StringIO()
            with patch("sys.stdout", out):
                self.assertEqual(main(["--root", str(root), "--json", "e2e", "matrix"]), 0)
            matrix = json.loads(out.getvalue())
            self.assertEqual(matrix["type"], "agent_matrix")
            self.assertIn("hermes", {row["agent"] for row in matrix["agents"]})


if __name__ == "__main__":
    unittest.main()
