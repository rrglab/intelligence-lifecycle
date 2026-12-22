# Intelligence Lifecycle Intelligence (ILI)

**Status: EXPERIMENTAL, NOT QUALIFIED.**

ILI makes the whole intelligence delivery the qualification object, not
the model alone. A delivery is nine dimensions: model, harness, system
instructions, tools, context processing, memory, accumulated competence,
economics, and requalification. A delivery is QUALIFIED only under the
exact fingerprint it was qualified with, and only with independent
qualification evidence attached (the battery run that qualified it,
produced by someone other than the delivery record itself, bound to
that fingerprint). Any change in any dimension produces a new
fingerprint and returns the delivery to NOT QUALIFIED until it is
requalified. No silent material behaviour change in a qualified
delivery: where a provider's harness cannot be version-read, the
instrument's grip is behavioural, a frozen probe set scored against a
baseline distribution over repeated runs.

## What the instrument can and cannot see

Every value in a delivery record carries one of three sources, enforced
in code:

* **self-controlled**: we hold the value and can re-measure it.
* **provider-declared**: the provider states it; we record the claim,
  not a verification.
* **observed-only**: all we have is behaviour, through the probes.

On REHT's own local route all nine dimensions are self-controlled.
Against a provider delivery the same form degrades honestly: model and
economics become provider-declared; harness, system instructions and
context processing become observed-only, with the probes as the only
grip; only requalification stays fully ours. Probe results carry an
evidence class: CHANGE_DETECTION_ONLY results support change claims
only, and a compliance claim may cite only COMPLIANCE_EVIDENCE probes.
Eleven probes sample behaviour; they do not cover it. A
suspected-silent-change event can say that behaviour moved, never
which hidden dimension moved it.

## Contents

* `ili.py`, `probes.py`, `probes.json`: the instrument (delivery
  record, fingerprint, change classes, qualification evidence gate,
  cost lines, behavioural probes, baseline distribution).
* `test_ili.py`, `test_ili_qualification.py`: the test suites.
* `baseline/`: the qualified record for REHT's local Qwen3-VL-2B
  delivery on reht-vps, its qualification evidence and qualification
  object.
* `qualification/`: the baseline distribution (N=5), the nine-dimension
  change-injection results, the external-delivery attempts with exact
  blockers, and the Intelligence Accounting postings.
* `integration/`: the JevRouter delivery-qualification integration
  (landed in the operative JevRouter checkout) and its tests.
* `institution/`: the 12-month Intelligence Lifecycle Agreement, the
  provider scorecard, and the CEO one-pager.
* `REPORT.html`, `QUALIFICATION.html`: the build report and the
  qualification report.

## Licence

Apache 2.0. Copyright 2026 REHT Research Group.

REHT Research Group: https://reht.dev
