"""Intelligence Accounting integration for ILI cost lines (gap 4,
step 7b). Converts ILI cost lines and requalification tasks into IA
consumption postings in the nsolland/intelligence-accounting ia.py
form, with the delivery fingerprint as the posting's reference.

Mapping, ILI line -> IA consumption field:
  tokens                -> tokens
  local_compute_seconds -> compute_seconds
  cash_usd              -> cost_minor (USD minor units, cents)
  wall_seconds          -> carried in the posting note; IA has no
                           wall-clock field, and wall time must not be
                           silently folded into compute_seconds, which
                           is the delivery's own compute.
A NOT MEASURED line becomes null, which is IA's own convention: the
statement then reports the field as not measured with the recorded
partial, instead of booking an invented zero.
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import ili


def _num_or_none(v):
    return None if v == ili.NOT_MEASURED else v


def consumption_posting(mission, cost_lines, fingerprint, runs=1):
    cash = _num_or_none(cost_lines["cash_usd"])
    return {
        "type": "consumption",
        "mission": mission,
        "runs": runs,
        "tokens": _num_or_none(cost_lines["tokens"]),
        "compute_seconds": _num_or_none(
            cost_lines["local_compute_seconds"]),
        "energy_joules": None,
        "human_seconds": None,
        "cost_minor": None if cash is None else round(cash * 100),
        "reference_fingerprint": fingerprint,
        "note": "ILI cost lines; wall_seconds=%s booked as wall time "
                "in the note only (IA has no wall-clock field)"
                % cost_lines["wall_seconds"],
    }


def postings_for_tasks(tasks):
    """One Consumed posting per requalification task, referenced by
    the delivery fingerprint the task was emitted against."""
    out = []
    for t in tasks:
        b = t["ia_booking"]
        out.append(consumption_posting(
            mission="ili-requalification:" + t["delivery_id"],
            cost_lines=b["cost_lines"],
            fingerprint=b["reference_fingerprint"]))
    return out


def postings_for_probe_runs(delivery_id, fingerprint, run_cost_lines):
    """One Consumed posting aggregating a set of probe runs (e.g. a
    baseline distribution) for one delivery."""
    wall = round(sum(c["wall_seconds"] for c in run_cost_lines), 2)
    toks = [c["tokens"] for c in run_cost_lines]
    tokens = (sum(toks) if all(t != ili.NOT_MEASURED for t in toks)
              else ili.NOT_MEASURED)
    comp = [c["local_compute_seconds"] for c in run_cost_lines]
    compute = (sum(comp) if all(c != ili.NOT_MEASURED for c in comp)
               else ili.NOT_MEASURED)
    cash = [c["cash_usd"] for c in run_cost_lines]
    cash_v = (sum(cash) if all(c != ili.NOT_MEASURED for c in cash)
              else ili.NOT_MEASURED)
    agg = ili.make_cost_lines(wall, tokens, compute, cash_v)
    return [consumption_posting(
        mission="ili-probe-runs:" + delivery_id, cost_lines=agg,
        fingerprint=fingerprint, runs=len(run_cost_lines))]


if __name__ == "__main__":
    print(json.dumps({"postings": []}, indent=1))
