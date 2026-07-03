from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .codex_events import NormalizedEvent, parse_jsonl
from .ledger import Ledger


@dataclass(frozen=True)
class UsageRates:
    input_usd_per_million: float | None = None
    cached_input_usd_per_million: float | None = None
    output_usd_per_million: float | None = None


TOKEN_FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
    "total_tokens",
)


def summarize_usage_events(events: list[NormalizedEvent]) -> dict[str, Any]:
    totals = {field: 0 for field in TOKEN_FIELDS}
    usage_event_count = 0
    for event in events:
        usage = _usage_payload(event.payload)
        if not usage:
            continue
        usage_event_count += 1
        normalized = _normalize_usage(usage)
        for field in TOKEN_FIELDS:
            totals[field] += normalized[field]

    if totals["total_tokens"] == 0:
        totals["total_tokens"] = totals["input_tokens"] + totals["output_tokens"]
    return {"usage_event_count": usage_event_count, **totals}


def import_usage_budget(
    ledger: Ledger,
    task_id: str,
    attempt_id: str | None = None,
    events_path: Path | None = None,
    rates: UsageRates | None = None,
    model: str | None = None,
    note: str = "",
    allow_duplicate: bool = False,
) -> dict[str, Any]:
    ledger.get_task(task_id)
    attempt = ledger.get_attempt(task_id, attempt_id) if attempt_id else ledger.latest_attempt(task_id)
    resolved_events_path = events_path or (Path(attempt["events_path"]) if attempt else None)
    if resolved_events_path is None:
        raise ValueError("Provide --events-path or run after an attempt exists.")

    events = parse_jsonl(resolved_events_path)
    usage = summarize_usage_events(events)
    event_digest = _file_digest(resolved_events_path)
    source_note = _note(
        events_path=resolved_events_path,
        model=model,
        note=note,
        rates=rates or UsageRates(),
        event_digest=event_digest,
    )
    resolved_attempt_id = attempt["id"] if attempt else attempt_id

    budget_events = []
    skipped_events = []
    for kind, amount, unit in _token_budget_items(usage):
        import_key = _import_key(kind, event_digest, model=model)
        event_note = _event_note(source_note, import_key)
        event = _existing_import_event(
            ledger,
            task_id=task_id,
            attempt_id=resolved_attempt_id,
            kind=kind,
            unit=unit,
            amount=float(amount),
            import_key=import_key,
            allow_duplicate=allow_duplicate,
        )
        if event is not None:
            skipped_events.append(event)
            continue
        budget_events.append(
            ledger.add_budget_event(
                task_id=task_id,
                attempt_id=resolved_attempt_id,
                kind=kind,
                amount=float(amount),
                unit=unit,
                note=event_note,
            )
        )

    estimate = estimate_usd(usage, rates or UsageRates())
    if estimate is not None:
        import_key = _import_key(
            "estimated_usd",
            event_digest,
            model=model,
            rates=rates or UsageRates(),
        )
        event_note = _event_note(source_note, import_key)
        event = _existing_import_event(
            ledger,
            task_id=task_id,
            attempt_id=resolved_attempt_id,
            kind="estimated_usd",
            unit="usd",
            amount=estimate,
            import_key=import_key,
            allow_duplicate=allow_duplicate,
        )
        if event is not None:
            skipped_events.append(event)
        else:
            budget_events.append(
                ledger.add_budget_event(
                    task_id=task_id,
                    attempt_id=resolved_attempt_id,
                    kind="estimated_usd",
                    amount=estimate,
                    unit="usd",
                    note=event_note,
                )
            )

    return {
        "task_id": task_id,
        "attempt_id": resolved_attempt_id,
        "events_path": str(resolved_events_path),
        "events_sha256": event_digest,
        "usage": usage,
        "estimated_usd": estimate,
        "budget_events": budget_events,
        "skipped_budget_events": skipped_events,
        "allow_duplicate": allow_duplicate,
    }


def estimate_usd(usage: dict[str, Any], rates: UsageRates) -> float | None:
    if rates.input_usd_per_million is None and rates.output_usd_per_million is None:
        return None
    cached_tokens = int(usage.get("cached_input_tokens", 0))
    input_tokens = int(usage.get("input_tokens", 0))
    non_cached_input = max(input_tokens - cached_tokens, 0)
    cached_rate = (
        rates.cached_input_usd_per_million
        if rates.cached_input_usd_per_million is not None
        else rates.input_usd_per_million
    )

    total = 0.0
    if rates.input_usd_per_million is not None:
        total += non_cached_input * rates.input_usd_per_million / 1_000_000
    if cached_rate is not None:
        total += cached_tokens * cached_rate / 1_000_000
    if rates.output_usd_per_million is not None:
        total += int(usage.get("output_tokens", 0)) * rates.output_usd_per_million / 1_000_000
    return round(total, 8)


