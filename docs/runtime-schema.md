# Runtime Schema

Runtime state lives in `.gura-loop/`.

The structured local policy/config file is:

```text
.gura-loop/config.json
```

It currently contains:

- `runtime`: default risk level, max attempts, and worktree base.
- `autopilot`: default worker, model hint, attempts, cycles, tasks, timeout,
  budget caps, and Codex worker flags.
- `policy`: human-gate paths, sensitive path keywords, secret path keywords,
  and default path constraints.
- `verifiers`: default commands and reusable template commands.
- `agents`: local bridge files and commands for Codex, Claude Code, Mimo,
  Mimo Code, and Hermes.

The durable source of truth is SQLite:

```text
.gura-loop/ledger.sqlite
```

The append-only audit trail is:

```text
.gura-loop/receipts.ndjson
```

Autopilot runs are recorded in the same receipt stream:

- `autopilot.started`
- `autopilot.step`
- `autopilot.finished`

Each step records the task id, status, stop detail, and actions such as
`inline_attempt`, `codex_worker`, `verify`, `review_pack`, and `merge_gate`.

## Tables

### tasks

Tracks task goal, risk, validation commands, path constraints, max attempts, and state.

### attempts

Tracks each execution attempt:

- mode: `inline` or `codex_exec`
- worktree / branch / base commit
- prompt / events / final / diff / verify / review artifact paths
- Codex session id
- process return code
- stdout/stderr/command artifact paths
- failure class
- change-scope artifact at attempt start

### verifications

Tracks deterministic or local evidence:

- command
- status
- exit code
- duration
- log path
- evidence level

### budget_events

Tracks cost, estimate, or token-budget evidence:

- kind
- amount
- unit
- task id
- attempt id
- note

## Artifacts

Each attempt gets:

```text
.gura-loop/attempts/TASK-001/ATTEMPT-001/
  prompt.md
  events.jsonl
  final.md
  diff.patch
  verify.json
  review.md
  change-scope.json
  events.stdout.jsonl
  events.stderr.log
  events.command.json
```

## Repo-local Skill

```text
skills/gura-loop/
  SKILL.md
  agents/openai.yaml
  references/loopctl.md
```
