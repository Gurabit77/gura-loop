from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable


@dataclass(frozen=True)
class NormalizedEvent:
    kind: str
    summary: str
    payload: dict[str, Any]


def parse_jsonl(path: Path) -> list[NormalizedEvent]:
    if not path.exists():
        return []
    return parse_lines(path.read_text(encoding="utf-8").splitlines())


def parse_lines(lines: Iterable[str]) -> list[NormalizedEvent]:
    events: list[NormalizedEvent] = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            events.append(
                NormalizedEvent("raw_text", line[:200], {"line": line})
            )
            continue
        events.append(normalize_event(payload))
    return events


def normalize_event(payload: dict[str, Any]) -> NormalizedEvent:
    event_type = _event_type(payload)
    data = _event_data(payload)

    if event_type in {"thread.started", "session.started", "session_configured"}:
        session_id = _first(data, "session_id", "sessionId", "id", "thread_id")
        return NormalizedEvent(
            "session_started",
            f"session {session_id or 'started'}",
            payload,
        )

    if event_type in {"agent_message", "message", "assistant_message"}:
        text = _first(data, "text", "message", "content") or _message_text(data)
        return NormalizedEvent("agent_message", _compact(str(text)), payload)

    if event_type in {"command_execution", "exec_command", "tool_call"}:
        command = _first(data, "command", "cmd", "shell_command", "args")
        status = _first(data, "status", "state", "result")
        return NormalizedEvent(
            "command_execution",
            _compact(f"{command or 'command'} {status or ''}"),
            payload,
        )

    if event_type in {"turn.completed", "turn_complete", "response.completed"}:
        return NormalizedEvent("turn_completed", "turn completed", payload)

    if "error" in event_type or event_type in {"failed", "run_error"}:
        error = _first(data, "error", "message", "detail") or payload.get("error")
        return NormalizedEvent("error", _compact(str(error)), payload)

    return NormalizedEvent("codex_event", event_type, payload)


def extract_session_id(events: Iterable[NormalizedEvent]) -> str | None:
    for event in events:
        data = _event_data(event.payload)
        session_id = _first(data, "session_id", "sessionId", "id", "thread_id")
        if event.kind == "session_started" and session_id:
            return str(session_id)
    return None


def summarize_events(events: Iterable[NormalizedEvent]) -> dict[str, Any]:
    counts: dict[str, int] = {}
    last_error: str | None = None
    session_id: str | None = None
    for event in events:
        counts[event.kind] = counts.get(event.kind, 0) + 1
        if event.kind == "error":
            last_error = event.summary
        if event.kind == "session_started" and session_id is None:
            session_id = extract_session_id([event])
    return {"counts": counts, "last_error": last_error, "session_id": session_id}


def _event_type(payload: dict[str, Any]) -> str:
    for key in ("type", "event", "name"):
        value = payload.get(key)
        if isinstance(value, str):
            return value
    msg = payload.get("msg")
    if isinstance(msg, dict):
        value = msg.get("type")
        if isinstance(value, str):
            return value
    return "unknown"


def _event_data(payload: dict[str, Any]) -> dict[str, Any]:
    for key in ("data", "payload", "msg", "message"):
        value = payload.get(key)
        if isinstance(value, dict):
            return value
    return payload


def _first(data: dict[str, Any], *keys: str) -> Any:
    for key in keys:
        value = data.get(key)
        if value is not None:
            return value
    return None


def _message_text(data: dict[str, Any]) -> str:
    content = data.get("content")
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict) and item.get("text"):
                parts.append(str(item["text"]))
            elif isinstance(item, str):
                parts.append(item)
        return "\n".join(parts)
    if isinstance(content, str):
        return content
    return ""


def _compact(value: str, limit: int = 200) -> str:
    value = " ".join(value.split())
    if len(value) <= limit:
        return value
    return value[: limit - 1] + "…"

