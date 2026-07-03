from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .change_scope import create_change_scope
from .config import default_config, load_config, save_config
from .paths import LEGACY_RUNTIME_DIR, RUNTIME_DIR, LoopPaths
from .receipt import append_receipt, now_iso


SCHEMA = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS tasks (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  source TEXT NOT NULL DEFAULT 'conversation',
  goal TEXT NOT NULL,
  acceptance_criteria TEXT NOT NULL DEFAULT '[]',
  allowed_paths TEXT NOT NULL DEFAULT '[]',
  forbidden_paths TEXT NOT NULL DEFAULT '[]',
  validation_commands TEXT NOT NULL DEFAULT '[]',
  risk_level TEXT NOT NULL DEFAULT 'low',
  max_attempts INTEGER NOT NULL DEFAULT 2,
  state TEXT NOT NULL DEFAULT 'NEW',
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS attempts (
  id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL,
  attempt_no INTEGER NOT NULL,
  mode TEXT NOT NULL DEFAULT 'inline',
  worktree TEXT,
  branch TEXT,
  base_commit TEXT,
  state TEXT NOT NULL DEFAULT 'RUNNING',
  prompt_path TEXT,
  events_path TEXT,
  final_message_path TEXT,
  diff_path TEXT,
  verify_path TEXT,
  review_path TEXT,
  failure_class TEXT,
  codex_session_id TEXT,
  returncode INTEGER,
  stdout_path TEXT,
  stderr_path TEXT,
  command_path TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL,
  FOREIGN KEY(task_id) REFERENCES tasks(id)
);

CREATE TABLE IF NOT EXISTS verifications (
  id TEXT PRIMARY KEY,
  task_id TEXT NOT NULL,
  attempt_id TEXT,
  command TEXT NOT NULL,
  status TEXT NOT NULL,
  exit_code INTEGER,
  duration_ms INTEGER NOT NULL,
  summary TEXT NOT NULL,
  log_path TEXT,
  evidence_level TEXT NOT NULL DEFAULT 'local',
  created_at TEXT NOT NULL,
  FOREIGN KEY(task_id) REFERENCES tasks(id),
  FOREIGN KEY(attempt_id) REFERENCES attempts(id)
);

CREATE TABLE IF NOT EXISTS budget_events (
  id TEXT PRIMARY KEY,
  task_id TEXT,
  attempt_id TEXT,
  kind TEXT NOT NULL,
  amount REAL NOT NULL,
  unit TEXT NOT NULL DEFAULT 'usd',
  note TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL,
  FOREIGN KEY(task_id) REFERENCES tasks(id),
  FOREIGN KEY(attempt_id) REFERENCES attempts(id)
);
"""


JSON_FIELDS = {
    "acceptance_criteria",
    "allowed_paths",
    "forbidden_paths",
    "validation_commands",
}


def encode(value: list[str]) -> str:
    return json.dumps(value, ensure_ascii=False)


def decode(value: str | None) -> list[str]:
    if not value:
        return []
    return list(json.loads(value))


class Ledger:
    def __init__(self, paths: LoopPaths):
        self.paths = paths

    def connect(self) -> sqlite3.Connection:
        if not self.paths.ledger.exists():
            raise FileNotFoundError(
                f"Loop runtime is not initialized: {self.paths.ledger}"
            )
        conn = sqlite3.connect(self.paths.ledger)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init(self, force: bool = False) -> None:
        self.paths.runtime.mkdir(parents=True, exist_ok=True)
        for directory in (
            self.paths.tasks_dir,
            self.paths.attempts_dir,
            self.paths.context_dir,
            self.paths.logs_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

        if self.paths.config.exists() and not force:
            save_config(self.paths, load_config(self.paths))
        else:
            save_config(self.paths, default_config(self.paths))

        with sqlite3.connect(self.paths.ledger) as conn:
            conn.executescript(SCHEMA)
            self._migrate(conn)

        append_receipt(
            self.paths.receipts,
            "runtime.initialized",
            {"root": str(self.paths.root), "force": force},
        )
        self._ensure_gitignore_runtime_entries()

    def _ensure_gitignore_runtime_entries(self) -> None:
        if not (self.paths.root / ".git").exists():
            return

        gitignore = self.paths.root / ".gitignore"
        existing = gitignore.read_text(encoding="utf-8") if gitignore.exists() else ""
        lines = existing.splitlines()
        line_set = {line.strip() for line in lines}
        additions = [f"{self.paths.runtime.name}/"]
        missing = [entry for entry in additions if entry not in line_set]
        if not missing:
            return

        next_lines = list(lines)
        if existing and not existing.endswith("\n"):
            next_lines.append("")
        next_lines.extend(missing)
        gitignore.write_text("\n".join(next_lines).rstrip("\n") + "\n", encoding="utf-8")

    def create_task(
        self,
        title: str,
        goal: str,
        source: str,
        acceptance_criteria: list[str],
        allowed_paths: list[str],
        forbidden_paths: list[str],
        validation_commands: list[str],
        risk_level: str,
        max_attempts: int,
    ) -> dict[str, Any]:
        task_id = self._next_task_id()
        now = now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO tasks (
                  id, title, source, goal, acceptance_criteria, allowed_paths,
                  forbidden_paths, validation_commands, risk_level,
                  max_attempts, state, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'NEW', ?, ?)
                """,
                (
                    task_id,
                    title,
                    source,
                    goal,
                    encode(acceptance_criteria),
                    encode(allowed_paths),
                    encode(forbidden_paths),
                    encode(validation_commands),
                    risk_level,
                    max_attempts,
                    now,
                    now,
                ),
            )

        task = self.get_task(task_id)
        self._write_task_markdown(task)
        append_receipt(self.paths.receipts, "task.created", {"task_id": task_id})
        return task

    def list_tasks(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks ORDER BY created_at ASC, id ASC"
            ).fetchall()
        return [self._task_from_row(row) for row in rows]

    def get_task(self, task_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
        if row is None:
            raise KeyError(f"Unknown task: {task_id}")
        return self._task_from_row(row)

    def update_task_state(self, task_id: str, state: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE tasks SET state = ?, updated_at = ? WHERE id = ?",
                (state, now_iso(), task_id),
            )
        append_receipt(
            self.paths.receipts,
            "task.state_changed",
            {"task_id": task_id, "state": state},
        )

    def update_task_validation_commands(
        self,
        task_id: str,
        validation_commands: list[str],
        *,
        reason: str = "",
        state: str | None = None,
    ) -> dict[str, Any]:
        task = self.get_task(task_id)
        old_commands = list(task["validation_commands"])
        next_state = state if state is not None else task["state"]
        now = now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE tasks
                SET validation_commands = ?, state = ?, updated_at = ?
                WHERE id = ?
                """,
                (encode(validation_commands), next_state, now, task_id),
            )
        updated = self.get_task(task_id)
        self._write_task_markdown(updated)
        append_receipt(
            self.paths.receipts,
            "task.validation_commands_updated",
            {
                "task_id": task_id,
                "old_validation_commands": old_commands,
                "new_validation_commands": validation_commands,
                "state": next_state,
                "reason": reason,
            },
        )
        if next_state != task["state"]:
            append_receipt(
                self.paths.receipts,
                "task.state_changed",
                {"task_id": task_id, "state": next_state},
            )
        return updated

    def create_attempt(
        self,
        task_id: str,
        mode: str = "inline",
        worktree: str | None = None,
        branch: str | None = None,
        base_commit: str | None = None,
    ) -> dict[str, Any]:
        task = self.get_task(task_id)
        attempt_no = self._next_attempt_no(task_id)
        attempt_id = f"ATTEMPT-{attempt_no:03d}"
        attempt_dir = self.attempt_dir(task_id, attempt_id)
        attempt_dir.mkdir(parents=True, exist_ok=True)
        prompt_path = attempt_dir / "prompt.md"
        events_path = attempt_dir / "events.jsonl"
        final_path = attempt_dir / "final.md"
        diff_path = attempt_dir / "diff.patch"
        verify_path = attempt_dir / "verify.json"
        review_path = attempt_dir / "review.md"
        prompt_path.write_text(self.build_prompt(task), encoding="utf-8")
        events_path.touch()
        attempt_root = Path(worktree) if worktree else self.paths.root
        create_change_scope(
            self.paths,
            task_id,
            attempt_id,
            attempt_dir,
            attempt_root,
            branch=branch,
            base_commit=base_commit,
        )

        now = now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO attempts (
                  id, task_id, attempt_no, mode, worktree, branch, base_commit,
                  state, prompt_path, events_path, final_message_path, diff_path,
                  verify_path, review_path, created_at, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, 'RUNNING', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    attempt_id,
                    task_id,
                    attempt_no,
                    mode,
                    worktree,
                    branch,
                    base_commit,
                    str(prompt_path),
                    str(events_path),
                    str(final_path),
                    str(diff_path),
                    str(verify_path),
                    str(review_path),
                    now,
                    now,
                ),
            )
        self.update_task_state(task_id, "RUNNING")
        append_receipt(
            self.paths.receipts,
            "attempt.started",
            {"task_id": task_id, "attempt_id": attempt_id, "mode": mode},
        )
        return self.get_attempt(task_id, attempt_id)

    def record_attempt_execution(
        self,
        task_id: str,
        attempt_id: str,
        codex_session_id: str | None,
        returncode: int | None,
        stdout_path: str | None,
        stderr_path: str | None,
        command_path: str | None,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE attempts
                SET codex_session_id = ?, returncode = ?, stdout_path = ?,
                    stderr_path = ?, command_path = ?, updated_at = ?
                WHERE task_id = ? AND id = ?
                """,
                (
                    codex_session_id,
                    returncode,
                    stdout_path,
                    stderr_path,
                    command_path,
                    now_iso(),
                    task_id,
                    attempt_id,
                ),
            )
        append_receipt(
            self.paths.receipts,
            "attempt.execution_recorded",
            {
                "task_id": task_id,
                "attempt_id": attempt_id,
                "codex_session_id": codex_session_id,
                "returncode": returncode,
            },
        )

    def finish_attempt(
        self,
        task_id: str,
        attempt_id: str,
        state: str,
        summary: str,
        failure_class: str | None = None,
    ) -> dict[str, Any]:
        attempt = self.get_attempt(task_id, attempt_id)
        final_path = Path(attempt["final_message_path"])
        summary_text = summary.rstrip()
        existing = ""
        if final_path.exists():
            existing = final_path.read_text(encoding="utf-8").strip()
        if existing and existing != summary_text:
            final = f"{existing}\n\n## Loop Attempt Summary\n\n{summary_text}\n"
        else:
            final = f"{summary_text}\n"
        final_path.write_text(final, encoding="utf-8")
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE attempts
                SET state = ?, failure_class = ?, updated_at = ?
                WHERE task_id = ? AND id = ?
                """,
                (state, failure_class, now_iso(), task_id, attempt_id),
            )
            conn.execute(
                "UPDATE tasks SET state = ?, updated_at = ? WHERE id = ?",
                (state, now_iso(), task_id),
            )
        append_receipt(
            self.paths.receipts,
            "attempt.finished",
            {
                "task_id": task_id,
                "attempt_id": attempt_id,
                "state": state,
                "failure_class": failure_class,
            },
        )
        append_receipt(
            self.paths.receipts,
            "task.state_changed",
            {"task_id": task_id, "state": state},
        )
        return self.get_attempt(task_id, attempt_id)

    def get_attempt(self, task_id: str, attempt_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM attempts WHERE task_id = ? AND id = ?",
                (task_id, attempt_id),
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown attempt: {task_id}/{attempt_id}")
        return dict(row)

    def latest_attempt(self, task_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT * FROM attempts
                WHERE task_id = ?
                ORDER BY attempt_no DESC
                LIMIT 1
                """,
                (task_id,),
            ).fetchone()
        return dict(row) if row else None

    def list_attempts(self, task_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM attempts
                WHERE task_id = ?
                ORDER BY attempt_no ASC
                """,
                (task_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def add_verification(
        self,
        task_id: str,
        attempt_id: str | None,
        command: str,
        status: str,
        exit_code: int | None,
        duration_ms: int,
        summary: str,
        log_path: str | None,
        evidence_level: str = "local",
    ) -> dict[str, Any]:
        verification_id = f"VERIFY-{self._next_verification_no():03d}"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO verifications (
                  id, task_id, attempt_id, command, status, exit_code,
                  duration_ms, summary, log_path, evidence_level, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    verification_id,
                    task_id,
                    attempt_id,
                    command,
                    status,
                    exit_code,
                    duration_ms,
                    summary,
                    log_path,
                    evidence_level,
                    now_iso(),
                ),
            )
        append_receipt(
            self.paths.receipts,
            "verification.recorded",
            {
                "task_id": task_id,
                "attempt_id": attempt_id,
                "verification_id": verification_id,
                "status": status,
            },
        )
        return self.get_verification(verification_id)

    def get_verification(self, verification_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM verifications WHERE id = ?", (verification_id,)
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown verification: {verification_id}")
        return dict(row)

    def list_verifications(self, task_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM verifications
                WHERE task_id = ?
                ORDER BY created_at ASC, id ASC
                """,
                (task_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def add_budget_event(
        self,
        kind: str,
        amount: float,
        unit: str = "usd",
        task_id: str | None = None,
        attempt_id: str | None = None,
        note: str = "",
    ) -> dict[str, Any]:
        event_id = f"BUDGET-{self._next_budget_no():03d}"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO budget_events (
                  id, task_id, attempt_id, kind, amount, unit, note, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    event_id,
                    task_id,
                    attempt_id,
                    kind,
                    amount,
                    unit,
                    note,
                    now_iso(),
                ),
            )
        append_receipt(
            self.paths.receipts,
            "budget.recorded",
            {
                "id": event_id,
                "task_id": task_id,
                "attempt_id": attempt_id,
                "kind": kind,
                "amount": amount,
                "unit": unit,
            },
        )
        return self.get_budget_event(event_id)

    def get_budget_event(self, event_id: str) -> dict[str, Any]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM budget_events WHERE id = ?", (event_id,)
            ).fetchone()
        if row is None:
            raise KeyError(f"Unknown budget event: {event_id}")
        return dict(row)

    def list_budget_events(self, task_id: str | None = None) -> list[dict[str, Any]]:
        with self.connect() as conn:
            if task_id:
                rows = conn.execute(
                    """
                    SELECT * FROM budget_events
                    WHERE task_id = ?
                    ORDER BY created_at ASC, id ASC
                    """,
                    (task_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM budget_events ORDER BY created_at ASC, id ASC"
                ).fetchall()
        return [dict(row) for row in rows]

    def budget_summary(self, task_id: str | None = None) -> dict[str, Any]:
        events = self.list_budget_events(task_id)
        totals: dict[str, float] = {}
        by_kind: dict[str, float] = {}
        for event in events:
            unit = event["unit"]
            kind = event["kind"]
            amount = float(event["amount"])
            totals[unit] = totals.get(unit, 0.0) + amount
            by_kind[kind] = by_kind.get(kind, 0.0) + amount
        return {
            "task_id": task_id,
            "totals": totals,
            "by_kind": by_kind,
            "events": events,
        }

    def attempt_dir(self, task_id: str, attempt_id: str) -> Path:
        return self.paths.attempts_dir / task_id / attempt_id

    def build_prompt(self, task: dict[str, Any]) -> str:
        lines = [
            "# Codex Executor Attempt",
            "",
            f"task_id: {task['id']}",
            f"title: {task['title']}",
            f"risk_level: {task['risk_level']}",
            "",
            "## Goal",
            task["goal"],
            "",
            "## Acceptance Criteria",
            *[f"- {item}" for item in task["acceptance_criteria"]],
            "",
            "## Allowed Paths",
            *[f"- {item}" for item in task["allowed_paths"]],
            "",
            "## Forbidden Paths",
            *[f"- {item}" for item in task["forbidden_paths"]],
            "",
            "## Validation Commands",
            *[f"- `{item}`" for item in task["validation_commands"]],
            "",
            "## Stop Conditions",
            "- Stop and request a human gate if scope expands.",
            "- Stop and request a human gate for secrets, deploys, auth, payment, or migrations.",
            "- Do not mark done without verifier evidence or explicit human decision.",
            "",
            "## Output Contract",
            "Return status, summary, changed files, commands run, verification, risks, and next action.",
            "",
        ]
        return "\n".join(lines)

    def _next_task_id(self) -> str:
        with self.connect() as conn:
            rows = conn.execute("SELECT id FROM tasks").fetchall()
        max_id = 0
        for row in rows:
            value = row["id"]
            if value.startswith("TASK-"):
                try:
                    max_id = max(max_id, int(value.split("-", 1)[1]))
                except ValueError:
                    continue
        return f"TASK-{max_id + 1:03d}"

    def _next_attempt_no(self, task_id: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(attempt_no), 0) AS n FROM attempts",
            ).fetchone()
        return int(row["n"]) + 1

    def _next_verification_no(self) -> int:
        with self.connect() as conn:
            rows = conn.execute("SELECT id FROM verifications").fetchall()
        max_id = 0
        for row in rows:
            value = row["id"]
            if value.startswith("VERIFY-"):
                try:
                    max_id = max(max_id, int(value.split("-", 1)[1]))
                except ValueError:
                    continue
        return max_id + 1

    def _next_budget_no(self) -> int:
        with self.connect() as conn:
            rows = conn.execute("SELECT id FROM budget_events").fetchall()
        max_id = 0
        for row in rows:
            value = row["id"]
            if value.startswith("BUDGET-"):
                try:
                    max_id = max(max_id, int(value.split("-", 1)[1]))
                except ValueError:
                    continue
        return max_id + 1

    def _task_from_row(self, row: sqlite3.Row) -> dict[str, Any]:
        task = dict(row)
        for field in JSON_FIELDS:
            task[field] = decode(task[field])
        return task

    def _write_task_markdown(self, task: dict[str, Any]) -> None:
        path = self.paths.tasks_dir / f"{task['id']}.md"
        lines = [
            f"# {task['id']} {task['title']}",
            "",
            f"- state: {task['state']}",
            f"- source: {task['source']}",
            f"- risk: {task['risk_level']}",
            f"- max_attempts: {task['max_attempts']}",
            "",
            "## Goal",
            "",
            task["goal"],
            "",
            "## Acceptance Criteria",
            "",
            *[f"- {item}" for item in task["acceptance_criteria"]],
            "",
            "## Validation Commands",
            "",
            *[f"- `{item}`" for item in task["validation_commands"]],
            "",
        ]
        path.write_text("\n".join(lines), encoding="utf-8")

    def _migrate(self, conn: sqlite3.Connection) -> None:
        columns = {
            row[1] for row in conn.execute("PRAGMA table_info(attempts)").fetchall()
        }
        desired = {
            "codex_session_id": "TEXT",
            "returncode": "INTEGER",
            "stdout_path": "TEXT",
            "stderr_path": "TEXT",
            "command_path": "TEXT",
        }
        for column, column_type in desired.items():
            if column not in columns:
                conn.execute(f"ALTER TABLE attempts ADD COLUMN {column} {column_type}")
