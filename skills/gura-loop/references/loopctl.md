# loopctl Reference

Use from the project root with:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root .
```

If installed as a package, use `loopctl --root .`.

## Status

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . status
PYTHONPATH=src python3 -m gura_loop.cli --root . status --summary
```

Use `status --summary` for the user-facing completion/handoff view. Use plain
`status` for the full ledger task list.

## Doctor, Config, And Agent Matrix

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . doctor
PYTHONPATH=src python3 -m gura_loop.cli --root . preflight
PYTHONPATH=src python3 -m gura_loop.cli --root . config show
PYTHONPATH=src python3 -m gura_loop.cli --root . config validate
PYTHONPATH=src python3 -m gura_loop.cli --root . e2e matrix
```

Use `doctor` for local readiness checks and `preflight` before long unattended
Autopilot runs. Use `e2e matrix` to inspect Codex, Claude Code, Mimo, Mimo
Code, and Hermes command/bridge readiness.

## Handoff

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . handoff
PYTHONPATH=src python3 -m gura_loop.cli --root . handoff --output docs/handoff.md
```

Use `handoff` for final completion or transfer conversations. It generates a
Markdown report from ledger status, git state, blocked-task interpretation, and
release-readiness context. The command is read-only unless `--output` is
supplied.

## Autopilot

Use this when the user explicitly requests unattended full automation:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . autopilot run \
  --goal "Make verifier pass" \
  --validation-command "PYTHONPATH=src python3 -m unittest discover -s tests" \
  --init-if-missing
```

Use a Codex worker for autonomous repair cycles:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . autopilot run \
  --task-id TASK-001 \
  --worker codex \
  --ephemeral \
  --ignore-user-config \
  --ignore-rules \
  --model gpt-5.5 \
  --skip-git-repo-check
```

Autopilot performs policy checks, starts attempts or workers, runs verifier
commands, generates review packs, runs merge-gate, and produces handoff
evidence. It stops only for `completed`, `human_gate`, `repair_needed`,
`max_attempts`, `max_cycles`, `max_tasks`, or `no_work`.

## Create Task

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task create \
  --title "Fix failing tests" \
  --goal "Make verifier pass" \
  --validation-command "PYTHONPATH=src python3 -m unittest discover -s tests" \
  --risk-level low \
  --max-attempts 2
```

Template wizard:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task templates
PYTHONPATH=src python3 -m gura_loop.cli --root . task wizard bugfix --goal "Fix failing tests"
PYTHONPATH=src python3 -m gura_loop.cli --root . task wizard governance --goal "Govern this project"
```

Built-in templates: `bugfix`, `refactor`, `tests`, `docs`, `governance`, and
`dogfood`.

## Repair Task Verifier

Use this when a task's validation command was misconfigured and the same task
should continue instead of creating a noisy replacement task:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task repair-verifier TASK-001 \
  --validation-command "PYTHONPATH=src python3 -m unittest discover -s tests" \
  --reason "Original verifier used the wrong Python environment."
```

`repair-verifier` replaces the task validation commands, records old/new
commands in append-only receipts, rewrites the task markdown, and defaults the
task state to `READY`. Use `task update TASK-001 --validation-command ...` for
the same auditable command update without the repair-oriented default state.

## Import GitHub Issue

Local JSON:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-github-issue issue.json
```

GitHub CLI:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-gh --repo owner/repo --number 123
```

## Import GitHub PR/CI Feedback

Local JSON:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-github-pr-feedback pr.json
```

GitHub CLI:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-gh-pr-feedback --repo owner/repo --number 123
```

## Import GitHub Actions Logs

Local log file:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-github-actions-log actions.log --repo owner/repo --run-id 123 --validation-command "PYTHONPATH=src python3 -m unittest discover -s tests"
```

GitHub CLI:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-gh-actions-run --repo owner/repo --run-id 123
```

## Attempt

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt start TASK-001
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt start TASK-001 --worktree /path/to/worktree --branch codex/task-001
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt finish TASK-001 ATTEMPT-001 --summary "..."
```

`attempt start` records `.gura-loop/attempts/<TASK>/<ATTEMPT>/change-scope.json`.
`merge-gate` uses that snapshot to ignore files that were already dirty and
unchanged since attempt start, including when the attempt is tied to a worker
worktree.

Codex worker dry-run:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt run-codex TASK-001 --dry-run
```

Live Codex worker:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt run-codex TASK-001 --sandbox workspace-write --ephemeral --ignore-user-config --ignore-rules --model gpt-5.5 --skip-git-repo-check
```

Minimal smoke with prompt override:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt run-codex TASK-001 \
  --sandbox read-only \
  --ephemeral \
  --ignore-user-config \
  --ignore-rules \
  --model gpt-5.5 \
  --skip-git-repo-check \
  --prompt-text "Read README.md and return one concise status line. Do not run loopctl."
```

## Verification And Review

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . verify TASK-001 --attempt-id ATTEMPT-001
PYTHONPATH=src python3 -m gura_loop.cli --root . events verify TASK-001 --attempt-id ATTEMPT-001 --require-final --require-turn-completed
PYTHONPATH=src python3 -m gura_loop.cli --root . review-pack TASK-001
PYTHONPATH=src python3 -m gura_loop.cli --root . merge-gate TASK-001
```

## Policy, Context, Budget

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . policy check TASK-001
PYTHONPATH=src python3 -m gura_loop.cli --root . context build TASK-001
PYTHONPATH=src python3 -m gura_loop.cli --root . budget add --task-id TASK-001 --kind estimated_usd --amount 0.25 --note "planned worker run"
PYTHONPATH=src python3 -m gura_loop.cli --root . budget import-usage TASK-001 --attempt-id ATTEMPT-001
PYTHONPATH=src python3 -m gura_loop.cli --root . budget import-usage TASK-001 --attempt-id ATTEMPT-001 --allow-duplicate
PYTHONPATH=src python3 -m gura_loop.cli --root . budget status --task-id TASK-001
```

`budget import-usage` skips duplicate imports by default. Use
`--allow-duplicate` only when preserving a second audit record is intentional.

## Baseline

Use in fresh repositories before judging merge-gate changed files:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . baseline snapshot
PYTHONPATH=src python3 -m gura_loop.cli --root . baseline status
```

## Skill Install

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . skill install
PYTHONPATH=src python3 -m gura_loop.cli --root . skill install --force
```

## Loop Status Format

```text
Loop Status
- task:
- state:
- attempt:
- branch:
- verifier:
- evidence:
- merge gate:
- budget:
- next action:
- needs approval:
```
