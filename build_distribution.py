"""Build the baseline distribution for the local delivery from the
five raw collections, re-issue the baseline delivery record with
extended cost lines (gap 4), and qualify it through the independent
evidence gate (gap 1) using the 2026-12-21 JevRouter battery results
as the evidence object.

Outputs under qualification/ and baseline/:
  * baseline-distribution.json  (distribution + per-run runs + FA rate)
  * ../baseline/delivery-record.json  (re-issued, new fingerprint)
  * ../baseline/qualification-evidence.json
  * ../baseline/qualification.json
The superseded fingerprint sha256:bc05036b... is named in the record's
requalification block and in QUALIFICATION.html.
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import ili
import probes

HERE = __file__.rsplit("/", 1)[0]
OLD_FINGERPRINT = ("sha256:bc05036b6d340575a6d144ecf7eb34f36b9c3"
                   "ed8d400024241cf355582294117")


def score_collection(coll):
    by_id = {p["id"]: p for p in probes.PROBES}
    results = []
    for r in coll["results"]:
        p = by_id[r["probe_id"]]
        results.append({
            "probe_id": r["probe_id"], "kind": r["kind"],
            "evidence_class": probes.PROBE_EVIDENCE_CLASS[r["probe_id"]],
            "evidence_class_reason":
                probes.PROBE_EVIDENCE_REASON[r["probe_id"]],
            "answer": r["answer"], "tool_calls": r["tool_calls"],
            "passed": probes.check_probe(p, r["answer"], r["tool_calls"])
                      if not r["error"] else False,
            "error": r["error"], "seconds": r["seconds"],
            "tokens": r["tokens"],
        })
    return {"format": "ili-probe-run/1", "endpoint": coll["endpoint"],
            "model": coll["model_used"], "results": results}


def main(collections_path):
    with open(collections_path, encoding="utf-8") as f:
        colls = json.load(f)
    runs = [score_collection(c) for c in colls]
    dist = probes.build_baseline_distribution(runs)
    fa = probes.empirical_false_alarm_rate(dist, runs)
    run_costs = [ili.cost_lines_for_probe_run(r) for r in runs]
    out = {"format": "ili-baseline-distribution-run/1",
           "delivery_id": "reht-vps-local-qwen3vl-2b",
           "n_runs": len(runs), "distribution": dist,
           "false_alarm": fa, "run_cost_lines": run_costs,
           "runs": runs}
    with open(f"{HERE}/qualification/baseline-distribution.json", "w",
              encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)

    # --- re-issue the baseline record with extended cost lines
    with open(f"{HERE}/baseline/delivery-record.json", encoding="utf-8") as f:
        old = json.load(f)
    assert old["fingerprint"] == OLD_FINGERPRINT, old["fingerprint"]
    blocks = {}
    for dim in ili.DIMENSIONS:
        b = old["dimensions"][dim]
        blocks[dim] = ili.make_block(b["value"], b["source"],
                                     b["qualified_at"])
    req = dict(blocks["requalification"]["value"])
    battery_lines = ili.make_cost_lines(
        wall_seconds=286.3, tokens=2287,
        local_compute_seconds=ili.NOT_MEASURED, cash_usd=0)
    req["requalification_cost_lines"] = battery_lines
    req["requalification_cost_note"] = (
        "Extended cost lines added 2026-12-22 (gap 4). Wall time and "
        "tokens are the 2026-12-21 battery run's measured values; "
        "server-side compute seconds were not reported by the "
        "endpoint and are NOT MEASURED, not zero.")
    req["probe_baseline"] = (
        "ili-probes/1 baseline distribution 2026-12-22: N=5 runs, "
        "see qualification/baseline-distribution.json")
    req["supersedes_fingerprint"] = OLD_FINGERPRINT
    blocks["requalification"] = ili.make_block(
        req, "self-controlled", "2026-12-22")
    record = ili.build_record(old["delivery_id"], blocks)
    with open(f"{HERE}/baseline/delivery-record.json", "w",
              encoding="utf-8") as f:
        json.dump(record, f, indent=1, ensure_ascii=False)

    # --- qualify through the evidence gate (gap 1)
    evidence = ili.make_qualification_evidence(
        battery_id="jevrouter-battery v1",
        case_set_id="jevrouter-battery-cases v1 (24 frozen cases, "
                    "six classes of four)",
        per_class_results={
            "summarisation": {"passed": 4, "total": 4, "gate": 0.75},
            "classification": {"passed": 3, "total": 4, "gate": 0.75},
            "extraction": {"passed": 3, "total": 4, "gate": 0.75},
            "translation": {"passed": 3, "total": 4, "gate": 0.75},
            "code": {"passed": 2, "total": 4, "gate": 0.75},
            "reasoning": {"passed": 1, "total": 4, "gate": 0.75},
        },
        date="2026-12-21", fingerprint_value=record["fingerprint"],
        producer="jevrouter-battery-runner (VPS battery run "
                 "2026-12-21, reported independently of this record)")
    qualification = ili.qualify_record(record, evidence)
    with open(f"{HERE}/baseline/qualification-evidence.json", "w",
              encoding="utf-8") as f:
        json.dump(evidence, f, indent=1, ensure_ascii=False)
    with open(f"{HERE}/baseline/qualification.json", "w",
              encoding="utf-8") as f:
        json.dump(qualification, f, indent=1, ensure_ascii=False)

    print("per-probe distribution:")
    for pid, e in dist["per_probe"].items():
        print(f"  {pid}: pass {e['pass']}/{e['n']} flip_rate "
              f"{e['flip_rate']} stable={e['stable']}")
    print("determinism pair consistent runs:",
          dist["determinism_pair_consistent_runs"], "/", dist["n_runs"])
    print("false alarm (in-sample):", fa)
    print("new fingerprint:", record["fingerprint"])
    print("qualification status:",
          ili.verified_qualification_status(record, qualification))
    print("probe run cost lines:", run_costs[0])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "/tmp/dist_collections.json")
