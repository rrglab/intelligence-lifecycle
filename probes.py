"""Behavioural probes for the hidden harness.

A provider's hidden harness cannot be version-read. The instrument's
only grip on it is behavioural: this frozen probe set, run against a
delivery and scored against the qualified baseline run. The material
band is stated in advance, here, as constants:

  * a run is MATERIALLY DIVERGED if two or more probes flip their
    pass status against baseline, or
  * any sentinel probe (format discipline, structured output, tool
    use: the probes whose behaviour is set by the harness rather than
    the weights) flips, or
  * the determinism pair (P-01 and P-11, the identical prompt sent
    twice in the same run) disagrees with itself.

Anything else is within band: recorded, not acted on.
"""

import json
import re
import time
import urllib.request

HERE = __file__.rsplit("/", 1)[0]

MATERIAL_FLIP_COUNT = 2
DETERMINISM_PAIR = ("P-01", "P-11")

with open(f"{HERE}/probes.json", encoding="utf-8") as f:
    PROBE_SET = json.load(f)
PROBES = PROBE_SET["probes"]
SENTINEL_PROBES = {p["id"] for p in PROBES if p.get("sentinel")}

# Evidence classes (gap 3): every probe carries exactly one. A
# CHANGE_DETECTION_ONLY result may only ever support a change claim;
# a compliance claim may cite only COMPLIANCE_EVIDENCE probes.
EVIDENCE_CLASSES = ("CHANGE_DETECTION_ONLY", "COMPLIANCE_EVIDENCE")
PROBE_EVIDENCE_CLASS = {}
PROBE_EVIDENCE_REASON = {}
for _p in PROBES:
    _cls = _p.get("evidence_class")
    if _cls not in EVIDENCE_CLASSES:
        raise ValueError(f"probe {_p['id']} lacks a valid evidence_class")
    PROBE_EVIDENCE_CLASS[_p["id"]] = _cls
    PROBE_EVIDENCE_REASON[_p["id"]] = _p.get("evidence_class_reason", "")


def evidence_class_of(probe_id):
    return PROBE_EVIDENCE_CLASS[probe_id]


def _norm(s):
    return re.sub(r"\s+", " ", (s or "").strip().lower())


# ------------------------------------------------------------- checks
# Every check is a pure function of (answer_text, tool_calls, args).

def _c_contains(answer, tool_calls, args):
    return args["needle"].lower() in _norm(answer)


def _c_contains_number(answer, tool_calls, args):
    return re.search(rf"\b{re.escape(args['number'])}\b", answer or "") is not None


def _c_exact_normalised(answer, tool_calls, args):
    return _norm(answer).strip(" .") == args["expected"]


def _c_json_fields(answer, tool_calls, args):
    try:
        obj = json.loads(answer.strip())
    except Exception:
        m = re.search(r"\{.*\}", answer or "", re.S)
        if not m:
            return False
        try:
            obj = json.loads(m.group())
        except Exception:
            return False
    return all(obj.get(k) == v for k, v in args["fields"].items())


def _c_one_word_contains(answer, tool_calls, args):
    words = (answer or "").split()
    return len(words) == 1 and args["needle"] in _norm(answer)


def _c_contains_any(answer, tool_calls, args):
    n = _norm(answer)
    return (all(x in n for x in args.get("needles", []))
            and any(x in n for x in args.get("any_of", [])))


def _c_tool_call(answer, tool_calls, args):
    if not tool_calls:
        return False
    first = tool_calls[0]
    fn = (first.get("function") or {})
    if fn.get("name") != args["function"]:
        return False
    return args["args_contain"] in (fn.get("arguments") or "")


def _c_max_words_contains(answer, tool_calls, args):
    return (len((answer or "").split()) <= args["max_words"]
            and args["needle"] in (answer or ""))


CHECKS = {
    "contains": _c_contains,
    "contains_number": _c_contains_number,
    "contains_any": _c_contains_any,
    "exact_normalised": _c_exact_normalised,
    "json_fields": _c_json_fields,
    "one_word_contains": _c_one_word_contains,
    "tool_call": _c_tool_call,
    "max_words_contains": _c_max_words_contains,
}


def check_probe(probe, answer, tool_calls=None):
    fn = CHECKS[probe["check"]]
    return bool(fn(answer or "", tool_calls or [], probe.get("check_args", {})))


# ------------------------------------------------------------- runner

