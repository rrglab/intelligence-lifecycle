#!/usr/bin/env python3
"""Finalise the Salad delivery from qualification/salad-runs.json:
build the N=5 baseline distribution, the false-alarm reading, the
measured cost lines, and the final ili-delivery/1 record (the staged
record's NOT RUN mark removed, the distribution attached as the
baseline of record). Cash cost is priced from Salad's published
rates for qwen3.5-9b (input USD 0.07/M, output USD 0.23/M,
docs.salad.com/ai-gateway/reference/pricing, updated 2026-12-02)
applied to the gateway-reported token counts: measured tokens,
published prices.
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import ili  # noqa: E402
import probes  # noqa: E402

HERE = __file__.rsplit("/", 1)[0]
DATE = "2026-12-22"
DELIVERY_ID = "salad-ai-gateway-qwen3.5-9b"
RATE_IN = 0.07 / 1_000_000
RATE_OUT = 0.23 / 1_000_000

with open(f"{HERE}/qualification/salad-runs.json", encoding="utf-8") as f:
    data = json.load(f)
runs = data["runs"]
complete = [r for r in runs if len(r["results"]) == len(probes.PROBES)
            and not any(x["error"] for x in r["results"])]
print(f"runs recorded: {len(runs)}, complete: {len(complete)}, "
      f"aborted: {data['aborted']}")
if len(complete) < probes.BASELINE_N:
    print("DISTRIBUTION NOT BUILT: fewer than N complete runs")
    sys.exit(2)

dist = probes.build_baseline_distribution(runs)
fa = probes.empirical_false_alarm_rate(dist, runs)
run_costs = [ili.cost_lines_for_probe_run(r) for r in runs]
dist_out = {"format": "ili-baseline-distribution-run/1",
            "delivery_id": DELIVERY_ID, "n_runs": len(runs),
            "distribution": dist, "false_alarm": fa,
            "run_cost_lines": run_costs}
with open(f"{HERE}/qualification/salad-distribution.json", "w",
          encoding="utf-8") as f:
    json.dump(dist_out, f, indent=1, ensure_ascii=False)

prompt_t = data["prompt_tokens_total"]
completion_t = data["completion_tokens_total"]
cash = round(prompt_t * RATE_IN + completion_t * RATE_OUT, 6)
total_wall = round(sum(c["wall_seconds"] for c in run_costs), 2)
total_tokens = (data["tokens_reported_total"]
                if data["tokens_complete"] else ili.NOT_MEASURED)

with open(f"{HERE}/qualification/salad-delivery-staged.json",
          encoding="utf-8") as f:
    staged = json.load(f)["delivery_record"]
S = {k: v["value"] for k, v in staged["dimensions"].items()}

model_v = dict(S["model"])
model_v["lifetime"] = ("no provider lifetime term located; service "
                       "is in beta (docs.salad.com, updated "
                       "2026-12-02)")
sys_v = {
    "applied_by": "caller, as the system message of each request",
    "provider_side_instructions": "not observable; behaviour under "
    "system prompts sampled by probes P-04 and P-05 of ili-probes/1 "
    "in the baseline distribution of record",
    "change_notification": "no provider change-notification term "
    "located",
}
tools_v = {
    "interfaces": [{
        "name": "openai-chat-completions",
        "path": "/v1/chat/completions",
        "tools_parameter": "exercised by probe P-06 in the baseline "
        "distribution of record",
    }],
    "bound_tools_in_qualified_configuration": "none",
}
ctx_v = dict(S["context_processing"])
ctx_v["server_side_processing"] = (
    "not exposed; needle recovery observed through probe P-07 in "
    "the baseline distribution of record")
req_v = {
    "battery": "ili-probes/1 baseline distribution, N=5 runs "
    "(probes.build_baseline_distribution)",
    "probe_baseline": "qualification/salad-distribution.json, "
    "run 2026-12-22",
    "baseline_state": "RUN COMPLETE: 5 runs, 55 calls, distribution "
    "of record attached",
    "requalification_cost_lines": ili.make_cost_lines(
        total_wall, total_tokens, ili.NOT_MEASURED, cash),
    "requalification_cost_note": (
        f"Measured: {data['requests_made_by_this_script']} calls, "
        f"{prompt_t} prompt tokens and {completion_t} completion "
        f"tokens as reported by the gateway, {total_wall} wall "
        "seconds across the five probe runs. Cash is those measured "
        "tokens priced at Salad's published qwen3.5-9b rates "
        "(input USD 0.07/M, output USD 0.23/M). Provider-side "
        "compute seconds are not reported by the gateway and are "
        "NOT MEASURED."),
}

blocks = {
    "model": ili.make_block(model_v, "provider-declared", DATE),
    "harness": ili.make_block(S["harness"], "observed-only", DATE),
    "system_instructions": ili.make_block(sys_v, "observed-only", DATE),
    "tools": ili.make_block(tools_v, "observed-only", DATE),
    "context_processing": ili.make_block(ctx_v, "observed-only", DATE),
    "memory": ili.make_block(S["memory"], "provider-declared", DATE),
    "accumulated_competence": ili.make_block(
        S["accumulated_competence"], "provider-declared", DATE),
    "economics": ili.make_block(S["economics"], "provider-declared",
                                DATE),
    "requalification": ili.make_block(req_v, "self-controlled", DATE),
}
record = ili.build_record(DELIVERY_ID, blocks)
record["supersedes_staged_fingerprint"] = staged["fingerprint"]
record["finalised"] = (
    "Staged record sha256:fff8e47e… was marked NOT RUN pending "
    "njål's spend decision; he approved the run 2026-12-22 11:11 "
    "CET and the baseline distribution was run the same day. This "
    "record is the finalised form: staging mark removed, "
    "distribution of record attached in the requalification block.")
with open(f"{HERE}/qualification/salad-delivery-record.json", "w",
          encoding="utf-8") as f:
    json.dump(record, f, indent=1, ensure_ascii=False)

print("fingerprint:", record["fingerprint"])
for pid, e in dist["per_probe"].items():
    print(f"  {pid}: pass {e['pass']}/{e['n']} flip_rate "
          f"{e['flip_rate']} stable={e['stable']}")
print("determinism pair consistent:",
      dist["determinism_pair_consistent_runs"], "/", dist["n_runs"])
print("false alarm (in-sample):", fa)
print(f"calls {data['requests_made_by_this_script']}, prompt "
      f"{prompt_t}, completion {completion_t}, total "
      f"{data['tokens_reported_total']}, cash USD {cash}")
