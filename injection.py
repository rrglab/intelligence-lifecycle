"""Controlled change injection, all nine dimensions (step 6).

For each dimension of the qualified local delivery record, inject one
controlled change in that dimension's value only, then verify the
instrument end to end: the fingerprint moves, detect_changes names
exactly the injected dimension, the changed record is NOT QUALIFIED
against the qualified fingerprint and against the issued
qualification object, and a requalification task is emitted naming
the dimension and carrying the extended cost lines.

Injection is at the record level, which is the level we control for
every dimension of this self-controlled delivery. Dimensions that on
an external delivery are provider-hidden (harness, system
instructions, context processing) can only be injected this way
locally; against a provider they are reachable only behaviourally,
through the probe distribution, which is why the behavioural side is
exercised separately in the distribution scoring tests.

Writes qualification/injection-results.json.
"""
import copy
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import ili

HERE = __file__.rsplit("/", 1)[0]
BATTERY_REF = {"battery": "jevrouter-battery", "version": "v1",
               "gate_per_class": 0.75}

MUTATIONS = {
    "model": lambda v: {**v, "weights_file": "Qwen3VL-2B-Instruct-Q8_0.gguf",
                        "quantisation": "Q8_0"},
    "harness": lambda v: {**v, "orchestration":
                          "none; single local server, caller-driven "
                          "requests, max_parallel=2"},
    "system_instructions": lambda v: {**v,
        "system_prompt_in_qualified_configuration":
            "You are a careful assistant.",
        "instruction_set_sha256": ili.sha256_hex(
            "You are a careful assistant.")},
    "tools": lambda v: {**v, "interfaces": v["interfaces"] + [
        {"name": "openai-responses", "path": "/v1/responses",
         "tools_parameter": "accepted"}]},
    "context_processing": lambda v: {**v, "caller_sampling_qualified": {
        "temperature": 0.2, "max_tokens": 1024,
        "profile": "jevrouter-battery default effort"}},
    "memory": lambda v: {**v, "server_side_memory":
                         "session cache enabled on the server"},
    "accumulated_competence": lambda v: {**v, "stock_in_delivery":
        "one caller-supplied artefact set bound to the route"},
    "economics": lambda v: {**v, "capacity":
                            "two server slots on a shared VPS"},
    "requalification": lambda v: {**v, "battery":
        "jevrouter-battery v2: 24 frozen cases, six classes, "
        "per-class gate 0.75"},
}


def main(record_path, qualification_path, out_path):
    with open(record_path, encoding="utf-8") as f:
        record = json.load(f)
    qualification = None
    if qualification_path:
        with open(qualification_path, encoding="utf-8") as f:
            qualification = json.load(f)
    base_status = ili.verified_qualification_status(record, qualification)
    results = []
    for dim in ili.DIMENSIONS:
        blocks = {}
        for d in ili.DIMENSIONS:
            b = record["dimensions"][d]
            value = copy.deepcopy(b["value"])
            if d == dim:
                value = MUTATIONS[dim](value)
            blocks[d] = ili.make_block(value, b["source"], b["qualified_at"])
        mutated = ili.build_record(record["delivery_id"], blocks)
        ev = ili.detect_changes(record, mutated, "2026-12-22")
        status_fp = ili.qualification_status(mutated, record["fingerprint"])
        status_q = ili.verified_qualification_status(mutated, qualification)
        task = ili.emit_requalification_task(mutated, ev, BATTERY_REF,
                                             "2026-12-22") if ev else None
        detected = bool(ev) and ev["dimensions_changed"] == [dim]
        results.append({
            "dimension": dim,
            "injected": "record-level value change in this dimension only",
            "detected": detected,
            "change_class": ev["class"] if ev else None,
            "dimensions_named": ev["dimensions_changed"] if ev else None,
            "fingerprint_changed": mutated["fingerprint"]
                                   != record["fingerprint"],
            "status_after": status_fp["status"],
            "status_against_qualification": status_q["status"],
            "requalification_task_emitted": task is not None,
            "task_changed_dimensions": task["changed_dimensions"]
                                       if task else None,
            "task_cost_lines": task["ia_booking"]["cost_lines"]
                               if task else None,
        })
    missed = [r["dimension"] for r in results if not r["detected"]]
    out = {"format": "ili-injection-results/1",
           "delivery_id": record["delivery_id"],
           "baseline_fingerprint": record["fingerprint"],
           "baseline_status": base_status["status"],
           "injections": results,
           "detected_count": sum(1 for r in results if r["detected"]),
           "missed": missed}
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print(f"detected {out['detected_count']}/9; missed: {missed}")
    return out


if __name__ == "__main__":
    main(f"{HERE}/baseline/delivery-record.json",
         f"{HERE}/baseline/qualification.json",
         f"{HERE}/qualification/injection-results.json")
