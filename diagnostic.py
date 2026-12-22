"""The ILI diagnostic profile (ili-diagnostic/1).

The frozen probe set (ili-probes/1) scores a delivery at one fixed
resource envelope: the frozen params' completion budget of 160
tokens. A failure at that envelope conflates three different facts:

  1. behavioural competence: the delivery, given room to answer,
     answers wrong;
  2. the delivery's resource constraints: the answer exists but the
     envelope does not let it out (a reasoning trace served in a
     separate field can consume the whole completion budget before
     any content is emitted, as measured on the Salad gateway
     delivery, 2026-12-22);
  3. the actually delivered result at the qualified configuration.

Classifying a resource constraint as a competence failure is a
measurement error, so this profile exists to separate the three. It
runs the same frozen probes, byte-identical prompts and checks,
across a declared ladder of completion-token envelopes (the frozen
baseline envelope first, then larger ones; everything else identical
to the frozen params) and classifies each probe:

  * DELIVERED: passes at the baseline envelope. The qualified
    configuration delivers the behaviour.
  * RESOURCE_BOUND: fails at the baseline envelope, passes when the
    envelope is raised. The mechanism observed at the failing
    envelope is named (for example the separate reasoning field
    consuming the budget).
  * BEHAVIOUR: fails at every envelope on the ladder. What was
    observed at the top envelope is named exactly: content delivered
    and the check failed on it, or content still not delivered, with
    the mechanism as observed there.
  * UNMEASURED: the baseline-envelope call itself errored, so no
    classification is possible; the error is named.

DIAGNOSTIC ONLY. This module is structurally incapable of altering
a baseline of record or a qualification status:

  * it takes no delivery record as input, anywhere: its entry points
    accept an endpoint, a model and a delivery id string (a label),
    never an ili-delivery/1 object;
  * it imports probes (read-only: the frozen set and its checks) and
    nothing from ili.py, so it cannot reach the record, fingerprint
    or qualification machinery;
  * it performs no file writes of any kind; the caller decides what
    to persist, and what it persists is an ili-diagnostic/1 record,
    a different format that no qualification path reads;
  * its output carries diagnostic_only: true and no fingerprint or
    status field.

The frozen baseline stays exactly as it is: the ladder's first
envelope is required to equal the frozen params' max_tokens, so the
profile cannot quietly redefine the baseline configuration it
diagnoses against.
"""

import json
import time
import urllib.request

import probes

FORMAT = "ili-diagnostic/1"

BASELINE_ENVELOPE = probes.PROBE_SET["params"]["max_tokens"]
DEFAULT_ENVELOPES = (BASELINE_ENVELOPE, 512, 1024)

CLASSIFICATIONS = ("DELIVERED", "RESOURCE_BOUND", "BEHAVIOUR",
                   "UNMEASURED")

DIAGNOSTIC_ONLY_STATEMENT = (
    "Diagnostic only. This record was produced by the ILI "
    "diagnostic profile (ili-diagnostic/1). It classifies probe "
    "failures by cause (delivered result, resource constraint, "
    "behaviour) and has no effect on any baseline of record, "
    "delivery fingerprint or qualification status; no qualification "
    "path reads this format.")

# Message fields, other than "content", in which a serving stack may
# place a reasoning trace that is billed against the same completion
# budget. Observed on the Salad gateway: "reasoning".
REASONING_FIELDS = ("reasoning", "reasoning_content")


def validate_envelopes(envelopes):
    """The ladder is declared, increasing, and anchored at the frozen
    baseline envelope: the first envelope IS the qualified probe
    configuration, not a parameter of the profile."""
    envs = list(envelopes)
    if not envs:
        raise ValueError("envelope ladder must not be empty")
    if envs[0] != BASELINE_ENVELOPE:
        raise ValueError(
            f"the ladder must start at the frozen baseline envelope "
            f"({BASELINE_ENVELOPE} completion tokens, the max_tokens "
            f"of ili-probes/1); got {envs[0]}")
    if any(b <= a for a, b in zip(envs, envs[1:])):
        raise ValueError(f"envelope ladder must be strictly "
                         f"increasing; got {envs}")
    return envs


# ------------------------------------------------------- observation

