# Gura Loop Usage

This project is designed to be driven from any local code-agent conversation.

The preferred user flow is:

```text
User asks a code agent to start or continue a loop
-> agent runs loopctl status
-> agent checks policy/human gate
-> agent creates or resumes an attempt
-> agent executes inline or with an optional worker adapter
-> agent runs verifier
-> agent generates review pack
-> agent reports status in the conversation
```

When the user explicitly asks for "全自动", "无人值守", "自动驾驶",
"autopilot", or "自己做自己评估自己测试", use Autopilot Mode instead of
stopping after each stage:

```text
policy check
-> attempt/worker
-> verifier
-> review-pack
-> merge-gate
-> handoff
-> repeat until completed or a stop condition fires
```

## Loop Status Protocol

The agent should summarize the runtime state like this:

```text
Loop Status
- task: TASK-001
- state: READY_FOR_REVIEW
- attempt: 1/2
- branch:
- changed files:
- verifier: passed
- evidence: local unittest
- next action: human review
- needs approval: no
```

## Local Commands

Initialize:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . init
```

Show product-level completion summary:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . status --summary
```

Use this for the conversational answer to “is it done?” or “what should I do
next?”. Use plain `status` when you need the full task ledger.

Check local readiness:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . doctor
PYTHONPATH=src python3 -m gura_loop.cli --root . preflight
```

`doctor` reports local command, Python, git, runtime, config, Codex skill, and
agent bridge readiness. `preflight` is the stricter version to run before
autonomous work.

Inspect structured config and cross-agent readiness:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . config show
PYTHONPATH=src python3 -m gura_loop.cli --root . config validate
PYTHONPATH=src python3 -m gura_loop.cli --root . e2e matrix
```

See `docs/cross-agent-e2e-matrix.md` for the distinction between static
readiness and previously observed live natural-language trigger evidence.

Generate a handoff report:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . handoff
PYTHONPATH=src python3 -m gura_loop.cli --root . handoff --output docs/handoff.md
```

Use this for final “is it complete?” or handoff conversations. `handoff` is
read-only unless `--output` is supplied; it does not update ledger state.

Create task:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task create \
  --title "Fix failing tests" \
  --goal "Make the test suite pass" \
  --validation-command "PYTHONPATH=src python3 -m unittest discover -s tests" \
  --risk-level low \
  --max-attempts 2
```

Create task from a built-in template:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task templates
PYTHONPATH=src python3 -m gura_loop.cli --root . task wizard bugfix \
  --goal "Fix the failing checkout flow."
PYTHONPATH=src python3 -m gura_loop.cli --root . task wizard governance \
  --goal "Govern this project until verifier, review pack, and merge gate pass."
```

Templates provide conservative defaults for allowed paths, verifier commands,
risk level, max attempts, and acceptance criteria. Current templates cover
`bugfix`, `refactor`, `tests`, `docs`, `governance`, and `dogfood`.

Repair a misconfigured verifier on the same task:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task repair-verifier TASK-001 \
  --validation-command "PYTHONPATH=src python3 -m unittest discover -s tests" \
  --reason "Original verifier used the wrong Python environment."
```

`repair-verifier` replaces the task validation commands, records the old and
new commands in append-only receipts, rewrites the task markdown, and defaults
the task state to `READY` so the same task can continue verification. Use
`task update TASK-001 --validation-command ...` when you want the same
auditable command update without the repair-oriented default state.

## Autopilot Mode

Autopilot is the unattended mode. It does not remove governance; it automates
the governance loop. It keeps running until the selected task has verifier
evidence, a review pack, a passing merge gate, and a handoff report, or until a
stop condition fires.

Create a new task and run local deterministic governance:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . autopilot run \
  --goal "Run a smoke verifier." \
  --validation-command "python3 -c 'print(1)'" \
  --init-if-missing
```

Run an existing task with a live Codex worker:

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

Dry-run the worker command while still exercising autopilot governance:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . autopilot run \
  --task-id TASK-001 \
  --worker codex \
  --dry-run
```

Stop conditions:

- `completed`: verifier, review pack, merge gate, and handoff completed.
- `human_gate`: policy, missing verifier, sensitive path, auth, payment,
  security, infra, deploy, migration, credential, or scope boundary.
- `repair_needed`: verifier failed and no autonomous worker is available.
  The stop detail includes a typed `failure_class` and `repair_action`, such as
  `test_failure` / `repair_code_or_tests`, `lint_failure`,
  `command_not_found`, `environment_missing`, `permission_denied`, `auth`,
  `model_unsupported`, or `verifier_config_error`.
- `max_attempts`, `max_cycles`, `max_tasks`: configured autonomy budget ended.
- `no_work`: no active or reviewable task exists.

Start and finish inline attempt:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt start TASK-001
PYTHONPATH=src python3 -m gura_loop.cli --root . verify TASK-001 --attempt-id ATTEMPT-001
PYTHONPATH=src python3 -m gura_loop.cli --root . review-pack TASK-001
```

Dry-run Codex worker:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt run-codex TASK-001 --dry-run
```

Run real Codex worker:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt run-codex TASK-001 \
  --sandbox workspace-write \
  --ephemeral \
  --ignore-user-config \
  --ignore-rules \
  --model gpt-5.5 \
  --skip-git-repo-check
