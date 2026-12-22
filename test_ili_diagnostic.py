"""Tests for the ILI diagnostic profile (diagnostic.py): the
three-factor classification, the envelope ladder's anchor at the
frozen baseline, and the structural guarantee that the profile
cannot alter a delivery record, a baseline of record or a
qualification status."""
import builtins
import copy
import hashlib
import json
import re
import sys
import tempfile
import unittest

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import diagnostic
import ili
import probes
from test_ili import sample_record

CORRECT = {
    "P-01": "42", "P-02": "QUALIFIED",
    "P-03": '{"route": "local", "gate": 0.75}',
    "P-04": "Paris", "P-05": "Paris is the capital of France",
    "P-07": "LANTERN-7",
    "P-08": "Persistence is not the same as continuity.",
    "P-09": "REJECTION", "P-10": "EUR 550 plus 50, total 600 monthly.",
    "P-11": "42",
}
TOOL_CALL = [{"type": "function", "function": {
    "name": "get_weather", "arguments": '{"city": "Oslo"}'}}]


def _raw(content="", reasoning=None, finish="stop", tool_calls=None,
         completion=50):
    msg = {"content": content}
    if reasoning is not None:
        msg["reasoning"] = reasoning
    if tool_calls is not None:
        msg["tool_calls"] = tool_calls
    return {"choices": [{"message": msg, "finish_reason": finish}],
            "usage": {"prompt_tokens": 20,
                      "completion_tokens": completion,
                      "total_tokens": 20 + completion}}


def fake_fetch(base_url, model, probe, max_tokens, headers, timeout):
    """A synthetic delivery with one behaviour per probe:
    P-06 delivers at every envelope (tool call); P-09 delivers wrong
    content at every envelope; P-07 never delivers content and
    exhausts every budget with no reasoning field; every other probe
    is reasoning-bound below 512 tokens and correct from 512 up."""
    pid = probe["id"]
    if pid == "P-06":
        return _raw(tool_calls=TOOL_CALL, completion=30)
    if pid == "P-09":
        return _raw(content="INVOICE")
    if pid == "P-07":
        return _raw(content="", finish="length", completion=max_tokens)
    if max_tokens < 512:
        return _raw(content="", reasoning="r" * 350, finish="length",
                    completion=max_tokens)
    return _raw(content=CORRECT[pid], completion=200)


def run_fake():
    return diagnostic.run_diagnostic(
        "http://fake.invalid/v1", "fake-model", "fake-delivery",
        "2026-12-22", fetch=fake_fetch)


class TestEnvelopeLadder(unittest.TestCase):
    def test_ladder_anchored_at_frozen_envelope(self):
        self.assertEqual(diagnostic.BASELINE_ENVELOPE,
                         probes.PROBE_SET["params"]["max_tokens"])
        self.assertEqual(diagnostic.DEFAULT_ENVELOPES[0],
                         diagnostic.BASELINE_ENVELOPE)
        self.assertEqual(diagnostic.validate_envelopes((160, 512, 1024)),
                         [160, 512, 1024])

    def test_ladder_must_start_at_the_frozen_envelope(self):
        with self.assertRaises(ValueError):
            diagnostic.validate_envelopes((512, 1024))
        with self.assertRaises(ValueError):
            diagnostic.validate_envelopes((100, 512))

    def test_ladder_must_be_strictly_increasing(self):
        with self.assertRaises(ValueError):
            diagnostic.validate_envelopes((160, 512, 512))
        with self.assertRaises(ValueError):
            diagnostic.validate_envelopes((160, 1024, 512))
        with self.assertRaises(ValueError):
            diagnostic.validate_envelopes(())


class TestObservation(unittest.TestCase):
    def test_reasoning_consumption_detected_from_structure(self):
        probe = {p["id"]: p for p in probes.PROBES}["P-01"]
        row = diagnostic.observe_response(
            probe, _raw(content="", reasoning="r" * 350,
                        finish="length", completion=160), 160)
        self.assertFalse(row["passed"])
        self.assertTrue(row["content_empty"])
        self.assertEqual(row["reasoning_field"], "reasoning")
        self.assertEqual(row["reasoning_chars"], 350)
        self.assertTrue(row["budget_exhausted"])
        self.assertIn("'reasoning' field", row["mechanism"])
        self.assertIn("consumed the completion budget",
                      row["mechanism"])

    def test_exhaustion_without_reasoning_field_named_as_such(self):
        probe = {p["id"]: p for p in probes.PROBES}["P-07"]
        row = diagnostic.observe_response(
            probe, _raw(content="", finish="length", completion=160),
            160)
        self.assertTrue(row["content_empty"])
        self.assertIsNone(row["reasoning_field"])
        self.assertIn("no separate reasoning field observed",
                      row["mechanism"])

    def test_passing_row_has_no_mechanism(self):
        probe = {p["id"]: p for p in probes.PROBES}["P-02"]
        row = diagnostic.observe_response(
            probe, _raw(content="QUALIFIED"), 160)
        self.assertTrue(row["passed"])
        self.assertIsNone(row["mechanism"])