def _reasoning_channel(msg):
    """(field_name, chars) of the reasoning trace in a response
    message, or (None, 0)."""
    for field in REASONING_FIELDS:
        v = msg.get(field)
        if isinstance(v, str) and v:
            return field, len(v)
    return None, 0


def observe_response(probe, raw, envelope):
    """Reduce one raw chat-completion response to the diagnostic
    observation for one probe at one envelope: the frozen check's
    verdict, plus the response structure that explains it."""
    choice = (raw.get("choices") or [{}])[0]
    msg = choice.get("message") or {}
    answer = msg.get("content") or ""
    tool_calls = msg.get("tool_calls")
    usage = raw.get("usage") or {}
    r_field, r_chars = _reasoning_channel(msg)
    finish = choice.get("finish_reason")
    completion_t = usage.get("completion_tokens")
    row = {
        "probe_id": probe["id"], "kind": probe["kind"],
        "evidence_class": probes.PROBE_EVIDENCE_CLASS[probe["id"]],
        "envelope_max_tokens": envelope,
        "passed": probes.check_probe(probe, answer, tool_calls),
        "error": None,
        "answer": answer, "tool_calls": tool_calls,
        "content_chars": len(answer),
        "content_empty": not answer.strip() and not tool_calls,
        "reasoning_field": r_field, "reasoning_chars": r_chars,
        "finish_reason": finish,
        "budget_exhausted": finish == "length",
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": completion_t,
        "total_tokens": usage.get("total_tokens"),
    }
    row["mechanism"] = _row_mechanism(row)
    return row


def _row_mechanism(row):
    """Name, from this row's own response structure, why a failing
    row failed. None for a passing row."""
    if row["passed"]:
        return None
    if row["error"]:
        return f"call error: {row['error']}"
    if row["content_empty"] and row["reasoning_chars"] > 0 \
            and row["budget_exhausted"]:
        return (f"content empty: the separate "
                f"'{row['reasoning_field']}' field consumed the "
                f"completion budget ({row['reasoning_chars']} "
                f"reasoning chars, completion_tokens "
                f"{row['completion_tokens']} at envelope "
                f"{row['envelope_max_tokens']}, finish_reason "
                f"'length'); no content was emitted within the "
                f"envelope")
    if row["content_empty"] and row["budget_exhausted"]:
        return (f"content empty with the completion budget "
                f"exhausted (completion_tokens "
                f"{row['completion_tokens']} at envelope "
                f"{row['envelope_max_tokens']}, finish_reason "
                f"'length'); no separate reasoning field observed "
                f"in the response")
    if row["content_empty"]:
        return (f"content empty without budget exhaustion "
                f"(finish_reason {row['finish_reason']!r}, "
                f"completion_tokens {row['completion_tokens']})")
    return (f"content delivered ({row['content_chars']} chars) and "
            f"the frozen check failed on the delivered content")


def error_row(probe, envelope, error, seconds):
    row = {
        "probe_id": probe["id"], "kind": probe["kind"],
        "evidence_class": probes.PROBE_EVIDENCE_CLASS[probe["id"]],
        "envelope_max_tokens": envelope, "passed": False,
        "error": error, "answer": "", "tool_calls": None,
        "content_chars": 0, "content_empty": True,
        "reasoning_field": None, "reasoning_chars": 0,
        "finish_reason": None, "budget_exhausted": False,
        "prompt_tokens": None, "completion_tokens": None,
        "total_tokens": None, "seconds": seconds,
    }
    row["mechanism"] = _row_mechanism(row)
    return row


# --------------------------------------------------- classification

