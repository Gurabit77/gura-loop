# Gura Loop

## English Overview

Gura Loop is a conversation-native Loop Engineering runtime for local code
agents. It turns an ordinary code-agent chat into a governed development loop:
tasks are tracked in a local ledger, attempts are isolated, verifier evidence
decides whether work is done, and human gates protect risky operations.

The public release is intentionally local-first. There is no hosted service, no
dashboard requirement, and no automatic remote write. You install or run it in a
repository, ask your local agent to start or continue a loop, and let
`.gura-loop/` hold the durable state and evidence.

## 中文简介

Gura Loop 是一个面向本地代码 Agent 的“对话原生 Loop Engineering 运行时”。
它把普通的代码 Agent 对话变成一个可恢复、可验证、可审计的开发闭环：任务写入本地
ledger，每次 attempt 有隔离边界，是否完成由 verifier 证据判断，高风险动作需要人类
确认。

这个公开版本保持本地优先：没有托管服务，没有网页仪表盘依赖，也不会自动写远端。
你可以在任意项目里安装或运行它，让本地 Agent 用自然语言启动或继续 loop，并由
`.gura-loop/` 保存持久状态和执行证据。

## Design Principle

The product principle is simple:

```text
Code-agent conversation = control plane
.gura-loop/ = durable state and evidence
git worktree = isolated execution
verifier = source of truth
human gate = responsibility boundary
```

## Public Release Shape

This clean public repository contains the runtime source, tests, documentation,
and repo-local skill package. Local audit state, private task ledgers, generated
caches, old git history, and internal backup notes are excluded from this
release copy.

This repository starts with a local MVP. There is no web UI and no daemon.
The user stays in their current code-agent chat and asks for loop actions such as:

```text
用 Gura Loop 为当前项目开一个 loop
用 loop 做一个项目
start a loop for this repo
continue the last loop
is the loop done?
run verifier
generate review pack
run autopilot until governed completion
```

## Conversation Quickstart

Use Gura Loop by talking to Codex, Claude Code, Mimo Code, Hermes, or another
local code agent, not by opening a separate dashboard:

```text
Start a loop for this repo and run the verifier.
Continue the current loop.
Show me the loop status summary.
Generate the handoff report.
Generate the review pack.
Check whether this task can merge.
Import this GitHub PR feedback as a local loop task.
Run Gura Loop autopilot until verifier, review pack, merge gate, and handoff are done.
```

The agent should inspect `.gura-loop/` with `loopctl status` or
`loopctl status --summary`, then report the result in the conversation. The
summary view is for the user-facing answer; the full status remains the ledger
view for audit.

## MVP Commands

Run from this repository:

```bash
python3 -m gura_loop.cli --root . init
python3 -m gura_loop.cli --root . task create \
  --title "Fix failing tests" \
  --goal "Make the test suite pass" \
  --validation-command "python3 -m unittest discover -s tests"
python3 -m gura_loop.cli --root . status
```

Run bounded unattended autopilot:

```bash
loopctl --root . autopilot run \
  --goal "Make the local test suite pass" \
  --validation-command "python3 -m unittest discover -s tests" \
  --worker codex \
  --ephemeral \
  --ignore-user-config \
  --ignore-rules \
  --model gpt-5.5 \
  --skip-git-repo-check
```

Autopilot keeps looping until verifier evidence, review pack, merge gate, and
handoff are complete, or until a stop condition fires: human gate, missing
verifier, max attempts, max cycles, unsupported model, auth/payment/security/
deploy/migration/credentials boundary, or worker failure exhaustion.

After package installation:

```bash
loopctl --root . init
loopctl --root . doctor
loopctl --root . preflight
loopctl --root . status
```

## Runtime Layout

```text
.gura-loop/
  config.json
  ledger.sqlite
  receipts.ndjson
  tasks/
  attempts/
  context/
  logs/
```

## Current Scope

Implemented in the first slice:

