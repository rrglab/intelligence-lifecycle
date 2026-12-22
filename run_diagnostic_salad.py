#!/usr/bin/env python3
"""Run the ILI diagnostic profile (ili-diagnostic/2) against the
Salad AI Gateway delivery for qwen3.5-9b: the frozen probes across
the envelope ladder 160 / 512 / 1024, classifying each probe as
DELIVERED, RESOURCE_BOUND, BEHAVIOUR_CONTENT, NON_DELIVERY or
UNMEASURED. Diagnostic only: it cannot and does not touch the
delivery record or the baseline of record
(qualification/salad-distribution.json).

Spend: njål's standing permission, 2026-12-22 (runs under USD 20 on
the Salad organisation balance need no per-run approval). Expected
cost is well under USD 0.01 at the published qwen3.5-9b rates.

This script runs ON ACER. The Salad gateway key is read in place
from /home/njaal/.env into this process only; the value is never
printed, logged, copied or written to any output file.

Output (in the working directory on Acer):
  diagnostic-salad.json  (ili-diagnostic-run/2 wrapper: the
  ili-diagnostic/2 record plus measured run accounting)
"""
import json
import sys

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import diagnostic  # noqa: E402

HERE = __file__.rsplit("/", 1)[0]
BASE_URL = "https://ai.salad.cloud/v1"
MODEL = "qwen3.5-9b"
DELIVERY_ID = "salad-ai-gateway-qwen3.5-9b"
DATE = "2026-12-22"
ENV_PATH = "/home/njaal/.env"
KEY_VAR = "SALAD_AI_GATEWAY_API_KEY"
RATE_IN = 0.07 / 1_000_000
RATE_OUT = 0.23 / 1_000_000


def load_key():
    with open(ENV_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith(KEY_VAR + "="):
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if v:
                    return v
    raise SystemExit(f"{KEY_VAR} not found in {ENV_PATH}")


def main():
    headers = {"Authorization": f"Bearer {load_key()}"}
    rec = diagnostic.run_diagnostic(
        BASE_URL, MODEL, DELIVERY_ID, DATE,
        headers=headers, timeout=300, pause_s=1.0)
    rows = rec["rows"]
    prompt_t = sum(r["prompt_tokens"] or 0 for r in rows)
    completion_t = sum(r["completion_tokens"] or 0 for r in rows)
    tokens_complete = all(r["total_tokens"] is not None for r in rows)
    cash = round(prompt_t * RATE_IN + completion_t * RATE_OUT, 6)
    out = {
        "format": "ili-diagnostic-run/2",
        "delivery_id": DELIVERY_ID, "date": DATE,
        "diagnostic": rec,
        "accounting": {
            "requests": rec["requests"],
            "prompt_tokens": prompt_t,
            "completion_tokens": completion_t,
            "tokens_reported_total": rec["tokens_reported_total"],
            "tokens_complete": tokens_complete,
            "cash_usd_priced": cash,
            "pricing": "measured gateway-reported tokens at "
                       "Salad's published qwen3.5-9b rates (input "
                       "USD 0.07/M, output USD 0.23/M, "
                       "docs.salad.com/ai-gateway/reference/pricing, "
                       "updated 2026-12-02)",
            "spend_authority": "njål's standing Salad permission, "
                               "2026-12-22: runs under USD 20 need "
                               "no per-run approval",
        },
    }
    with open(f"{HERE}/diagnostic-salad.json", "w",
              encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    for r in rec["per_probe"]:
        print(f"{r['probe_id']}: {r['classification']}"
              + (f" (passes at {r['passing_envelope']})"
                 if r["passing_envelope"] else "")
              + (f" -- {r['mechanism']}" if r["mechanism"] else ""))
    print("summary:", json.dumps(rec["summary"]))
    print(f"requests {rec['requests']}, prompt {prompt_t}, "
          f"completion {completion_t}, cash USD {cash}")


if __name__ == "__main__":
    main()
