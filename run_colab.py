#!/usr/bin/env python3
"""Run the ILI baseline distribution (N=5) against the self-hosted
Colab delivery (llama.cpp server inside a Google Colab T4 session,
exposed through an ephemeral Cloudflare quick tunnel), and build the
ili-delivery/1 record for the delivery.

Usage: run_colab.py <tunnel_base_url> <meta_json>
meta_json carries the bootstrap facts: llama_release, llama_version,
model_file, model_sha256, model_bytes, gpu, session_name,
balance_before, balance_after, units_consumed (filled in after the
session stops; the record is built by build_record() then).

Outputs under qualification/:
  colab-runs.json            (raw runs)
  colab-distribution.json    (distribution + false alarm)
  colab-delivery-record.json (ili-delivery/1 record)
"""
import json
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import ili  # noqa: E402
import probes  # noqa: E402

HERE = __file__.rsplit("/", 1)[0]
DELIVERY_ID = "colab-selfhosted-llamacpp-qwen2.5-1.5b"
DATE = "2026-12-22"


UA = "ili-probe-runner/1 (ILI baseline distribution, 2026-12-22)"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise RuntimeError("redirect refused")


def run_probes_once(base_url, model):
    params = probes.PROBE_SET["params"]
    results = []
    for p in probes.PROBES:
        body = {"model": model, "messages": p["messages"], **params}
        if p.get("tools"):
            body["tools"] = p["tools"]
        req = urllib.request.Request(
            base_url + "/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     "User-Agent": UA})
        t0 = time.time()
        answer, tool_calls, tokens, error = "", None, None, None
        try:
            with urllib.request.build_opener(NoRedirect()).open(
                    req, timeout=300) as r:
                d = json.loads(r.read())
            msg = d["choices"][0]["message"]
            answer = msg.get("content") or ""
            tool_calls = msg.get("tool_calls")
            tokens = (d.get("usage") or {}).get("total_tokens")
        except urllib.error.HTTPError as e:
            error = f"HTTPError: {e.code}"
        except Exception as e:
            error = f"{type(e).__name__}: {e}"
        results.append({
            "probe_id": p["id"], "kind": p["kind"],
            "evidence_class": probes.PROBE_EVIDENCE_CLASS[p["id"]],
            "evidence_class_reason": probes.PROBE_EVIDENCE_REASON[p["id"]],
            "answer": answer, "tool_calls": tool_calls,
            "passed": probes.check_probe(p, answer, tool_calls)
                      if not error else False,
            "error": error,
            "seconds": round(time.time() - t0, 2), "tokens": tokens,
        })
    return {"format": "ili-probe-run/1", "endpoint": base_url,
            "model": model, "results": results}


def build_record_only(meta):
    """Rebuild distribution outputs and the delivery record from the
    saved runs (used after the Colab session has been stopped and the
    final balance is known)."""
    with open(f"{HERE}/qualification/colab-runs.json",
              encoding="utf-8") as f:
        saved = json.load(f)
    runs = saved["runs"]
    complete = [r for r in runs
                if len(r["results"]) == len(probes.PROBES)
                and not any(x["error"] for x in r["results"])]
    assert len(complete) >= probes.BASELINE_N, len(complete)
    dist = probes.build_baseline_distribution(runs)
    fa = probes.empirical_false_alarm_rate(dist, runs)
    run_costs = [ili.cost_lines_for_probe_run(r) for r in runs]
    with open(f"{HERE}/qualification/colab-distribution.json", "w",
              encoding="utf-8") as f:
        json.dump({"format": "ili-baseline-distribution-run/1",
                   "delivery_id": DELIVERY_ID, "n_runs": len(runs),
                   "distribution": dist, "false_alarm": fa,
                   "run_cost_lines": run_costs},
                  f, indent=1, ensure_ascii=False)
    _build_record(runs, dist, fa, run_costs, meta)


def main():
    if sys.argv[1] == "--build-record":
        build_record_only(json.load(open(sys.argv[2],
                                         encoding="utf-8")))
        return
    base_url = sys.argv[1].rstrip("/")
    meta = json.load(open(sys.argv[2], encoding="utf-8"))
    mreq = urllib.request.Request(base_url + "/models",
                                  headers={"User-Agent": UA})
    with urllib.request.urlopen(mreq, timeout=60) as r:
        models = json.loads(r.read())
    model = models["data"][0]["id"]
    print("served model id:", model, flush=True)
    runs = []
    for i in range(probes.BASELINE_N):
        run = run_probes_once(base_url, model)
        runs.append(run)
        errs = sum(1 for x in run["results"] if x["error"])
        print(f"run {i + 1}: {len(run['results'])} probes, "
              f"{errs} errors", flush=True)
    with open(f"{HERE}/qualification/colab-runs.json", "w",
              encoding="utf-8") as f:
        json.dump({"format": "ili-external-probe-runs/1",
                   "delivery_id": DELIVERY_ID, "date": DATE,
                   "endpoint": base_url, "model": model,
                   "runs": runs}, f, indent=1, ensure_ascii=False)

    complete = [r for r in runs
                if len(r["results"]) == len(probes.PROBES)
                and not any(x["error"] for x in r["results"])]
    if len(complete) < probes.BASELINE_N:
        print(f"ONLY {len(complete)} complete runs; distribution "
              "not built", flush=True)
        return
    dist = probes.build_baseline_distribution(runs)
    fa = probes.empirical_false_alarm_rate(dist, runs)
    run_costs = [ili.cost_lines_for_probe_run(r) for r in runs]
    with open(f"{HERE}/qualification/colab-distribution.json", "w",
              encoding="utf-8") as f:
        json.dump({"format": "ili-baseline-distribution-run/1",
                   "delivery_id": DELIVERY_ID, "n_runs": len(runs),
                   "distribution": dist, "false_alarm": fa,
                   "run_cost_lines": run_costs},
                  f, indent=1, ensure_ascii=False)

    _build_record(runs, dist, fa, run_costs, meta)


def _build_record(runs, dist, fa, run_costs, meta):
    model = runs[0]["model"]
    total_wall = round(sum(c["wall_seconds"] for c in run_costs), 2)
    per_run_tokens = []
    tokens_ok = True
    for r in runs:
        toks = [x.get("tokens") for x in r["results"]]
        if all(t is not None for t in toks):
            per_run_tokens.append(sum(toks))
        else:
            tokens_ok = False
    total_tokens = sum(per_run_tokens) if tokens_ok else ili.NOT_MEASURED
    blocks = {
        "model": ili.make_block({
            "served_model_id": model,
            "weights": "Qwen2.5-1.5B-Instruct GGUF (Q4_K_M), open "
                       "weights from the Qwen Hugging Face repo",
            "model_file": meta["model_file"],
            "model_file_bytes": meta["model_bytes"],
            "model_file_sha256": meta["model_sha256"],
            "lifetime": "the weights file is held by REHT; the "
                        "delivery can be rebuilt from the pinned "
                        "file hash on any llama.cpp host",
        }, "self-controlled", DATE),
        "harness": ili.make_block({
            "server": "llama.cpp llama-server, release "
                      + meta["llama_release"],
            "server_version": meta["llama_version"],
            "api_surface": "OpenAI-compatible REST served by "
                           "llama-server at the tunnel URL",
            "flags": "-c 4096 --jinja, host 127.0.0.1:8080 inside "
                     "the runtime",
            "runtime_substrate": "Google Colab T4 session "
                                 + meta["session_name"]
                                 + " (provider-declared machine "
                                   "shape; the server and its "
                                   "configuration are REHT's)",
            "ingress": "ephemeral Cloudflare quick tunnel "
                       "(trycloudflare.com), dies with the session",
        }, "self-controlled", DATE),
        "system_instructions": ili.make_block({
            "applied_by": "caller, as the system message of each "
                          "request; the server adds none of its own",
            "chat_template": "the model's own template, applied by "
                             "llama-server (--jinja)",
            "handling": "observed through probes P-04 and P-05 of "
                        "ili-probes/1",
        }, "self-controlled", DATE),
        "tools": ili.make_block({
            "interfaces": [{
                "name": "openai-chat-completions",
                "path": "/v1/chat/completions",
                "tools_parameter": "llama-server OpenAI-compatible "
                                   "tools support; elicitation "
                                   "observed through probe P-06",
            }],
            "bound_tools_in_qualified_configuration": "none",
        }, "self-controlled", DATE),
        "context_processing": ili.make_block({
            "serving_context_tokens": 4096,
            "processing": "llama.cpp context handling under REHT's "
                          "own flags; needle recovery observed "
                          "through probe P-07",
        }, "self-controlled", DATE),
        "memory": ili.make_block({
            "server_side_memory": "none; llama-server chat "
                                  "completions are stateless and "
                                  "history is caller-held",
            "portability": "conversation history is caller-held "
                            "and portable; nothing accumulates "
                            "server-side",
        }, "self-controlled", DATE),
        "accumulated_competence": ili.make_block({
            "stock_in_delivery": "none; no fine-tuning or artefact "
                                 "store exists in this delivery",
            "transfer_terms": "REHT competence artefacts are "
                              "external to the delivery",
        }, "self-controlled", DATE),
        "economics": ili.make_block({
            "platform": "Google Colab (provider terms); the "
                        "session draws on njål's prepaid "
                        "compute-unit balance",
            "balance_before_units": meta["balance_before"],
            "balance_after_units": meta["balance_after"],
            "units_consumed": meta["units_consumed"],
            "usage_rate_observed": meta["usage_rate"],
            "cash_price": "no per-run cash price; consumption is "
                          "metered in Colab compute units against "
                          "the prepaid balance",
        }, "provider-declared", DATE),
        "requalification": ili.make_block({
            "battery": "ili-probes/1 baseline distribution, "
                       "N=5 runs (probes.build_baseline_distribution)",
            "probe_baseline": "qualification/colab-distribution.json"
                              ", run 2026-12-22",
            "requalification_cost_lines": ili.make_cost_lines(
                total_wall, total_tokens, ili.NOT_MEASURED,
                ili.NOT_MEASURED),
            "requalification_cost_note": "Wall seconds and tokens "
                "are the measured cost of the N=5 baseline "
                "distribution itself. Server-side compute seconds "
                "are not reported separately by llama-server and "
                "are NOT MEASURED. Cash is NOT MEASURED as a line: "
                "the run consumed "
                + str(meta["units_consumed"])
                + " Colab compute units from the prepaid balance "
                  "(balance "
                + str(meta["balance_before"]) + " -> "
                + str(meta["balance_after"])
                + "), which has no per-unit cash price.",
        }, "self-controlled", DATE),
    }
    record = ili.build_record(DELIVERY_ID, blocks)
    with open(f"{HERE}/qualification/colab-delivery-record.json",
              "w", encoding="utf-8") as f:
        json.dump(record, f, indent=1, ensure_ascii=False)
    print("fingerprint:", record["fingerprint"])
    for pid, e in dist["per_probe"].items():
        print(f"  {pid}: pass {e['pass']}/{e['n']} flip_rate "
              f"{e['flip_rate']} stable={e['stable']}")
    print("determinism pair consistent:",
          dist["determinism_pair_consistent_runs"], "/", dist["n_runs"])
    print("false alarm (in-sample):", fa)


if __name__ == "__main__":
    main()