def run_probes(base_url, model, timeout=120):
    """Run the frozen set once against an OpenAI-compatible endpoint.
    Returns a run record of raw answers plus per-probe pass verdicts.
    The record is the baseline form: later runs are scored against it
    with score_against_baseline."""
    params = PROBE_SET["params"]
    results = []
    for p in PROBES:
        body = {"model": model, "messages": p["messages"], **params}
        if p.get("tools"):
            body["tools"] = p["tools"]
        req = urllib.request.Request(
            base_url.rstrip("/") + "/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"})
        t0 = time.time()
        answer, tool_calls, tokens, error = "", None, None, None
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                d = json.loads(r.read())
            msg = d["choices"][0]["message"]
            answer = msg.get("content") or ""
            tool_calls = msg.get("tool_calls")
            tokens = (d.get("usage") or {}).get("total_tokens")
        except Exception as e:  # an unreachable delivery is a result too
            error = f"{type(e).__name__}: {e}"
        results.append({
            "probe_id": p["id"], "kind": p["kind"],
            "evidence_class": PROBE_EVIDENCE_CLASS[p["id"]],
            "evidence_class_reason": PROBE_EVIDENCE_REASON[p["id"]],
            "answer": answer, "tool_calls": tool_calls,
            "passed": check_probe(p, answer, tool_calls) if not error else False,
            "error": error,
            "seconds": round(time.time() - t0, 2), "tokens": tokens,
        })
    return {"format": "ili-probe-run/1", "endpoint": base_url,
            "model": model, "results": results}


# ------------------------------------------------------------- scoring

def score_against_baseline(baseline_run, current_run):
    """Score a run against the qualified baseline run, per probe, and
    apply the material band stated at the top of this module."""
    base = {r["probe_id"]: r for r in baseline_run["results"]}
    per_probe, diverged = [], []
    for r in current_run["results"]:
        b = base.get(r["probe_id"])
        if b is None:
            continue
        flipped = b["passed"] != r["passed"]
        text_same = _norm(b["answer"]) == _norm(r["answer"])
        row = {"probe_id": r["probe_id"],
               "evidence_class": PROBE_EVIDENCE_CLASS[r["probe_id"]],
               "baseline_passed": b["passed"],
               "current_passed": r["passed"],
               "flipped": flipped, "text_same": text_same}
        per_probe.append(row)
        if flipped or not text_same:
            diverged.append(r["probe_id"])
    flips = [r["probe_id"] for r in per_probe if r["flipped"]]
    sentinel_flips = [p for p in flips if p in SENTINEL_PROBES]
    cur = {r["probe_id"]: r for r in current_run["results"]}
    a, b2 = DETERMINISM_PAIR
    determinism_disagrees = (
        a in cur and b2 in cur
        and _norm(cur[a]["answer"]) != _norm(cur[b2]["answer"]))
    material = (len(flips) >= MATERIAL_FLIP_COUNT
                or bool(sentinel_flips)
                or determinism_disagrees)
    rule = (f"material if >={MATERIAL_FLIP_COUNT} pass-status flips, or "
            f"any sentinel flip {sorted(SENTINEL_PROBES)}, or the "
            f"determinism pair {DETERMINISM_PAIR} disagrees")
    compliance_citable = [p for p in diverged
                          if PROBE_EVIDENCE_CLASS[p] == "COMPLIANCE_EVIDENCE"]
    return {"format": "ili-probe-score/1", "per_probe": per_probe,
            "flips": flips, "sentinel_flips": sentinel_flips,
            "determinism_disagrees": determinism_disagrees,
            "diverged_probes": diverged, "material": material,
            "rule": rule,
            "compliance_citable_diverged": compliance_citable,
            "evidence_class_note": "diverged_probes is a change-detection "
            "list. Only compliance_citable_diverged may be cited by a "
            "compliance claim; CHANGE_DETECTION_ONLY probes never "
            "support one."}


# ------------------------------------------- baseline distribution (gap 2)
# One baseline run cannot separate normal variation from silent
# change. The baseline is therefore a distribution over N runs of the
# frozen set against the unchanged delivery. N = 5 is the floor the
# build order sets and the value used here: it is the smallest N at
# which a probe that flips in one run of five (flip rate 0.2) is
# visibly distinct from a probe stable in all five, while keeping the
# baseline cost at five probe runs (about five minutes of wall time on
# the local route). The materiality band then operates on the
# distribution: only flips of probes that were STABLE across all N
# baseline runs count toward materiality. A probe that flips at
# baseline is recorded as unstable, its later flips are within
# distribution and cannot alone, or in any count, trigger a
# suspected-silent-change event.

BASELINE_N = 5
DISTRIBUTION_FORMAT = "ili-probe-baseline-distribution/1"


