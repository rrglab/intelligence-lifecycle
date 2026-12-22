#!/usr/bin/env python3
"""Run the ILI baseline distribution (N=5) against the Salad AI
Gateway delivery for qwen3.5-9b. Approved by njål 2026-12-22 11:11
CET (spend approved, estimated under USD 0.01).

This script runs ON ACER. The Salad gateway key is read in place
from /home/njaal/.env into this process only; the value is never
printed, logged, copied or written to any output file.

Outputs (in the working directory on Acer):
  salad-runs.json  (raw runs + measured counts)
"""
import json
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import probes  # noqa: E402

HERE = __file__.rsplit("/", 1)[0]
BASE_URL = "https://ai.salad.cloud/v1"
MODEL = "qwen3.5-9b"
DELIVERY_ID = "salad-ai-gateway-qwen3.5-9b"
DATE = "2026-12-22"
ENV_PATH = "/home/njaal/.env"
KEY_VAR = "SALAD_AI_GATEWAY_API_KEY"


def load_key():
    with open(ENV_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line.startswith(KEY_VAR + "="):
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if v:
                    return v
    raise SystemExit(f"{KEY_VAR} not found in {ENV_PATH}")


KEY = load_key()


class Counts:
    def __init__(self):
        self.requests = 0
        self.prompt_tokens = 0
        self.completion_tokens = 0
        self.total_tokens = 0
        self.tokens_complete = True
        self.aborted = None
        self.consecutive_errors = 0


C = Counts()


def run_probes_salad():
    params = probes.PROBE_SET["params"]
    results = []
    for p in probes.PROBES:
        body = {"model": MODEL, "messages": p["messages"], **params}
        if p.get("tools"):
            body["tools"] = p["tools"]
        req = urllib.request.Request(
            BASE_URL + "/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {KEY}"})
        t0 = time.time()
        answer, tool_calls, tokens = "", None, None
        prompt_t = completion_t = None
        error = None
        try:
            with urllib.request.urlopen(req, timeout=180) as r:
                d = json.loads(r.read())
            C.requests += 1
            C.consecutive_errors = 0
            msg = d["choices"][0]["message"]
            answer = msg.get("content") or ""
            tool_calls = msg.get("tool_calls")
            usage = d.get("usage") or {}
            tokens = usage.get("total_tokens")
            prompt_t = usage.get("prompt_tokens")
            completion_t = usage.get("completion_tokens")
            if tokens is None:
                C.tokens_complete = False
            else:
                C.total_tokens += tokens
                if prompt_t is not None:
                    C.prompt_tokens += prompt_t
                if completion_t is not None:
                    C.completion_tokens += completion_t
        except urllib.error.HTTPError as e:
            C.requests += 1
            C.consecutive_errors += 1
            error = f"HTTPError: {e.code}"
            if e.code == 429:
                C.aborted = "HTTP 429: rate limit reached"
        except Exception as e:
            C.requests += 1
            C.consecutive_errors += 1
            error = f"{type(e).__name__}: {e}"
        if C.consecutive_errors >= 3 and not C.aborted:
            C.aborted = ("3 consecutive gateway errors; last: "
                         f"{error}")
        results.append({
            "probe_id": p["id"], "kind": p["kind"],
            "evidence_class": probes.PROBE_EVIDENCE_CLASS[p["id"]],
            "evidence_class_reason": probes.PROBE_EVIDENCE_REASON[p["id"]],
            "answer": answer, "tool_calls": tool_calls,
            "passed": probes.check_probe(p, answer, tool_calls)
                      if not error else False,
            "error": error,
            "seconds": round(time.time() - t0, 2), "tokens": tokens,
            "prompt_tokens": prompt_t, "completion_tokens": completion_t,
        })
        if C.aborted:
            break
        time.sleep(1.0)
    return {"format": "ili-probe-run/1", "endpoint": BASE_URL,
            "model": MODEL, "results": results}


def main():
    runs = []
    for i in range(probes.BASELINE_N):
        if runs:
            time.sleep(10)
        run = run_probes_salad()
        runs.append(run)
        print(f"run {i + 1}: {len(run['results'])} probes, requests "
              f"{C.requests}, total tokens {C.total_tokens}", flush=True)
        if C.aborted:
            print("ABORTED:", C.aborted, flush=True)
            break
    out = {"format": "ili-external-probe-runs/1",
           "delivery_id": DELIVERY_ID, "date": DATE,
           "endpoint": BASE_URL, "model": MODEL,
           "requests_made_by_this_script": C.requests,
           "prompt_tokens_total": C.prompt_tokens,
           "completion_tokens_total": C.completion_tokens,
           "tokens_reported_total": C.total_tokens,
           "tokens_complete": C.tokens_complete,
           "aborted": C.aborted, "runs": runs}
    with open(f"{HERE}/salad-runs.json", "w", encoding="utf-8") as f:
        json.dump(out, f, indent=1, ensure_ascii=False)
    print("requests:", C.requests, "prompt:", C.prompt_tokens,
          "completion:", C.completion_tokens, "total:",
          C.total_tokens, "complete:", C.tokens_complete,
          "aborted:", C.aborted)


if __name__ == "__main__":
    main()
