"""ILI baseline-distribution collector for the VPS-local delivery.
Runs the single-run collector (/tmp/ili_probe_once.py, a copy of
probe_run_vps.py) N times against the unchanged delivery and prints
all N raw collections between markers. Checks stay in the local
probes.py; this collects raw answers only."""
import json
import subprocess
import sys

N = 5
outs = []
for i in range(N):
    r = subprocess.run([sys.executable, "/tmp/ili_probe_once.py"],
                       capture_output=True, text=True, timeout=1500)
    seg = r.stdout.split("ILI_RESULT_BEGIN")[1].split("ILI_RESULT_END")[0]
    outs.append(json.loads(seg))
    print(f"run {i + 1}/{N} collected", flush=True)
print("ILI_DIST_BEGIN")
print(json.dumps(outs))
print("ILI_DIST_END")
