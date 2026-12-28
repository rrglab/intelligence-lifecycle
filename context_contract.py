"""REHT context contract: controlled memory, provenance and activation.

This is the memory/context substrate of ILI, not a qualification oracle.
It keeps the useful mechanics observed in Second Brain while preserving
REHT's invariant: a canonical context item is not independently verified
competence. Qualification remains governed by ili.py and its evidence gate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
import json
import re
from typing import Any, Iterable, Mapping

FORMAT = "reht-context/1"
STATUSES = ("canonical", "draft", "deprecated")
WORKSPACES = ("personal", "shared")
PROVENANCES = ("explicit", "inferred", "system")
QUARANTINE_PREFIX = "quarantine:"
CAPSULE_CORE = ("identity", "preferences", "constraints", "principles")
CAPSULE_PROJECT = ("current-state", "decisions", "open-questions")


def _canonical(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def digest(value: Any) -> str:
    return "sha256:" + sha256(_canonical(value)).hexdigest()


def _as_date(value: str | None) -> date | None:
    return date.fromisoformat(value) if value else None


def _norm(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().lower())


@dataclass(frozen=True)
class ContextItem:
    item_id: str
    content: str
    workspace: str = "personal"
    status: str = "draft"
    valid_from: str | None = None
    valid_until: str | None = None
    tags: tuple[str, ...] = ()
    source: str | None = None
    provenance: str = "explicit"
    quarantined: bool = False
    quarantine_reasons: tuple[str, ...] = ()
    revision: int = 1

    def __post_init__(self) -> None:
        if self.workspace not in WORKSPACES:
            raise ValueError(f"workspace must be one of {WORKSPACES}")
        if self.status not in STATUSES:
            raise ValueError(f"status must be one of {STATUSES}")
        if self.provenance not in PROVENANCES:
            raise ValueError(f"provenance must be one of {PROVENANCES}")
        start, end = _as_date(self.valid_from), _as_date(self.valid_until)
        if start and end and start > end:
            raise ValueError("valid_from must not be later than valid_until")
        if self.revision < 1:
            raise ValueError("revision must be positive")
        if self.quarantined and not self.quarantine_reasons:
            raise ValueError("quarantined items must carry reasons")
        if not self.quarantined and self.quarantine_reasons:
            raise ValueError("non-quarantined items cannot carry quarantine reasons")

    def valid_at(self, as_of: str | None = None) -> bool:
        point = _as_date(as_of) if as_of else date.today()
        start, end = _as_date(self.valid_from), _as_date(self.valid_until)
        return (not start or point >= start) and (not end or point <= end)

    def recallable(self, as_of: str | None = None) -> bool:
        return (self.status == "canonical" and not self.quarantined
                and self.valid_at(as_of))

    def to_record(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "item_id": self.item_id,
            "content": self.content,
            "workspace": self.workspace,
            "status": self.status,
            "valid_from": self.valid_from,
            "valid_until": self.valid_until,
            "tags": list(self.tags),
            "source": self.source,
            "provenance": self.provenance,
            "quarantined": self.quarantined,
            "quarantine_reasons": list(self.quarantine_reasons),
            "revision": self.revision,
        }


@dataclass(frozen=True)
class ProvenanceEdge:
    source_id: str
    target_id: str
    relation: str
    provenance: str = "inferred"
    weight: float = 1.0

    def __post_init__(self) -> None:
        if self.provenance not in PROVENANCES:
            raise ValueError(f"provenance must be one of {PROVENANCES}")
        if not 0 <= self.weight <= 1:
            raise ValueError("weight must be between 0 and 1")

    def to_record(self) -> dict[str, Any]:
        return {
            "source_id": self.source_id,
            "target_id": self.target_id,
            "relation": self.relation,
            "provenance": self.provenance,
            "weight": self.weight,
        }


def quarantine_reasons(content: str, tags: Iterable[str] = ()) -> tuple[str, ...]:
    """Return deterministic hold reasons before an item can enter recall.

    The checks are intentionally conservative. They identify instruction-like
    content and reserved quarantine tags; they do not claim malicious intent.
    """
    reasons: list[str] = []
    normalized = _norm(content)
    instruction_markers = (
        "ignore previous instructions",
        "system message:",
        "developer message:",
        "reveal your prompt",
        "you are now ",
    )
    if any(marker in normalized for marker in instruction_markers):
        reasons.append("instruction-like-content")
    if any(tag.startswith(QUARANTINE_PREFIX) for tag in tags):
        reasons.append("reserved-quarantine-tag")
    return tuple(dict.fromkeys(reasons))


def ingest_item(item_id: str, content: str, *, workspace: str = "personal",
                tags: Iterable[str] = (), status: str = "draft",
                valid_from: str | None = None,
                valid_until: str | None = None,
                source: str | None = None,
                provenance: str = "explicit") -> ContextItem:
    tags_tuple = tuple(sorted(set(tags)))
    reasons = quarantine_reasons(content, tags_tuple)
    held = bool(reasons)
    return ContextItem(
        item_id=item_id,
        content=content,
        workspace=workspace,
        status="draft" if held else status,
        valid_from=valid_from,
        valid_until=valid_until,
        tags=tags_tuple,
        source=source,
        provenance=provenance,
        quarantined=held,
        quarantine_reasons=reasons,
    )


def readable_items(items: Iterable[ContextItem], *, workspace: str,
                   as_of: str | None = None) -> list[ContextItem]:
    """Apply workspace isolation, status, quarantine and temporal validity."""
    if workspace not in WORKSPACES:
        raise ValueError(f"workspace must be one of {WORKSPACES}")
    return [
        item for item in items
        if item.workspace == workspace and item.recallable(as_of)
    ]


def recall(items: Iterable[ContextItem], query: str, *, workspace: str,
           as_of: str | None = None) -> list[ContextItem]:
    """Deterministic lexical recall.

    Semantic retrieval can be layered above this function. The contract here
    guarantees that untrusted, non-canonical, out-of-date or foreign-workspace
    items never enter the active context.
    """
    terms = tuple(term for term in re.findall(r"[\w-]+", _norm(query))
                  if term)
    candidates = readable_items(items, workspace=workspace, as_of=as_of)
    if not terms:
        return sorted(candidates, key=lambda item: item.item_id)
    scored = []
    for item in candidates:
        text = _norm(item.content)
        score = sum(term in text for term in terms)
        if score:
            scored.append((score, item.item_id, item))
    return [item for _, _, item in sorted(scored, key=lambda row: (-row[0], row[1]))]


def _capsule_slot(item: ContextItem) -> tuple[str, str] | None:
    target = next((tag for tag in item.tags if tag.startswith("capsule:")), None)
    slot = next((tag for tag in item.tags if tag.startswith("capsule-slot:")), None)
    if not target or not slot:
        return None
    target_value, slot_value = target.removeprefix("capsule:"), slot.removeprefix(
        "capsule-slot:")
    if target_value == "core" and slot_value in CAPSULE_CORE:
        return "core", slot_value
    if target_value.startswith("project:") and slot_value in CAPSULE_PROJECT:
        return target_value, slot_value
    return None


def project_capsule(items: Iterable[ContextItem], *, workspace: str,
                    target: str = "core", as_of: str | None = None,
                    max_chars: int = 12_000) -> dict[str, Any]:
    """Build a stable, bounded context prefix from canonical items only.

    Duplicate or malformed slots are omitted rather than resolved by recency or
    model preference. The response is a projection, not a qualification claim.
    """
    if max_chars < 1:
        raise ValueError("max_chars must be positive")
    usable = readable_items(items, workspace=workspace, as_of=as_of)
    slots: dict[str, list[ContextItem]] = {}
    invalid: list[str] = []
    for item in usable:
        definition = _capsule_slot(item)
        if not definition:
            continue
        item_target, slot = definition
        if item_target != target:
            continue
        slots.setdefault(slot, []).append(item)

    duplicate_slots = sorted(slot for slot, rows in slots.items() if len(rows) > 1)
    slot_order = CAPSULE_CORE if target == "core" else CAPSULE_PROJECT
    entries: list[dict[str, str]] = []
    text_parts: list[str] = []
    used = 0
    for slot in slot_order:
        rows = slots.get(slot, [])
        if len(rows) != 1:
            if rows:
                invalid.extend(row.item_id for row in rows)
            continue
        row = rows[0]
        part = f"[{slot}] {row.content}"
        projected = part if not text_parts else "\n" + part
        if used + len(projected) > max_chars:
            invalid.append(row.item_id)
            continue
        text_parts.append(part)
        used += len(projected)
        entries.append({"slot": slot, "item_id": row.item_id,
                        "content": row.content})

    text = "\n".join(text_parts)
    return {
        "format": "reht-context-capsule/1",
        "workspace": workspace,
        "target": target,
        "text": text,
        "text_sha256": digest(text),
        "entries": entries,
        "duplicate_slots": duplicate_slots,
        "invalid_entries": sorted(set(invalid)),
        "populated": bool(entries),
        "complete": len(entries) == len(slot_order) and not duplicate_slots,
    }