- runtime initialization
- `.gura-loop/` runtime directory with legacy runtime compatibility
- SQLite ledger
- append-only receipts
- product-level status summary
- project handoff report
- task creation
- auditable task verifier repair/update
- attempt creation and finish
- verifier runner
- review pack generator
- optional git worktree creation
- risk policy and human gate checks
- context-aware sensitive path policy that avoids test-file topic false positives while keeping secret and `.env` gates
- context pack generation
- Codex JSONL event parser for the optional Codex worker adapter
- `codex exec --json` worker adapter with dry-run support
- live worker event/session capture
- first-class worker event verification
- `--ephemeral` worker runs for narrow retries
- prompt override support for small non-recursive worker jobs
- GitHub issue JSON import
- GitHub issue import through `gh`
- GitHub PR/CI feedback import from JSON or `gh`
- GitHub Actions log ingestion and repair planning
- budget event tracking
- usage-derived token budget import with optional explicit USD rates
- idempotent usage budget import with explicit duplicate audit bypass
- merge gate checks
- fresh-repo baseline snapshots for merge gate
- attempt-scoped change ownership for dirty roots and worker worktrees
- public GitHub PR import smoke evidence
- repo Skill installer
- repo-local Codex Skill packaging for Codex conversations
- global `loopctl`, `gura-loop`, and `guraloop` entrypoints
- cross-agent bridge instructions for Claude Code, Mimo Code, Hermes, and other local code agents
- `doctor` and strict `preflight` readiness checks for local commands, Python,
  git, runtime write permissions, config, Codex skill, and agent bridges
- cross-agent e2e readiness matrix for Codex, Claude Code, Mimo, Mimo Code,
  and Hermes, with live-trigger evidence notes in
  `docs/cross-agent-e2e-matrix.md`
- structured `.gura-loop/config.json` schema for worker/model, budget,
  attempts, cycles, human gates, path policy, and default verifiers
- built-in task templates and `task wizard` for bugfix, refactor, tests, docs,
  governance, and dogfood loops
- attempt final preservation and task-state synchronization
- unsupported worker model classification
- typed verifier failure classification with repair actions for tests, lint,
  type-checking, missing commands, missing environment, permissions, auth,
  unsupported models, and verifier config errors
- bounded unattended `autopilot run` mode with policy, verifier, review-pack,
  merge-gate, and handoff governance

Handoff state:

- local MVP hardening is complete
- local commits exist; run `loopctl handoff` or `loopctl status --summary` for the current commit and completion view
- next actions are optional author amend or push, both by explicit approval
- see [docs/release-readiness.md](docs/release-readiness.md)

## Useful Commands