def _usage_payload(payload: dict[str, Any]) -> dict[str, Any] | None:
    for value in (
        payload.get("usage"),
        _nested(payload, "data", "usage"),
        _nested(payload, "payload", "usage"),
        _nested(payload, "msg", "usage"),
        _nested(payload, "message", "usage"),
    ):
        if isinstance(value, dict):
            return value
    return None


def _nested(payload: dict[str, Any], outer: str, inner: str) -> Any:
    value = payload.get(outer)
    if isinstance(value, dict):
        return value.get(inner)
    return None


def _normalize_usage(usage: dict[str, Any]) -> dict[str, int]:
    input_tokens = _int(usage, "input_tokens", "prompt_tokens")
    output_tokens = _int(usage, "output_tokens", "completion_tokens")
    cached_input_tokens = _int(usage, "cached_input_tokens", "cached_prompt_tokens")
    reasoning_output_tokens = _int(usage, "reasoning_output_tokens")
    total_tokens = _int(usage, "total_tokens")
    if total_tokens == 0:
        total_tokens = input_tokens + output_tokens
    return {
        "input_tokens": input_tokens,
        "cached_input_tokens": cached_input_tokens,
        "output_tokens": output_tokens,
        "reasoning_output_tokens": reasoning_output_tokens,
        "total_tokens": total_tokens,
    }


def _int(usage: dict[str, Any], *keys: str) -> int:
    for key in keys:
        value = usage.get(key)
        if isinstance(value, bool):
            continue
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str) and value.isdigit():
            return int(value)
    return 0


def _token_budget_items(usage: dict[str, Any]) -> list[tuple[str, int, str]]:
    items = [
        ("usage_input_tokens", int(usage["input_tokens"]), "input_tokens"),
        ("usage_cached_input_tokens", int(usage["cached_input_tokens"]), "cached_input_tokens"),
        ("usage_output_tokens", int(usage["output_tokens"]), "output_tokens"),
        ("usage_reasoning_output_tokens", int(usage["reasoning_output_tokens"]), "reasoning_output_tokens"),
        ("usage_total_tokens", int(usage["total_tokens"]), "tokens"),
    ]
    return [(kind, amount, unit) for kind, amount, unit in items if amount > 0]


def _note(
    events_path: Path,
    model: str | None,
    note: str,
    rates: UsageRates,
    event_digest: str,
) -> str:
    parts = [f"usage from {events_path}", f"events_sha256={event_digest}"]
    if model:
        parts.append(f"model={model}")
    if rates.input_usd_per_million is not None:
        parts.append(f"input_usd_per_million={rates.input_usd_per_million}")
    if rates.cached_input_usd_per_million is not None:
        parts.append(f"cached_input_usd_per_million={rates.cached_input_usd_per_million}")
    if rates.output_usd_per_million is not None:
        parts.append(f"output_usd_per_million={rates.output_usd_per_million}")
    if note:
        parts.append(note)
    return "; ".join(parts)


def _event_note(source_note: str, import_key: str) -> str:
    return f"usage_import_key={import_key}; {source_note}"


def _import_key(
    kind: str,
    event_digest: str,
    model: str | None = None,
    rates: UsageRates | None = None,
) -> str:
    payload: dict[str, Any] = {
        "version": 1,
        "kind": kind,
        "events_sha256": event_digest,
        "model": model,
    }
    if rates is not None:
        payload["rates"] = {
            "input_usd_per_million": rates.input_usd_per_million,
            "cached_input_usd_per_million": rates.cached_input_usd_per_million,
            "output_usd_per_million": rates.output_usd_per_million,
        }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def _existing_import_event(
    ledger: Ledger,
    task_id: str,
    attempt_id: str | None,
    kind: str,
    unit: str,
    amount: float,
    import_key: str,
    allow_duplicate: bool,
) -> dict[str, Any] | None:
    if allow_duplicate:
        return None

    matches = []
    marker = f"usage_import_key={import_key}"
    for event in ledger.list_budget_events(task_id):
        if event.get("attempt_id") != attempt_id:
            continue
        if event.get("kind") != kind or event.get("unit") != unit:
            continue
        if marker in event.get("note", ""):
            matches.append(event)

    conflicts = [event for event in matches if float(event["amount"]) != amount]
    if conflicts:
        ids = ", ".join(event["id"] for event in conflicts)
        raise ValueError(
            f"Conflicting budget import evidence exists for {kind} ({ids}). "
            "Use --allow-duplicate only when intentionally preserving an audit duplicate."
        )
    return matches[0] if matches else None


def _file_digest(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()
