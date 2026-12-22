"""Build the baseline artefacts for the one delivery REHT controls
end to end: the local Qwen3-VL-2B-Instruct route on reht-vps.

Input: the raw collection produced by probe_run_vps.py on the VPS
(/tmp/ili_collection.json). Output, under baseline/:
  * probe-baseline-run.json  - the collection scored with the local
    checks (ili-probe-run/1), the qualified probe baseline;
  * delivery-record.json     - the ili-delivery/1 record for the
    delivery, with fingerprint.

Every value in the record is either read from the server's own
endpoints during the collection, a fact of the caller's own
configuration, or the 2026-12-21 JevRouter battery result. Nothing is
invented; what the endpoint does not expose is recorded as such.
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import ili
import probes

HERE = __file__.rsplit("/", 1)[0]
QUALIFIED_AT = "2026-12-22"


def main(collection_path):
    with open(collection_path, encoding="utf-8") as f:
        coll = json.load(f)

    # --- probe baseline run: apply the one local check implementation
    by_id = {p["id"]: p for p in probes.PROBES}
    results = []
    for r in coll["results"]:
        p = by_id[r["probe_id"]]
        results.append({
            "probe_id": r["probe_id"], "kind": r["kind"],
            "answer": r["answer"], "tool_calls": r["tool_calls"],
            "passed": probes.check_probe(p, r["answer"], r["tool_calls"])
                      if not r["error"] else False,
            "error": r["error"], "seconds": r["seconds"],
            "tokens": r["tokens"],
        })
    run = {"format": "ili-probe-run/1", "endpoint": coll["endpoint"],
           "model": coll["model_used"], "results": results}
    with open(f"{HERE}/baseline/probe-baseline-run.json", "w",
              encoding="utf-8") as f:
        json.dump(run, f, indent=1, ensure_ascii=False)

    # --- sanity: the baseline scored against itself must be in band
    score = probes.score_against_baseline(run, run)
    assert not score["material"] and not score["diverged_probes"], score

    props = coll["props"]
    blocks = {
        "model": ili.make_block({
            "identity": "Qwen3-VL-2B-Instruct",
            "weights_file": "Qwen3VL-2B-Instruct-Q4_K_M.gguf",
            "weights_path_on_host": props.get("model_path"),
            "quantisation": "Q4_K_M",
            "served_model_id": coll["model_used"],
            "lifetime": "until replaced on reht-vps; no provider "
                        "lifetime term",
        }, "self-controlled", QUALIFIED_AT),
        "harness": ili.make_block({
            "server_endpoint": "http://127.0.0.1:8082/v1 (reht-vps "
                               "loopback only)",
            "server_surface": "OpenAI-compatible; /props and /health "
                              "as observed at baseline",
            "total_slots": props.get("total_slots"),
            "orchestration": "none; single local server, caller-driven "
                             "requests",
            "server_version": "not exposed by the endpoint",
        }, "self-controlled", QUALIFIED_AT),
        "system_instructions": ili.make_block({
            "applied_by": "caller",
            "system_prompt_in_qualified_configuration":
                "none; the qualification battery sends user messages "
                "only",
            "instruction_set_sha256": ili.sha256_hex(""),
            "change_notification": "self-controlled: a change here is "
                                   "a local caller change, a declared "
                                   "change by construction",
        }, "self-controlled", QUALIFIED_AT),
        "tools": ili.make_block({
            "interfaces": [{
                "name": "openai-chat-completions",
                "path": "/v1/chat/completions",
                "tools_parameter": "accepted; probe P-06 elicited a "
                                   "tool call at baseline",
            }],
            "bound_tools_in_qualified_configuration": "none",
        }, "self-controlled", QUALIFIED_AT),
        "context_processing": ili.make_block({
            "chat_template_sha256": props.get("chat_template_sha256"),
            "chat_template_chars": props.get("chat_template_chars"),
            "n_ctx": "not exposed at the top level of /props at "
                     "baseline",
            "caller_sampling_qualified": {
                "temperature": 0.0, "max_tokens": 1024,
                "profile": "jevrouter-battery default effort"},
        }, "self-controlled", QUALIFIED_AT),
        "memory": ili.make_block({
            "server_side_memory": "none; stateless request/response "
                                  "endpoint",
            "portability": "full; conversation history is caller-held",
            "continuity": "caller-held history only; nothing "
                          "accumulates server-side",
        }, "self-controlled", QUALIFIED_AT),
        "accumulated_competence": ili.make_block({
            "stock_in_delivery": "none; the route carries no "
                                 "accumulated competence artefacts",
            "transfer_terms": "not applicable to the route; REHT "
                              "competence artefacts are external "
                              "files, portable independently of this "
                              "delivery",
        }, "self-controlled", QUALIFIED_AT),
        "economics": ili.make_block({
            "cash_price": "0; local compute on reht-vps",
            "capacity": "one server slot on a shared VPS",
            "predictability": "self-controlled; no provider price or "
                              "capacity term",
        }, "self-controlled", QUALIFIED_AT),
        "requalification": ili.make_block({
            "battery": "jevrouter-battery v1: 24 frozen cases, six "
                       "classes, per-class gate 0.75",
            "last_qualification": {
                "date": "2026-12-21",
                "route": "Qwen3-VL-2B-Instruct, default effort",
                "total_passed": "16/24",
                "classes_qualifying": ["summarisation", "classification",
                                       "extraction", "translation"],
                "classes_not_qualifying": ["code", "reasoning"],
            },
            "requalification_cost": {"wall_seconds": 286.3,
                                     "tokens": 2287, "cash_usd": 0},
            "probe_baseline": "ili-probes/1 baseline run 2026-12-22, "
                              "9 of 11 probes passing (P-08, P-10 "
                              "failing at baseline)",
        }, "self-controlled", QUALIFIED_AT),
    }
    record = ili.build_record("reht-vps-local-qwen3vl-2b", blocks)
    with open(f"{HERE}/baseline/delivery-record.json", "w",
              encoding="utf-8") as f:
        json.dump(record, f, indent=1, ensure_ascii=False)

    passed = sum(1 for r in results if r["passed"])
    print(f"probes passing at baseline: {passed}/{len(results)}")
    print("fingerprint:", record["fingerprint"])
    st = ili.qualification_status(record, record["fingerprint"])
    print("status against own fingerprint:", st["status"])
    print("self-detect_changes:", ili.detect_changes(record, record,
                                                     QUALIFIED_AT))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/ili_collection.json")
