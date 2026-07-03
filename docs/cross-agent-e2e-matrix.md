# Cross-Agent E2E Matrix

Updated: 2026-06-22

This matrix separates static readiness from live natural-language trigger
evidence.

Static readiness means the command exists and the local bridge instruction file
contains Gura Loop trigger text. Live trigger evidence means the agent was
actually invoked from a clean temporary repo and created or used `.gura-loop/`
through natural language.

## Static Matrix Command

```bash
loopctl --root . e2e matrix
```

The command checks:

- `codex` command and Codex skill bridge.
- `claude` command and Claude Code global instruction bridge.
- `mimo` command and Mimo global instruction bridge.
- `mimo-code` command and Mimo Code bridge.
- `hermes` command and Hermes bridge.

Each row includes:

- `static_status`: command and bridge readiness.
- `live_status`: live trigger evidence status. The built-in command reports
  `not_recorded` unless a future smoke recorder writes durable evidence.
- `notes`: model/provider or bridge details.

## Last Manual Live Trigger Evidence

| Agent | Natural trigger | Last result | Interpretation |
|---|---|---|---|
| Claude Code CLI | `用 Gura Loop 为当前项目开一个 loop` | Passed | The agent called Gura Loop and created `.gura-loop/ledger.sqlite` in an isolated temp repo. |
| Mimo CLI | `用 Gura Loop 为当前项目开一个 loop` | Passed | The agent recognized the `gura-loop` skill and initialized the runtime. |
| Mimo Code CLI | `用 Gura Loop 为当前项目开一个 loop` | Passed with verifier attention | The agent created a task/attempt and reached the verifier quality gate; the missing verifier was correctly treated as attention, not silent success. |
| Hermes CLI | `用 Gura Loop 为当前项目开一个 loop` | Blocked before tool execution | Bridge instructions were installed, but live execution previously stopped at provider/model availability before Gura Loop could be invoked. |

## Product Interpretation

The current local integration target is met for Codex, Claude Code, Mimo, and
Mimo Code: natural-language usage can route into Gura Loop. Hermes should be
treated as bridge-ready but live-trigger-unverified until its provider/model
configuration is repaired and a fresh smoke run reaches `loopctl`.
