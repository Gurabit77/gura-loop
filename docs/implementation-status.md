# Implementation Status

Updated: 2026-06-22

Gura Loop currently implements the local conversation-native runtime
needed for a no-frontend Loop Engineering workflow.

## Implemented

- `loopctl init`
- `loopctl status`
- `loopctl status --summary`
- `loopctl handoff`
- `loopctl autopilot run`
- `loopctl task create`
- `loopctl task update`
- `loopctl task repair-verifier`
- `loopctl task templates`
- `loopctl task wizard`
- `loopctl task import-github-issue`
- `loopctl task import-github-pr-feedback`
- `loopctl task import-gh-pr-feedback`
- `loopctl task import-github-actions-log`
- `loopctl task import-gh-actions-run`
- `loopctl attempt start`
- `loopctl attempt finish`
- `loopctl attempt run-codex`
- `loopctl verify`
- `loopctl review-pack`
- `loopctl context build`
- `loopctl policy check`
- `loopctl config show`
- `loopctl config validate`
- `loopctl doctor`
- `loopctl preflight`
- `loopctl e2e matrix`
- `loopctl events parse`
- `loopctl events verify`
- `loopctl budget`
- `loopctl budget import-usage`
- `loopctl baseline`
- `loopctl merge-gate`
- `loopctl skill install`
- SQLite ledger
- Append-only receipts
- Attempt artifacts
- Gura Loop naming, `.gura-loop/` runtime directory, and legacy runtime compatibility
- Global `loopctl`, `gura-loop`, and `guraloop` command entrypoints
- Cross-agent bridge instructions for Codex, Claude Code, Mimo Code, and Hermes
- Cross-agent e2e readiness matrix for Codex, Claude Code, Mimo, Mimo Code,
  and Hermes
- Cross-agent manual live-trigger evidence notes in
  `docs/cross-agent-e2e-matrix.md`
- Doctor/preflight checks for local command, Python, git, runtime, config,
  Codex skill, and bridge readiness
- Structured runtime config schema for worker/model, budget, attempts, cycles,
  human gates, path policy, and default verifiers
- Codex worker dry-run artifact recording
- Live Codex worker session/event capture
- First-class worker event verification with ledger evidence
- Ephemeral Codex worker command support
- Isolated worker command support through `--ignore-user-config` and `--ignore-rules`
- Prompt override support through `--prompt-text` and `--prompt-file`
- Codex JSONL parser
- Failure classifier
- Unsupported worker model classification
- Typed verifier failure classification and repair actions
- Risk policy and human gate decision helper
- GitHub issue JSON import
- GitHub PR/CI feedback import from JSON or `gh`
- GitHub Actions log ingestion and repair planning
- Context pack generation
- Worktree creation helper
- GitHub CLI issue import
- Budget event tracking
- Usage-derived token budget import with optional explicit USD rates
- Idempotent usage budget import with explicit duplicate audit bypass
- Merge gate checks
- Fresh-repo baseline snapshots for merge gate
- Attempt-scoped change ownership for dirty roots and worker worktrees
- Public GitHub PR import smoke evidence
- Release readiness handoff document
- Read-only project handoff report command
- Repo-local Codex Skill package
- Global Skill installation helper
- Attempt final preservation when classifier summaries are added
- Parent task state synchronization when attempts finish
- Product-level status summary for completion/handoff clarity
- Auditable task verifier repair/update for correcting misconfigured validation commands
- Context-aware sensitive path policy for test-file topic names
- Bounded unattended Autopilot Mode, which loops through policy, attempt or
  worker execution, verifier, review-pack, merge-gate, and handoff until a
  governed stop condition is reached
- Built-in task templates and wizard for bugfix, refactor, tests, docs,
  governance, and dogfood loops

## Verified

```bash
PYTHONPATH=src python3 -m unittest discover -s tests
```

Current result:

```text
Ran 48 tests
OK
```

## Public Release State

The public release keeps the product implementation, tests, docs, and
repo-local skill package, but excludes the private `.gura-loop/` runtime ledger,
attempt artifacts, worker sessions, review packs, generated caches, and old git
history.

The included source covers the full MVP hardening path: runtime initialization,
task and attempt ledgers, verifier evidence, review packs, merge gates, GitHub
feedback import, budget evidence, worker event parsing, doctor/preflight checks,
task templates, and bounded unattended Autopilot Mode.

The 2026-06-22 Gura Loop rename generalizes the product beyond Codex: the
public brand is now Gura Loop, the Python package is `gura_loop`, the runtime
directory is `.gura-loop/`, and Codex-specific behavior is treated as one
optional worker adapter rather than the project identity.

## Handoff State

The local MVP hardening path is complete and locally committed as
local commits. Remaining work is optional human governance, not runtime
implementation:

- Review source, tests, docs, and Skill package.
- Keep `.gura-loop/` uncommitted; use it as local audit evidence.
- Use `loopctl status --summary` for the product-level completion view.
- Use `loopctl handoff` for a Markdown completion and transfer report.
- Amend author metadata or push only after explicit approval.
- Treat remote writes, deployments, auth flows, dashboards, and multi-user mode
  as optional future product expansion.
