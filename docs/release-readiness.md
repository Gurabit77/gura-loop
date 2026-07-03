# Release Readiness

Updated: 2026-06-22

Gura Loop is ready for human review as a local, conversation-native Loop
Engineering runtime. The current scope is intentionally local: the current
code-agent conversation remains the control plane, `.gura-loop/` remains the durable evidence store, and no
web UI, daemon, deployment flow, or remote write automation is required.

## Ready Surface

- Local task ledger, receipts, attempts, context packs, verifier evidence, and
  review packs.
- Auditable task verifier repair/update, so a bad validation command can be
  corrected without creating a noisy replacement task.
- Inline attempts and `codex exec --json` worker attempts with prompt override,
  isolated worker flags, event capture, event verification, and failure
  classification.
- Risk policy and human gate checks for sensitive paths and high-risk task
  material.
- Context-aware sensitive path policy that keeps production auth/deploy/migration
  gates while avoiding test-file topic false positives.
- Merge gate with fresh-repo baseline filtering and attempt-scoped change
  ownership for dirty roots and worker worktrees.
- GitHub issue, PR/CI feedback, and Actions log import into local untrusted Loop
  tasks.
- Budget event tracking, usage-derived token import, explicit-rate USD
  estimates, and idempotent re-import protection.
- Repo-local Codex Skill and cross-agent bridge instructions for
  conversation-native use from Codex, Claude Code, Mimo Code, Hermes, or other
  local code agents.
- Doctor/preflight readiness checks and a cross-agent e2e matrix for Codex,
  Claude Code, Mimo, Mimo Code, and Hermes.
- Built-in task templates/wizard for common bugfix, refactor, tests, docs,
  governance, and dogfood loops.
- Structured runtime config schema for worker/model, budget, attempts, cycles,
  human gates, path policy, and default verifier commands.
- Typed verifier failure classification with repair actions, so Autopilot can
  distinguish test failures, lint/type errors, missing commands, missing
  dependencies, permission boundaries, auth/model problems, and verifier config
  errors.
- Read-only handoff report generation for final completion and transfer
  conversations.
- Bounded unattended Autopilot Mode for explicitly authorized full-auto runs:
  policy check, attempt/worker, verifier, review-pack, merge-gate, and handoff
  repeat until completion or a governed stop condition.

## Evidence

- Full test suite: `PYTHONPATH=src python3 -m unittest discover -s tests`
  currently runs 48 tests successfully.
- Compile check: `PYTHONPATH=src python3 -m compileall -q src tests`.
- Skill package presence check: `skills/gura-loop/SKILL.md`.
- Readiness checks: `loopctl doctor`, `loopctl preflight`, and
  `loopctl e2e matrix`.
- Cross-agent evidence notes: `docs/cross-agent-e2e-matrix.md`.
- Successful public GitHub PR import smoke: `TASK-018`, imported
  `psf/requests#7520` from the GitHub public REST API without authentication.
- The public repository intentionally excludes local `.gura-loop/` audit
  ledgers, review packs, and worker session artifacts.

## Historical Blocked Tasks

`TASK-004` and `TASK-007` should remain `BLOCKED`; they are not unfinished work.
They are historical smoke evidence:

- `TASK-004` proved the first live worker path could launch but hit a context
  window limit.
- `TASK-007` proved isolated worker launch worked, but the default task prompt
  caused recursive `loopctl` execution.

Later tasks absorbed those lessons:

- `TASK-005` preserved worker final output and synced parent task state.
- `TASK-006` added isolated worker flags.
- `TASK-008` added prompt override.
- `TASK-009` completed the successful live worker smoke.

## Handoff Policy

Before any remote action, a human should review:

- Source and tests under `src/` and `tests/`.
- User-facing docs under `README.md`, `docs/`, and `skills/gura-loop/`.
- Runtime evidence under `.gura-loop/` for audit only. `.gura-loop/` should
  remain uncommitted.
- `loopctl status --summary`, which gives the product-level completion view.
- `loopctl handoff`, which gives a Markdown completion and transfer report.
- `loopctl task repair-verifier`, which repairs misconfigured validation
  commands while preserving audit history.
- `loopctl doctor` / `loopctl preflight`, which catch local readiness problems
  before a long autonomous run.
- `loopctl task templates` / `loopctl task wizard`, which reduce prompt burden
  and standardize verifier defaults.

Committed shape:

- One initial implementation commit was used because this repository was
  bootstrapped from an empty/untracked state.
- If a more granular history is desired, split into runtime core, worker/event
  governance, GitHub/Actions import, budget/merge hardening, and docs/skill
  packaging.

## Not In Scope

- Auto-merge, auto-push, auto-deploy, or remote GitHub writes.
- Unbounded autonomous scope expansion. Autopilot is unattended only inside the
  task's declared paths, verifier commands, attempts, cycles, and human-gate
  policy.
- Credential handling or authentication setup.
- Multi-user server mode.
- Web dashboard.
- Production billing integration. USD estimates remain explicit-rate local
  evidence only.

## Operational Next Step

The next actions are optional: amend author metadata, push to a remote, or open
a PR, each only after explicit approval. Further work should be treated as
optional product expansion, not unfinished MVP hardening.
