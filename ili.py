"""Intelligence Lifecycle Intelligence (ILI) instrument.

A qualified intelligence delivery is the whole delivery, not the model
weights alone: model, harness, system instructions, tools, context
processing, memory, accumulated competence, economics and
requalification cost. This module implements:

  * the versioned delivery record (ili-delivery/1), one block per
    mandatory dimension, each block carrying a value, the source of the
    value (self-controlled, provider-declared or observed-only) and the
    date it was qualified;
  * the delivery fingerprint: one SHA-256 over the block digests. Any
    change in any dimension produces a new fingerprint, and a delivery
    whose fingerprint differs from the qualified fingerprint is
    NOT QUALIFIED until requalified;
  * the three change classes the standard cares about, each with its
    own record form: declared change, detected change, suspected
    silent change;
  * the requalification hook: a record-producing function that emits a
    requalification task and books the requalification cost in
    Intelligence Accounting terms (Consumed; no value booked).

Record-producing only. No service, no timers, no network.
"""

import hashlib
import json

FORMAT = "ili-delivery/1"
TASK_FORMAT = "ili-requalification-task/1"
EVENT_FORMAT = "ili-change-event/1"

DIMENSIONS = [
    "model",
    "harness",
    "system_instructions",
    "tools",
    "context_processing",
    "memory",
    "accumulated_competence",
    "economics",
    "requalification",
]

SOURCES = ("self-controlled", "provider-declared", "observed-only")


