#!/usr/bin/env python3
"""Run the ILI diagnostic profile (ili-diagnostic/1) against REHT's
local delivery on reht-vps (llama.cpp, Qwen3-VL-2B-Instruct at
127.0.0.1:8082), as the contrast case to the Salad gateway run: the
same frozen probes across the same envelope ladder, on a delivery
whose harness is self-controlled and serves no separate reasoning
field. Diagnostic only: the qualified baseline record and its
distribution are not touched.

This script runs ON REHT-VPS. No credentials are involved.

Output (in the working directory on the VPS):
  diagnostic-local.json  (ili-diagnostic-run/1 wrapper)
"""
import json
import sys
import urllib.request

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import diagnostic  # noqa: E402

HERE = __file__.rsplit("/", 1)[0]
BASE_URL = "http://127.0.0.1:8082/v1"
DELIVERY_ID = "reht-vps-local-qwen3vl-2b"
DATE = "2026-12-22"


def served_model():
    with urllib.request.urlopen(BASE_URL + "/models",
                                timeout=20) as r:
        return json.loads(r.read())["data"][0]["id"]


def main():
    model = served_model()
    rec = diagnostic.run_diagnostic(
        BASE_URL, model, DELIVERY_ID, DATE, timeout=300)
    out = {
        "format": "ili-diagnostic-run/1",
        "delivery_id": DELIVERY_ID, "date": DATE,
        "diagnostic": rec,
        "accounting": {
            "requests": rec["requests"],
            "tokens_reported_total": rec["tokens_reported_total"],
            "cash_usd_priced": 0,
            "pricing": "local self-controlled delivery on "
                       "reht-vps; no cash cost",
        },
    }
    with open(f"{HERE}/diagnostic-local.json", "w",
              encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    for r in rec["per_probe"]:
        print(f"{r['probe_id']}: {r['classification']}"
              + (f" (passes at {r['passing_envelope']})"
                 if r["passing_envelope"] else "")
              + (f" -- {r['mechanism']}" if r["mechanism"] else ""))
    print("summary:", json.dumps(rec["summary"]))
    print(f"model {model}, requests {rec['requests']}")


if __name__ == "__main__":
    main()
