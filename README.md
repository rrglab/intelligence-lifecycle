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

## The diagnostic profile

A probe failure at the frozen envelope conflates three different
facts: behavioural competence (given room to answer, the delivery
answers wrong), the delivery's resource constraints (the answer
exists but the envelope does not let it out), and the actually
delivered result at the qualified configuration. The Salad gateway
baseline made the conflation concrete: Qwen3.5-9B is served with a
separate `reasoning` field whose trace consumes the frozen 160-token
completion budget before any content is emitted, so nine of eleven
probes failed deterministically without the named behaviour ever
being reached. Classifying that as competence failure would be a
measurement error.

`diagnostic.py` (format `ili-diagnostic/2`) separates the three. It
runs the same frozen probes, byte-identical prompts and checks,
across a declared ladder of completion-token envelopes anchored at
the frozen baseline envelope (160, then 512, then 1024; everything
else identical), and classifies each probe:

* **DELIVERED**: passes at the baseline envelope.
* **RESOURCE_BOUND**: fails at the baseline envelope, passes when
  the envelope is raised (demonstrated delivery at the higher
  envelope); the mechanism observed at the failing envelope is
  named (for example the reasoning field consuming the budget,
  detected from the response structure).
* **BEHAVIOUR_CONTENT**: fails at every envelope, and content was
  delivered at at least one envelope: the delivered content itself
  fails the check. The only class that documents a failure of
  delivered content.
* **NON_DELIVERY**: fails at every envelope, and no content was
  delivered at any envelope. Missing delivery is not evidence of
  missing competence (ENTP: evidence does not transfer between
  dimensions), so the classification records only the observed
  non-delivery. A mechanism offered for it is carried in a separate
  `mechanism_hypothesis` field, marked as hypothesis; that the
  probe would pass above the ladder's top envelope is not
  demonstrated and is not implied.
* **UNMEASURED**: the baseline-envelope call itself errored.

The /2 taxonomy (2026-12-22) splits the single BEHAVIOUR class of
`ili-diagnostic/1`, which conflated delivered content failing with
content never being delivered. The first runs were re-issued under
/2 by reclassifying their stored rows (no new provider calls; the
recorded observations are unchanged), and the /1 records are
preserved under `qualification/superseded/` with a superseded-by
pointer. The profile is diagnostic only, and that is enforced
structurally, not by convention: it takes no delivery record as
input, imports nothing from `ili.py`, performs no file writes, and
emits a format no qualification path reads. It cannot alter a
baseline of record or a qualification status; the frozen baseline
stays exactly as it is, and the ladder's first envelope is required
to equal it. First runs (2026-12-22, in
`qualification/diagnostic-salad.json` and
`qualification/diagnostic-local.json`): on Salad, P-02 and P-06 are
DELIVERED, five probes are RESOURCE_BOUND (they pass at 512), and
four (P-03, P-05, P-08, P-10) are NON_DELIVERY: no content was
delivered at any envelope on the ladder, their reasoning traces
growing past even the 1024-token envelope; the reasoning-budget
mechanism is recorded as a hypothesis, and delivery above 1024 is
not demonstrated. None of the nine Salad failures is a failure of
delivered content. On the local delivery the same profile shows no
resource binding at all: nine probes DELIVERED, and the two known
baseline failures (P-08, P-10) are BEHAVIOUR_CONTENT, failing on
content actually delivered at every envelope, which is what a
behavioural failure looks like when it is one.

## Adopted context contract

`context_contract.py` is the memory and activation substrate for the
ILI `memory` dimension. It adopts the useful mechanics identified in the
Second Brain for AI review, but keeps them subordinate to REHT's evidence
and qualification gates:

* status lifecycle: `canonical`, `draft`, `deprecated`;
* temporal validity with explicit `valid_from`, `valid_until` and `as_of`;
* quarantine before recall for instruction-like or reserved content;
* personal/shared workspace isolation;
* explicit graph-edge provenance: `explicit`, `inferred`, `system`;
* deterministic, bounded prompt capsules with fixed slots, duplicate-slot
  refusal and a SHA-256 of the projected text.

A capsule is a deterministic context projection, not qualification evidence.
A canonical item is eligible for activation, not thereby independently
verified competence. The module is covered by `test_context_contract.py`.
## Contents

* `context_contract.py`: adopted context lifecycle, quarantine, workspace,
  provenance and deterministic capsule projection.
* `test_context_contract.py`: tests for the adopted context contract.
* `ili.py`, `probes.py`, `probes.json`: the instrument (delivery
  record, fingerprint, change classes, qualification evidence gate,
  cost lines, behavioural probes, baseline distribution).
* `diagnostic.py`: the diagnostic profile (three-factor probe
  classification across a resource-envelope ladder; diagnostic
  only, structurally incapable of altering a record).
* `test_ili.py`, `test_ili_qualification.py`,
  `test_ili_diagnostic.py`: the test suites.
* `baseline/`: the qualified record for REHT's local Qwen3-VL-2B
  delivery on reht-vps, its qualification evidence and qualification
  object.
* `qualification/`: the baseline distribution (N=5), the nine-dimension
  change-injection results, the external-delivery attempts with exact
  blockers, the Intelligence Accounting postings, and the
  diagnostic-profile runs against the Salad and local deliveries
  (`run_diagnostic_salad.py`, `run_diagnostic_local.py` are the
  runners), with the superseded `ili-diagnostic/1` records
  preserved under `qualification/superseded/`.
* `integration/`: the JevRouter delivery-qualification integration
  (landed in the operative JevRouter checkout) and its tests.
* `institution/`: the 12-month Intelligence Lifecycle Agreement, the
  provider scorecard, and the CEO one-pager.
* `REPORT.html`, `QUALIFICATION.html`: the build report and the
  qualification report.

## Licence

Apache 2.0. Copyright 2026 REHT Research Group.

REHT Research Group: https://reht.dev