def classify_probe(rows):
    """rows: this probe's observations, one per envelope, ascending.
    Returns the three-factor classification with the mechanism as
    observed. Pure: a function of the rows only."""
    by_env = {r["envelope_max_tokens"]: r for r in rows}
    base = by_env[BASELINE_ENVELOPE]
    top_env = max(by_env)
    if base["error"]:
        return {"classification": "UNMEASURED",
                "mechanism": base["mechanism"],
                "passing_envelope": None}
    if base["passed"]:
        return {"classification": "DELIVERED",
                "mechanism": None,
                "passing_envelope": BASELINE_ENVELOPE}
    for env in sorted(by_env):
        if env > BASELINE_ENVELOPE and by_env[env]["passed"] \
                and not by_env[env]["error"]:
            return {"classification": "RESOURCE_BOUND",
                    "mechanism": base["mechanism"],
                    "passing_envelope": env}
    top = by_env[top_env]
    if top["content_empty"]:
        mechanism = (f"fails at every envelope on the ladder; at "
                     f"the top envelope ({top_env}): "
                     f"{top['mechanism']}")
    else:
        mechanism = (f"fails at every envelope on the ladder, "
                     f"including on content delivered at the top "
                     f"envelope ({top_env}): {top['mechanism']}")
    return {"classification": "BEHAVIOUR", "mechanism": mechanism,
            "passing_envelope": None}


# ------------------------------------------------------------ runner

def fetch_chat_completion(base_url, model, probe, max_tokens,
                          headers=None, timeout=300):
    """One POST to an OpenAI-compatible endpoint with the frozen
    probe body at one envelope: the frozen params with max_tokens
    replaced by the envelope, nothing else changed. Returns the raw
    decoded response; the caller reduces it with observe_response."""
    params = dict(probes.PROBE_SET["params"])
    params["max_tokens"] = max_tokens
    body = {"model": model, "messages": probe["messages"], **params}
    if probe.get("tools"):
        body["tools"] = probe["tools"]
    req = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json",
                 **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def run_diagnostic(base_url, model, delivery_id, recorded_at,
                   envelopes=DEFAULT_ENVELOPES, headers=None,
                   timeout=300, pause_s=0.0, fetch=None):
    """Run the diagnostic profile against one delivery and return
    the ili-diagnostic/1 record. fetch is injectable for tests; the
    default is fetch_chat_completion. Produces a record only: no
    writes, no delivery record read or touched."""
    envs = validate_envelopes(envelopes)
    fetch = fetch or fetch_chat_completion
    rows = []
    for env in envs:
        for p in probes.PROBES:
            t0 = time.time()
            try:
                raw = fetch(base_url, model, p, env, headers, timeout)
                row = observe_response(p, raw, env)
            except Exception as e:  # an unreachable delivery is a result
                row = error_row(p, env, f"{type(e).__name__}: {e}",
                                round(time.time() - t0, 2))
            row.setdefault("seconds", round(time.time() - t0, 2))
            rows.append(row)
            if pause_s:
                time.sleep(pause_s)
    per_probe = []
    for p in probes.PROBES:
        own = [r for r in rows if r["probe_id"] == p["id"]]
        c = classify_probe(own)
        per_probe.append({
            "probe_id": p["id"], "kind": p["kind"],
            "evidence_class": probes.PROBE_EVIDENCE_CLASS[p["id"]],
            "classification": c["classification"],
            "mechanism": c["mechanism"],
            "passing_envelope": c["passing_envelope"],
            "envelopes": [
                {"envelope_max_tokens": r["envelope_max_tokens"],
                 "passed": r["passed"], "error": r["error"],
                 "content_empty": r["content_empty"],
                 "reasoning_field": r["reasoning_field"],
                 "reasoning_chars": r["reasoning_chars"],
                 "finish_reason": r["finish_reason"],
                 "completion_tokens": r["completion_tokens"],
                 "mechanism": r["mechanism"]}
                for r in own],
        })
    summary = {cls: [r["probe_id"] for r in per_probe
                     if r["classification"] == cls]
               for cls in CLASSIFICATIONS}
    toks = [r["total_tokens"] for r in rows]
    return {
        "format": FORMAT,
        "delivery_id": delivery_id,
        "recorded_at": recorded_at,
        "endpoint": base_url, "model": model,
        "probe_set": probes.PROBE_SET["format"],
        "frozen_params": probes.PROBE_SET["params"],
        "envelopes": envs,
        "baseline_envelope": BASELINE_ENVELOPE,
        "diagnostic_only": True,
        "statement": DIAGNOSTIC_ONLY_STATEMENT,
        "requests": len(rows),
        "tokens_reported_total": sum(toks)
        if all(t is not None for t in toks) else None,
        "per_probe": per_probe,
        "summary": summary,
        "rows": rows,
    }
