# Gura Loop Agent Bridge

Use this text in any local code agent's global instructions, project memory, or
profile rules when the agent can run shell commands.

## Natural Trigger

When the user says any of the following, use Gura Loop:

- `用 Gura Loop 为当前项目开一个 loop`
- `用 Gura Loop`
- `用 loop`
- `开一个 loop`
- `启动 loop`
- `继续 loop`
- `用 loop 做一个项目`
- `start a loop`
- `continue the loop`

When the user says `全自动`, `无人值守`, `自动驾驶`, `autopilot`,
`自己做自己评估自己测试`, or `不要每个阶段停下来`, use Autopilot Mode.

## Command Entry

Prefer the global command:

```bash
loopctl --root "$PWD" status --summary
```

Fallback when the global command is unavailable:

```bash
PYTHONPATH="/path/to/gura-loop/src" \
python3 -m gura_loop.cli --root "$PWD" status --summary
```

## Required Workflow

1. Treat `.gura-loop/` as the durable source of truth.
2. Run `loopctl --root "$PWD" status --summary` before making loop decisions.
3. If no loop runtime exists, initialize it with `loopctl --root "$PWD" init`.
4. If the user gives a new task, create or continue a bounded task with a verifier command when possible.
5. Start an attempt before editing project files.
6. Make the smallest useful change.
7. Run verifier evidence with `loopctl verify`.
8. Generate `review-pack`, then run `merge-gate`.
9. End with `handoff` or a concise Loop Status block.

## Autopilot Workflow

When Autopilot Mode is requested, use:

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

For a new task, include `--goal`, at least one `--validation-command`, and
`--init-if-missing`. Do not stop after each stage; stop only when the autopilot
report stop_reason is `completed`, `human_gate`, `repair_needed`,
`max_attempts`, `max_cycles`, `max_tasks`, or `no_work`.

## Safety Rules

- Do not treat chat memory as authoritative state.
- Do not mark done without verifier evidence or explicit human approval.
- Do not auto-push, auto-merge, auto-deploy, or touch secrets.
- Ask the user before auth, payment, security, infra, deploy, migration, credentials, browser sessions, external paid services, or scope expansion.
- Use only one writing agent per repo at a time unless the user explicitly coordinates multiple workers.
- Autopilot can self-continue and self-evaluate only inside the user's stated
  scope and verifier commands.

## Loop Status Block

```text
Loop Status
- task:
- state:
- attempt:
- branch:
- verifier:
- evidence:
- merge gate:
- next action:
- needs approval:
```