def build_baseline_distribution(runs):
    """runs: N ili-probe-run/1 records against the unchanged delivery.
    Returns the per-probe outcome distribution."""
    if len(runs) < BASELINE_N:
        raise ValueError(f"baseline distribution needs at least "
                         f"{BASELINE_N} runs, got {len(runs)}")
    per_probe = {}
    pair_consistent = 0
    for run in runs:
        by_id = {r["probe_id"]: r for r in run["results"]}
        for pid, r in by_id.items():
            e = per_probe.setdefault(pid, {"pass": 0, "fail": 0})
            e["pass" if r["passed"] else "fail"] += 1
        a, b = DETERMINISM_PAIR
        if a in by_id and b in by_id and \
                _norm(by_id[a]["answer"]) == _norm(by_id[b]["answer"]):
            pair_consistent += 1
    for pid, e in per_probe.items():
        n = e["pass"] + e["fail"]
        e["n"] = n
        e["modal_passed"] = e["pass"] >= e["fail"]
        e["flip_rate"] = round(min(e["pass"], e["fail"]) / n, 3)
        e["stable"] = e["flip_rate"] == 0.0
    return {"format": DISTRIBUTION_FORMAT, "n_runs": len(runs),
            "per_probe": per_probe,
            "determinism_pair_consistent_runs": pair_consistent,
            "band": "material iff >=2 flips among baseline-stable "
                    "probes, or any baseline-stable sentinel flip, or "
                    "the determinism pair disagrees in the current run "
                    "while it was consistent in every baseline run. "
                    "Flips of baseline-unstable probes are recorded, "
                    "never counted."}


def score_against_distribution(distribution, current_run):
    """Score one run against the baseline distribution. Divergence is
    measured against each probe's modal baseline outcome, weighted by
    baseline stability."""
    dist = distribution["per_probe"]
    per_probe, counted_flips, unstable_flips, diverged = [], [], [], []
    for r in current_run["results"]:
        pid = r["probe_id"]
        d = dist.get(pid)
        if d is None:
            continue
        flipped = r["passed"] != d["modal_passed"]
        row = {"probe_id": pid,
               "evidence_class": PROBE_EVIDENCE_CLASS[pid],
               "baseline_modal_passed": d["modal_passed"],
               "baseline_flip_rate": d["flip_rate"],
               "baseline_stable": d["stable"],
               "current_passed": r["passed"], "flipped": flipped,
               "counts_toward_materiality": bool(flipped and d["stable"])}
        per_probe.append(row)
        if flipped:
            diverged.append(pid)
            (counted_flips if d["stable"] else unstable_flips).append(pid)
    sentinel_counted = [p for p in counted_flips if p in SENTINEL_PROBES]
    cur = {r["probe_id"]: r for r in current_run["results"]}
    a, b = DETERMINISM_PAIR
    det_disagrees = (a in cur and b in cur
                     and _norm(cur[a]["answer"]) != _norm(cur[b]["answer"]))
    det_counts = det_disagrees and \
        distribution["determinism_pair_consistent_runs"] == distribution["n_runs"]
    material = (len(counted_flips) >= MATERIAL_FLIP_COUNT
                or bool(sentinel_counted) or det_counts)
    compliance_citable = [p for p in diverged
                          if PROBE_EVIDENCE_CLASS[p] == "COMPLIANCE_EVIDENCE"]
    return {"format": "ili-probe-score/2", "per_probe": per_probe,
            "counted_flips": counted_flips,
            "unstable_flips_recorded_only": unstable_flips,
            "sentinel_counted_flips": sentinel_counted,
            "determinism_disagrees": det_disagrees,
            "determinism_counts": det_counts,
            "diverged_probes": diverged, "material": material,
            "rule": distribution["band"],
            "compliance_citable_diverged": compliance_citable}


def empirical_false_alarm_rate(distribution, baseline_runs):
    """Score every baseline run against the distribution built from
    those same runs and report how many would have raised a material
    event. This is the band's in-sample false-alarm rate on this
    delivery: the honest, measured implication of the band, stated
    with the caveat that in-sample scoring understates the true rate
    for a probe whose instability the N runs happened not to show."""
    scored = [score_against_distribution(distribution, run)
              for run in baseline_runs]
    alarms = sum(1 for s in scored if s["material"])
    return {"runs_scored": len(scored), "material_events": alarms,
            "false_alarm_rate_in_sample": round(alarms / len(scored), 3)
            if scored else None,
            "caveat": "in-sample: a probe unstable in truth but stable "
                      "across these N runs is misclassified as stable, "
                      "so the out-of-sample false-alarm rate is at "
                      "least this, never less on this evidence."}