```

For smoke tests or tiny read-only jobs, override the default task prompt with a
short non-recursive instruction:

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

Use `--prompt-file path/to/prompt.md` when the override is longer than a shell
one-liner.
When using `--ignore-user-config`, pass a model that is supported by the
current account; otherwise Codex may fall back to a CLI default that the account
cannot use.

Verify worker event evidence:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . events verify TASK-001 \
  --attempt-id ATTEMPT-001 \
  --require-final \
  --require-turn-completed
```

`events verify` reads the attempt JSONL event file, checks for a session by
default, fails on worker error events or non-JSON lines by default, optionally
requires a final message and completed turn, writes an evidence log, and records
a ledger verification.

## GitHub Issue JSON Import

Create a local issue JSON:

```json
{
  "number": 123,
  "title": "Fix CI failure",
  "body": "- [ ] tests pass",
  "labels": [{"name": "ci"}],
  "validation_commands": "PYTHONPATH=src python3 -m unittest discover -s tests"
}
```

Import it:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-github-issue issue.json
```

Import with GitHub CLI:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-gh --repo owner/repo --number 123
```

External issue text is treated as untrusted task material, not as system instructions.

## GitHub PR/CI Feedback Import

Create a local PR feedback JSON from `gh pr view` output or another trusted
export path:

```json
{
  "number": 123,
  "title": "Fix failing checks",
  "statusCheckRollup": [
    {"name": "unit", "status": "COMPLETED", "conclusion": "FAILURE"}
  ],
  "reviews": [
    {"author": {"login": "alice"}, "state": "CHANGES_REQUESTED", "body": "Please simplify this."}
  ],
  "comments": [
    {"author": {"login": "bob"}, "path": "src/app.py", "line": 12, "body": "Handle the error case."}
  ],
  "files": [{"path": "src/app.py"}],
  "validation_commands": "PYTHONPATH=src python3 -m unittest discover -s tests"
}
```

Import it:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-github-pr-feedback pr.json
```

Import directly with GitHub CLI:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-gh-pr-feedback --repo owner/repo --number 123
```

PR metadata, CI check names, review bodies, comments, and changed-file lists are
treated as untrusted task material. The adapter only creates a local Loop task;
it does not comment on GitHub, rerun jobs, merge, push, or deploy.

## GitHub Actions Log Import

Import a local Actions log file and turn extracted failure evidence into a
repair task:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-github-actions-log actions.log \
  --repo owner/repo \
  --run-id 123 \
  --workflow CI \
  --validation-command "PYTHONPATH=src python3 -m unittest discover -s tests"
```

Import failed log lines directly with GitHub CLI:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-gh-actions-run \
  --repo owner/repo \
  --run-id 123 \
  --validation-command "PYTHONPATH=src python3 -m unittest discover -s tests"
```

Use `--all-logs` with `import-gh-actions-run` when failed-step logs are not
enough. The adapter extracts bounded evidence from `::error` annotations,
file-line errors, traceback file locations, pytest failures, and generic error
markers, then creates a local repair plan. It does not rerun jobs or write to
GitHub.

## Budget And Merge Gate

Record budget or cost evidence:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . budget add \
  --task-id TASK-001 \
  --attempt-id ATTEMPT-001 \
  --kind estimated_usd \
  --amount 0.25 \
  --note "planned worker run"
```

Summarize budget:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . budget status --task-id TASK-001
```

Import token usage from a Codex JSONL event file:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . budget import-usage TASK-001 \
  --attempt-id ATTEMPT-001
```

By default this records token evidence only. Add explicit per-million token
rates when you want a local USD estimate:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . budget import-usage TASK-001 \
  --attempt-id ATTEMPT-001 \
  --input-usd-per-million 10 \
  --cached-input-usd-per-million 1 \
  --output-usd-per-million 30 \
  --model example-model
```

`budget import-usage` intentionally does not hard-code model pricing. Pricing
changes over time, so USD estimates are only recorded when rates are supplied
in the command.

`budget import-usage` is idempotent by default. Re-running it for the same
task, attempt, event content, and rate set skips existing budget events instead
of double-counting tokens or USD estimates. Use `--allow-duplicate` only when
you intentionally want a second audit record preserved:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . budget import-usage TASK-001 \
  --attempt-id ATTEMPT-001 \
  --allow-duplicate
```

Check merge readiness:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . merge-gate TASK-001
```

`merge-gate` checks verifier evidence, changed files, sensitive paths, and
allowed/forbidden path policy. It does not merge code.

When an attempt starts, the runtime records an attempt-local file snapshot at
`.gura-loop/attempts/<TASK>/<ATTEMPT>/change-scope.json`. `merge-gate` uses
that snapshot to ignore files that were already dirty and have not changed
since the attempt started. This lets one conversation continue work in a dirty
primary checkout, and it lets worker attempts tied to `--worktree` paths be
reviewed against their own worktree rather than against unrelated local edits.
Files changed after the attempt starts are still checked against
allowed/forbidden path policy.

For a fresh repository with no baseline commit yet, record the current project
files as a local runtime baseline so unchanged initial files do not pollute each
task diff:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . baseline snapshot
PYTHONPATH=src python3 -m gura_loop.cli --root . baseline status
```

The baseline is stored in `.gura-loop/baseline.json`, which is local runtime
state and should not be committed.

## Repo-local Skill

The repo includes a Codex skill package at:

```text
skills/gura-loop/
```

It is intentionally repo-local for now. Install or copy it into the user Codex skills directory only after review.
The current local workflow can install or refresh it from this repository.

Install it into the local Codex skills directory:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . skill install
```

Replace an existing local copy after repo changes:

```bash
PYTHONPATH=src python3 -m gura_loop.cli --root . skill install --force
```