def canonical(obj):
    """Canonical JSON bytes: the one serialisation every digest uses."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def sha256_hex(data):
    if isinstance(data, str):
        data = data.encode("utf-8")
    return hashlib.sha256(data).hexdigest()


def digest_of(obj):
    return sha256_hex(canonical(obj))


# ---------------------------------------------------------------- record

def make_block(value, source, qualified_at):
    if source not in SOURCES:
        raise ValueError(f"source must be one of {SOURCES}, got {source!r}")
    return {"value": value, "source": source, "qualified_at": qualified_at}


def block_digest(dimension, block):
    """Digest of one dimension block's value (not of its metadata:
    re-dating a block does not change what the delivery is)."""
    return digest_of({"dimension": dimension, "value": block["value"]})


def build_record(delivery_id, blocks):
    """blocks: {dimension: make_block(...)} for exactly the nine
    mandatory dimensions. Returns the record with block digests and
    fingerprint filled in."""
    missing = [d for d in DIMENSIONS if d not in blocks]
    extra = [d for d in blocks if d not in DIMENSIONS]
    if missing or extra:
        raise ValueError(f"record must carry exactly the nine dimensions; "
                         f"missing={missing} extra={extra}")
    record = {"format": FORMAT, "delivery_id": delivery_id, "dimensions": {}}
    for dim in DIMENSIONS:
        b = blocks[dim]
        record["dimensions"][dim] = {
            "value": b["value"], "source": b["source"],
            "qualified_at": b["qualified_at"],
            "digest": block_digest(dim, b),
        }
    record["fingerprint"] = fingerprint(record)
    return record


def fingerprint(record):
    """One digest over the delivery: format, delivery id and the nine
    block digests. Any change in any dimension block's value changes
    the fingerprint; an unchanged record reproduces it exactly."""
    core = {
        "format": record["format"],
        "delivery_id": record["delivery_id"],
        "block_digests": {
            dim: block_digest(dim, record["dimensions"][dim])
            for dim in DIMENSIONS
        },
    }
    return "sha256:" + digest_of(core)


def qualification_status(record, qualified_fingerprint):
    """The change rule, as a verdict: a delivery is QUALIFIED only
    under the exact fingerprint it was qualified with."""
    fp = fingerprint(record)
    if fp == qualified_fingerprint:
        return {"status": "QUALIFIED", "fingerprint": fp}
    return {"status": "NOT QUALIFIED",
            "fingerprint": fp,
            "qualified_fingerprint": qualified_fingerprint,
            "reason": "fingerprint differs from the qualified fingerprint; "
                      "requalification required"}


# ---------------------------------------------------------- change events

def _event(cls, delivery_id, recorded_at, **fields):
    ev = {"format": EVENT_FORMAT, "class": cls,
          "delivery_id": delivery_id, "recorded_at": recorded_at}
    ev.update(fields)
    return ev


def apply_declared_change(record, updates, announced_by, announcement_ref,
                          recorded_at):
    """A change we or the provider announce. updates: {dimension:
    make_block(...)}. Returns (new_record, declared-change event).
    The new record carries a new fingerprint; against the old
    qualified fingerprint it is NOT QUALIFIED until requalified."""
    blocks = {}
    for dim in DIMENSIONS:
        if dim in updates:
            blocks[dim] = updates[dim]
        else:
            b = record["dimensions"][dim]
            blocks[dim] = make_block(b["value"], b["source"], b["qualified_at"])
    new_record = build_record(record["delivery_id"], blocks)
    ev = _event("declared_change", record["delivery_id"], recorded_at,
                announced_by=announced_by,
                announcement_ref=announcement_ref,
                dimensions_changed=sorted(updates),
                old_fingerprint=record["fingerprint"],
                new_fingerprint=new_record["fingerprint"])
    return new_record, ev


def detect_changes(qualified_record, remeasured_record, recorded_at):
    """A change in a digest we control: compare a re-measured record
    against the qualified one. Returns a detected-change event naming
    exactly the dimensions whose block digests moved, or None."""
    moved = [dim for dim in DIMENSIONS
             if block_digest(dim, qualified_record["dimensions"][dim])
             != block_digest(dim, remeasured_record["dimensions"][dim])]
    if not moved:
        return None
    return _event("detected_change", qualified_record["delivery_id"],
                  recorded_at,
                  dimensions_changed=moved,
                  old_fingerprint=qualified_record["fingerprint"],
                  new_fingerprint=fingerprint(remeasured_record))


def suspected_silent_change_event(record, probe_report, recorded_at):
    """Behavioural probes diverged and no declared or detected change
    explains it: the suspected-silent-change record form. probe_report
    is the dict produced by probes.score_against_baseline."""
    return _event("suspected_silent_change", record["delivery_id"],
                  recorded_at,
                  material=bool(probe_report["material"]),
                  diverged_probes=probe_report["diverged_probes"],
                  probe_rule=probe_report["rule"],
                  baseline_fingerprint=record["fingerprint"])


# ------------------------------------------------- requalification hook

def emit_requalification_task(record, change_event, battery_ref,
                              recorded_at):
    """Produce the requalification task record for a delivery whose
    fingerprint changed or whose probes diverged materially, and book
    the requalification cost in Intelligence Accounting terms:
    Consumed intelligence, no value booked. Produces a record only;
    nothing is scheduled or sent."""
    req = record["dimensions"]["requalification"]["value"]
    cost = req.get("requalification_cost", {})
    if "requalification_cost_lines" in req:
        cost_lines = req["requalification_cost_lines"]
    elif cost:
        cost_lines = make_cost_lines(
            cost.get("wall_seconds", NOT_MEASURED),
            cost.get("tokens", NOT_MEASURED),
            cost.get("local_compute_seconds", NOT_MEASURED),
            cost.get("cash_usd", NOT_MEASURED))
    else:
        cost_lines = make_cost_lines(NOT_MEASURED, NOT_MEASURED,
                                     NOT_MEASURED, NOT_MEASURED)
    if change_event["class"] == "suspected_silent_change":
        changed = ["(unattributed: behavioural divergence, no dimension "
                   "digest moved)"]
        trigger = ("suspected silent change; material probe divergence "
                   f"on {change_event['diverged_probes']}")
    else:
        changed = change_event["dimensions_changed"]
        trigger = (f"{change_event['class']} on {changed}; fingerprint "
                   f"{change_event.get('old_fingerprint')} -> "
                   f"{change_event.get('new_fingerprint')}")
    return {
        "format": TASK_FORMAT,
        "delivery_id": record["delivery_id"],
        "recorded_at": recorded_at,
        "trigger": trigger,
        "changed_dimensions": changed,
        "battery_to_rerun": battery_ref,
        "ia_booking": {
            "account": "Consumed",
            "item": f"requalification of delivery {record['delivery_id']}",
            "cost_basis": cost,
            "cost_lines": cost_lines,
            "reference_fingerprint": record["fingerprint"],
            "value_booked": 0,
            "note": "Requalification is consumed intelligence. It "
                    "restores a qualification; it produces no new "
                    "value and none is booked.",
        },
    }


# ------------------------------------------- qualification evidence (gap 1)
# A fingerprint can no longer qualify itself. A record enters QUALIFIED
# only with an attached, independent qualification evidence object: the
# battery run that qualified it, produced by someone other than the
# delivery record itself, and bound to the record's exact fingerprint.

EVIDENCE_FORMAT = "ili-qualification-evidence/1"
QUALIFICATION_FORMAT = "ili-qualification/1"


class QualificationRefused(Exception):
    """Raised when a record may not enter QUALIFIED state."""


def make_qualification_evidence(battery_id, case_set_id, per_class_results,
                                date, fingerprint_value, producer):
    """Build the evidence object. per_class_results: {class: {"passed":
    int, "total": int, "gate": float}} as the battery itself reported."""
    if not isinstance(per_class_results, dict) or not per_class_results:
        raise ValueError("per_class_results must be a non-empty mapping")
    for cls, r in per_class_results.items():
        for k in ("passed", "total", "gate"):
            if k not in r:
                raise ValueError(f"per-class result {cls!r} lacks {k!r}")
    return {
        "format": EVIDENCE_FORMAT,
        "battery_id": battery_id,
        "case_set_id": case_set_id,
        "per_class_results": per_class_results,
        "date": date,
        "fingerprint": fingerprint_value,
        "producer": producer,
    }


def evidence_digest(evidence):
    return digest_of(evidence)


def qualify_record(record, evidence):
    """The only gate into QUALIFIED. Refuses (QualificationRefused) when
    the evidence was produced against a different fingerprint, when the
    evidence is self-issued (its producer is the delivery itself or the
    record's own format identity), or when the evidence is malformed.
    Returns the qualification object binding record, fingerprint and
    evidence digest."""
    if not isinstance(evidence, dict) or evidence.get("format") != EVIDENCE_FORMAT:
        raise QualificationRefused(
            "evidence is not an ili-qualification-evidence/1 object")
    for k in ("battery_id", "case_set_id", "per_class_results", "date",
              "fingerprint", "producer"):
        if k not in evidence:
            raise QualificationRefused(f"evidence lacks field {k!r}")
    if not evidence["per_class_results"]:
        raise QualificationRefused("evidence carries no per-class results")
    fp = fingerprint(record)
    if evidence["fingerprint"] != fp:
        raise QualificationRefused(
            f"evidence fingerprint {evidence['fingerprint']} does not "
            f"match the record's current fingerprint {fp}")
    producer = evidence["producer"]
    if producer == record["delivery_id"] or producer == FORMAT:
        raise QualificationRefused(
            f"self-issued evidence refused: producer {producer!r} is the "
            "delivery record itself; qualification evidence must be "
            "independent of the thing it qualifies")
    return {
        "format": QUALIFICATION_FORMAT,
        "delivery_id": record["delivery_id"],
        "status": "QUALIFIED",
        "fingerprint": fp,
        "evidence_digest": evidence_digest(evidence),
        "evidence": evidence,
    }


def verified_qualification_status(record, qualification):
    """Verify a claimed qualification against the record as it now
    stands: the fingerprint must still match, the stored evidence
    digest must recompute, and the evidence must not be self-issued.
    Anything else is NOT QUALIFIED, with the reason named."""
    fp = fingerprint(record)
    if not isinstance(qualification, dict) \
            or qualification.get("format") != QUALIFICATION_FORMAT:
        return {"status": "NOT QUALIFIED", "fingerprint": fp,
                "reason": "no qualification object present"}
    ev = qualification.get("evidence") or {}
    if qualification.get("evidence_digest") != evidence_digest(ev):
        return {"status": "NOT QUALIFIED", "fingerprint": fp,
                "reason": "stored evidence digest does not recompute; "
                          "evidence was altered after qualification"}
    try:
        q = qualify_record(record, ev)
    except QualificationRefused as e:
        return {"status": "NOT QUALIFIED", "fingerprint": fp,
                "reason": str(e)}
    if q["fingerprint"] != qualification.get("fingerprint"):
        return {"status": "NOT QUALIFIED", "fingerprint": fp,
                "reason": "qualification was issued for a different "
                          "fingerprint"}
    return {"status": "QUALIFIED", "fingerprint": fp,
            "evidence_digest": q["evidence_digest"]}


# ------------------------------------------------- cost lines (gap 4)
# Zero cash cost is not zero resource cost. Every run books separate
# lines: wall-clock seconds, tokens as reported by the delivery,
# local compute seconds on our own infrastructure, and cash. A line
# the delivery or the host does not report is NOT MEASURED, never 0
# and never an estimate dressed as a measurement.

NOT_MEASURED = "NOT MEASURED"
COST_LINE_KEYS = ("wall_seconds", "tokens", "local_compute_seconds",
                  "cash_usd")


def make_cost_lines(wall_seconds, tokens, local_compute_seconds, cash_usd):
    lines = {"wall_seconds": wall_seconds, "tokens": tokens,
             "local_compute_seconds": local_compute_seconds,
             "cash_usd": cash_usd}
    for k, v in lines.items():
        if v != NOT_MEASURED and not isinstance(v, (int, float)):
            raise ValueError(f"cost line {k} must be a number or "
                             f"{NOT_MEASURED!r}, got {v!r}")
        if isinstance(v, (int, float)) and v < 0:
            raise ValueError(f"cost line {k} must not be negative")
    return lines


def cost_lines_for_probe_run(run, local_compute_seconds=NOT_MEASURED,
                             cash_usd=0):
    """Cost lines for one probe run record (ili-probe-run/1). Wall time
    is the sum of the per-probe measured seconds. Tokens are the sum of
    what the delivery reported; if any probe's usage is missing the
    token line is NOT MEASURED, because a partial sum is not a
    measurement of the run. Local compute defaults to NOT MEASURED:
    an OpenAI-compatible endpoint does not report its own compute
    seconds, and the client's process time is not the delivery's."""
    wall = round(sum(r.get("seconds") or 0 for r in run["results"]), 2)
    toks = [r.get("tokens") for r in run["results"]]
    tokens = sum(toks) if all(t is not None for t in toks) else NOT_MEASURED
    return make_cost_lines(wall, tokens, local_compute_seconds, cash_usd)