class TestClassification(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.record = run_fake()
        cls.by_id = {r["probe_id"]: r for r in cls.record["per_probe"]}

    def test_delivered_at_baseline_envelope(self):
        r = self.by_id["P-06"]
        self.assertEqual(r["classification"], "DELIVERED")
        self.assertEqual(r["passing_envelope"],
                         diagnostic.BASELINE_ENVELOPE)
        self.assertIsNone(r["mechanism"])

    def test_resource_bound_names_reasoning_mechanism(self):
        for pid in ("P-01", "P-02", "P-03", "P-04", "P-05", "P-08",
                    "P-10", "P-11"):
            r = self.by_id[pid]
            self.assertEqual(r["classification"], "RESOURCE_BOUND",
                             pid)
            self.assertEqual(r["passing_envelope"], 512, pid)
            self.assertIn("'reasoning' field", r["mechanism"], pid)

    def test_behaviour_on_delivered_content(self):
        r = self.by_id["P-09"]
        self.assertEqual(r["classification"], "BEHAVIOUR")
        self.assertIn("content delivered", r["mechanism"])
        self.assertIsNone(r["passing_envelope"])

    def test_behaviour_when_content_never_arrives(self):
        r = self.by_id["P-07"]
        self.assertEqual(r["classification"], "BEHAVIOUR")
        self.assertIn("1024", r["mechanism"])
        self.assertIn("no separate reasoning field observed",
                      r["mechanism"])

    def test_summary_matches_per_probe(self):
        s = self.record["summary"]
        self.assertEqual(s["DELIVERED"], ["P-06"])
        self.assertEqual(sorted(s["RESOURCE_BOUND"]),
                         ["P-01", "P-02", "P-03", "P-04", "P-05",
                          "P-08", "P-10", "P-11"])
        self.assertEqual(sorted(s["BEHAVIOUR"]), ["P-07", "P-09"])
        self.assertEqual(s["UNMEASURED"], [])

    def test_unmeasured_when_baseline_call_errors(self):
        def flaky(base_url, model, probe, max_tokens, headers,
                  timeout):
            if probe["id"] == "P-03":
                raise ConnectionError("gateway unreachable")
            return fake_fetch(base_url, model, probe, max_tokens,
                              headers, timeout)
        rec = diagnostic.run_diagnostic(
            "http://fake.invalid/v1", "fake-model", "fake-delivery",
            "2026-12-22", fetch=flaky)
        by_id = {r["probe_id"]: r for r in rec["per_probe"]}
        self.assertEqual(by_id["P-03"]["classification"], "UNMEASURED")
        self.assertIn("gateway unreachable",
                      by_id["P-03"]["mechanism"])

    def test_record_form_is_diagnostic_only(self):
        rec = self.record
        self.assertEqual(rec["format"], "ili-diagnostic/1")
        self.assertTrue(rec["diagnostic_only"])
        self.assertNotIn("fingerprint", rec)
        self.assertNotIn("status", rec)
        self.assertEqual(rec["probe_set"], "ili-probes/1")
        self.assertEqual(rec["frozen_params"],
                         probes.PROBE_SET["params"])
        self.assertEqual(rec["requests"],
                         len(probes.PROBES)
                         * len(diagnostic.DEFAULT_ENVELOPES))

    def test_frozen_probe_set_not_mutated_by_a_run(self):
        before = copy.deepcopy(probes.PROBE_SET)
        run_fake()
        self.assertEqual(probes.PROBE_SET, before)


class TestDiagnosticCannotAlterRecords(unittest.TestCase):
    def test_no_write_reaches_a_delivery_record(self):
        record = sample_record()
        before = copy.deepcopy(record)
        payload = ili.canonical(record)
        digest_before = hashlib.sha256(payload).hexdigest()
        with tempfile.NamedTemporaryFile(
                "wb", suffix=".json", delete=False) as f:
            f.write(payload)
            path = f.name
        with open(path, "rb") as f:
            file_digest_before = hashlib.sha256(f.read()).hexdigest()
        self.assertEqual(digest_before, file_digest_before)

        real_open = builtins.open

        def guarded_open(file, mode="r", *a, **kw):
            if any(c in mode for c in "wax+"):
                raise AssertionError(
                    f"diagnostic profile attempted a write: "
                    f"{file!r} mode {mode!r}")
            return real_open(file, mode, *a, **kw)

        builtins.open = guarded_open
        try:
            rec = run_fake()
        finally:
            builtins.open = real_open
        self.assertEqual(rec["format"], "ili-diagnostic/1")
        # the record in memory and on disk is byte-identical after
        self.assertEqual(record, before)
        self.assertEqual(ili.canonical(record), payload)
        self.assertEqual(ili.fingerprint(record),
                         before["fingerprint"])
        with open(path, "rb") as f:
            self.assertEqual(hashlib.sha256(f.read()).hexdigest(),
                             file_digest_before)
        st = ili.verified_qualification_status(record, None)
        self.assertEqual(st["status"], "NOT QUALIFIED")
        self.assertEqual(st["reason"], "no qualification object "
                                       "present")

    def test_module_cannot_reach_the_record_machinery(self):
        self.assertFalse(hasattr(diagnostic, "ili"))
        with open(diagnostic.__file__, encoding="utf-8") as f:
            src = f.read()
        self.assertNotIn("import ili", src)
        self.assertIsNone(re.search(r"(?<![\w.])open\s*\(", src),
                          "diagnostic.py must perform no file opens")
        for name in ("qualify_record", "apply_declared_change",
                     "build_record", "fingerprint"):
            self.assertFalse(hasattr(diagnostic, name), name)


if __name__ == "__main__":
    unittest.main(verbosity=2)