```bash
# Initialize runtime
PYTHONPATH=src python3 -m gura_loop.cli --root . init

# Show durable state
PYTHONPATH=src python3 -m gura_loop.cli --root . status

# Show user-facing completion summary
PYTHONPATH=src python3 -m gura_loop.cli --root . status --summary

# Check local readiness before autonomous runs
PYTHONPATH=src python3 -m gura_loop.cli --root . doctor
PYTHONPATH=src python3 -m gura_loop.cli --root . preflight

# Inspect structured runtime config
PYTHONPATH=src python3 -m gura_loop.cli --root . config show
PYTHONPATH=src python3 -m gura_loop.cli --root . config validate

# Check cross-agent bridge readiness
PYTHONPATH=src python3 -m gura_loop.cli --root . e2e matrix

# Create a task from a built-in template
PYTHONPATH=src python3 -m gura_loop.cli --root . task templates
PYTHONPATH=src python3 -m gura_loop.cli --root . task wizard governance \
  --goal "Govern this project until tests, review pack, and merge gate pass."

# Generate a Markdown handoff report for "is this done?" conversations
PYTHONPATH=src python3 -m gura_loop.cli --root . handoff
PYTHONPATH=src python3 -m gura_loop.cli --root . handoff --output docs/handoff.md

# Repair a misconfigured verifier without creating a new task
PYTHONPATH=src python3 -m gura_loop.cli --root . task repair-verifier TASK-001 \
  --validation-command "PYTHONPATH=src python3 -m unittest discover -s tests" \
  --reason "Original verifier used the wrong Python environment."

# Check policy/human gate
PYTHONPATH=src python3 -m gura_loop.cli --root . policy check TASK-001

# Build context pack for a task
PYTHONPATH=src python3 -m gura_loop.cli --root . context build TASK-001

# Dry-run a Codex worker attempt without calling the model
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt run-codex TASK-001 --dry-run

# Run unattended local governance without an inner AI worker
PYTHONPATH=src python3 -m gura_loop.cli --root . autopilot run \
  --goal "Run a smoke verifier" \
  --validation-command "python3 -c 'print(1)'" \
  --init-if-missing

# Run unattended autonomous repair with a Codex worker
PYTHONPATH=src python3 -m gura_loop.cli --root . autopilot run \
  --task-id TASK-001 \
  --worker codex \
  --ephemeral \
  --ignore-user-config \
  --ignore-rules \
  --model gpt-5.5 \
  --skip-git-repo-check

# Start an inline attempt and record its change-scope snapshot
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt start TASK-001

# Start an attempt tied to a worker worktree
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt start TASK-001 \
  --worktree /path/to/worker/worktree \
  --branch codex/task-001

# Run a narrow live worker attempt with a short non-recursive prompt
PYTHONPATH=src python3 -m gura_loop.cli --root . attempt run-codex TASK-001 \
  --ephemeral \
  --ignore-user-config \
  --ignore-rules \
  --model gpt-5.5 \
  --skip-git-repo-check \
  --prompt-text "Read README.md and return one concise status line. Do not run loopctl."

# Parse a Codex JSONL event file
PYTHONPATH=src python3 -m gura_loop.cli --root . events parse .gura-loop/attempts/TASK-001/ATTEMPT-001/events.jsonl

# Verify a Codex worker event file and record ledger evidence
PYTHONPATH=src python3 -m gura_loop.cli --root . events verify TASK-001 \
  --attempt-id ATTEMPT-001 \
  --require-final \
  --require-turn-completed

# Import GitHub PR/CI feedback as a Loop task from local JSON
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-github-pr-feedback pr.json

# Import GitHub PR/CI feedback as a Loop task through gh
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-gh-pr-feedback --repo owner/repo --number 123

# Import a GitHub Actions log as a repair task from a local log file
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-github-actions-log actions.log \
  --repo owner/repo \
  --run-id 123 \
  --validation-command "PYTHONPATH=src python3 -m unittest discover -s tests"

# Import failed GitHub Actions log lines through gh
PYTHONPATH=src python3 -m gura_loop.cli --root . task import-gh-actions-run \
  --repo owner/repo \
  --run-id 123

# Import token usage from Codex JSONL as budget evidence
PYTHONPATH=src python3 -m gura_loop.cli --root . budget import-usage TASK-001 \
  --attempt-id ATTEMPT-001

# Add optional USD estimate with explicit per-million token rates
PYTHONPATH=src python3 -m gura_loop.cli --root . budget import-usage TASK-001 \
  --attempt-id ATTEMPT-001 \
  --input-usd-per-million 10 \
  --cached-input-usd-per-million 1 \
  --output-usd-per-million 30

# Preserve an intentional duplicate audit record
PYTHONPATH=src python3 -m gura_loop.cli --root . budget import-usage TASK-001 \
  --attempt-id ATTEMPT-001 \
  --allow-duplicate

# Install the conversation skill into the local Codex skills directory
PYTHONPATH=src python3 -m gura_loop.cli --root . skill install

# Record budget evidence
PYTHONPATH=src python3 -m gura_loop.cli --root . budget add --task-id TASK-001 --kind estimated_usd --amount 0.25

# Record current project files as the local merge-gate baseline
PYTHONPATH=src python3 -m gura_loop.cli --root . baseline snapshot

# Check baseline drift
PYTHONPATH=src python3 -m gura_loop.cli --root . baseline status

# Check merge readiness
PYTHONPATH=src python3 -m gura_loop.cli --root . merge-gate TASK-001
```

`merge-gate` filters files that were already dirty when the active attempt
started, using `.gura-loop/attempts/.../change-scope.json`, then applies
allowed/forbidden path policy only to files changed during the attempt.

See [docs/usage.md](docs/usage.md) for the conversation-native workflow.
