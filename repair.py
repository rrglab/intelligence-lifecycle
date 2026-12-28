"""Evidence-backed repair objects for verifier-driven revision.

A verifier must return a usable repair, not only a diagnosis. This module
keeps detection, calculation, application, independent verification and
reusable-competence admission separate.
"""

import copy
import hashlib
import json
import uuid
from datetime import datetime, timezone

FORMAT = "ili-repair-object/1"
STATUSES = ("DETECTED", "CALCULATED", "APPLIED", "REVERIFIED", "REJECTED")
ADMISSION = ("UNTESTED", "ADMITTED", "NOT_ADMITTED")


class RepairRefused(Exception):
    """Raised when a repair cannot advance in its lifecycle."""


def _now():
    return datetime.now(timezone.utc).isoformat()


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False).encode("utf-8")


def digest(value):
    return "sha256:" + hashlib.sha256(canonical(value)).hexdigest()


def make_source_evidence(source_id, locator, field, value, unit=None,
                         span=None):
    return {
        "source_id": source_id,
        "locator": locator,
        "field": field,
        "value": value,
        "unit": unit,
        "span": span,
    }


def make_repair(claim_id, original_value, verified_value, unit,
                source_evidence, procedure_name, procedure_inputs,
                procedure_expression, proposed_text=None, original_text=None,
                semantic_implication=None, created_at=None):
    if not claim_id:
        raise ValueError("claim_id is required")
    if not source_evidence:
        raise ValueError("source_evidence is required")
    if not procedure_name or not procedure_expression:
        raise ValueError("a callable procedure is required")
    if original_value == verified_value:
        raise ValueError("repair object must represent a changed value")
    return {
        "format": FORMAT,
        "repair_id": "repair-" + uuid.uuid4().hex,
        "claim_id": claim_id,
        "original_value": original_value,
        "verified_value": verified_value,
        "unit": unit,
        "source_evidence": copy.deepcopy(source_evidence),
        "procedure": {
            "name": procedure_name,
            "inputs": copy.deepcopy(procedure_inputs),
            "expression": procedure_expression,
        },
        "original_text": original_text,
        "proposed_text": proposed_text,
        "semantic_implication": semantic_implication,
        "status": "DETECTED",
        "admission": "UNTESTED",
        "independent_verifications": [],
        "created_at": created_at or _now(),
    }


def calculate(repair, calculator):
    """Run the preserved procedure and bind its result to the repair."""
    result = calculator(repair["procedure"]["inputs"])
    if result != repair["verified_value"]:
        repair["status"] = "REJECTED"
        raise RepairRefused(
            "procedure result differs from verified_value for "
            + repair["claim_id"])
    repair["status"] = "CALCULATED"
    return result


def apply(repair):
    if repair["status"] not in ("CALCULATED", "REVERIFIED"):
        raise RepairRefused("repair must be calculated before application")
    repair["status"] = "APPLIED"
    return repair["verified_value"]


def record_independent_verification(repair, verifier_id, passed,
                                    evidence_ids=(), note=None,
                                    verified_at=None):
    verification = {
        "verifier_id": verifier_id,
        "verified_at": verified_at or _now(),
        "passed": bool(passed),
        "evidence_ids": list(evidence_ids),
        "note": note,
    }
    repair["independent_verifications"].append(verification)
    if verification["passed"]:
        repair["status"] = "REVERIFIED"
    return verification


def admit(repair, changed_representation_passed):
    """Admit only after independent verification and variation testing."""
    passed = (
        repair["status"] == "REVERIFIED"
        and any(v["passed"] for v in repair["independent_verifications"])
        and bool(changed_representation_passed)
    )
    repair["admission"] = "ADMITTED" if passed else "NOT_ADMITTED"
    return repair["admission"]


def semantic_consistency_check(expected_implication, reported_implication):
    """A numeric repair never qualifies contradictory prose automatically."""
    return (expected_implication or "").strip() == (
        reported_implication or "").strip()


def validate(repair):
    required = ("format", "repair_id", "claim_id", "verified_value",
                "source_evidence", "procedure", "status", "admission")
    missing = [key for key in required if key not in repair]
    if missing:
        raise RepairRefused("repair lacks fields: " + ", ".join(missing))
    if repair["format"] != FORMAT:
        raise RepairRefused("unsupported repair format")
    if repair["status"] not in STATUSES:
        raise RepairRefused("unsupported repair status")
    if repair["admission"] not in ADMISSION:
        raise RepairRefused("unsupported admission status")
    if repair["status"] == "REVERIFIED" and not any(
            v["passed"] for v in repair["independent_verifications"]):
        raise RepairRefused("reverified repair lacks passing verification")
    return True


class RepairRegistry:
    """Append-only in-memory registry for repair objects."""

    def __init__(self):
        self._objects = {}

    def append(self, repair):
        validate(repair)
        if repair["repair_id"] in self._objects:
            raise RepairRefused("repair already exists")
        self._objects[repair["repair_id"]] = copy.deepcopy(repair)
        return repair["repair_id"]

    def get(self, repair_id):
        return copy.deepcopy(self._objects[repair_id])

    def admitted(self):
        return tuple(copy.deepcopy(repair) for repair in self._objects.values()
                     if repair["admission"] == "ADMITTED")

    def all(self):
        return tuple(copy.deepcopy(repair) for repair in self._objects.values())
