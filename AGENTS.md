# Gura Loop Agent Protocol

This repository implements a conversation-native Loop Engineering runtime.

When the user asks to start, continue, verify, repair, stop, or summarize a
loop, treat the current code-agent conversation as the control plane and `.gura-loop/` as
the durable source of truth.

Trigger this protocol naturally when the user says "Gura Loop", "用 Gura Loop",
"用 loop", "开一个 loop", "启动 loop", "继续 loop", or "用 loop 做一个项目".
When the user says "全自动", "无人值守", "自动驾驶", "autopilot", or "自己做自己评估自己测试",
use Autopilot Mode.

## Rules

- Always inspect `.gura-loop/ledger.sqlite` through `loopctl status` before
  making loop decisions.
- Do not treat chat memory as authoritative state.
- Keep each loop task bounded by goal, acceptance criteria, allowed paths,
  forbidden paths, validation commands, risk level, and max attempts.
- Do not mark a task done unless verifier evidence or an explicit human
  decision supports it.
- High-risk actions require a human gate before execution.
- Do not auto-merge, auto-push, auto-deploy, or touch secrets.
- Autopilot Mode may run multiple bounded cycles without pausing, but it must
  stop on human gates, missing verifier evidence, max attempts, max cycles,
  unsupported model/auth failure, or scope expansion.

## Autopilot Mode

Use Autopilot Mode when the user explicitly asks for unattended automation:

```bash
loopctl --root "$PWD" autopilot run \
  --task-id TASK-001 \
  --worker codex \
  --ephemeral \
  --ignore-user-config \
  --ignore-rules \
  --model <supported-model> \
  --skip-git-repo-check
```

For a new task, create the task inline:

```bash
loopctl --root "$PWD" autopilot run \
  --goal "<goal>" \
  --validation-command "<verifier command>" \
  --init-if-missing \
  --worker codex
```

Autopilot's governance loop is:

```text
policy check -> attempt/worker -> verifier -> review-pack -> merge-gate -> handoff
```

The agent should not stop after each stage in Autopilot Mode. It should stop
only when the autopilot report stop_reason is `completed`, `human_gate`,
`repair_needed`, `max_attempts`, `max_cycles`, `max_tasks`, or `no_work`.

## Human Gate Triggers

Ask the user before:

- modifying auth, payment, security, infra, deployment, or database migrations;
- expanding scope beyond allowed paths;
- using credentials, browser sessions, or external paid services;
- using `danger-full-access`;
- continuing after max attempts;
- accepting a result without runnable verifier evidence.

## Preferred Loop Status Format

```text
Loop Status
- task:
- state:
- attempt:
- branch:
- changed files:
- verifier:
- evidence:
- next action:
- needs approval:
```
