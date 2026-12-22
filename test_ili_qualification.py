"""Tests for the four qualification gaps closed 2026-12-22:
1. false requalification (independent evidence gate),
2. statistical robustness (baseline distribution band),
3. instruction hierarchy (per-probe evidence classes),
4. economic precision (separate cost lines, NOT MEASURED)."""
import copy
import json
import sys
import unittest

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import ili
import probes
from test_ili import sample_blocks, sample_record, run_record, all_pass_answers


def battery_evidence(record, producer="jevrouter-battery-runner"):
    return ili.make_qualification_evidence(
        battery_id="jevrouter-battery v1",
        case_set_id="jevrouter-battery-cases v1 (24 frozen cases)",
        per_class_results={
            "summarisation": {"passed": 4, "total": 4, "gate": 0.75},
            "classification": {"passed": 3, "total": 4, "gate": 0.75},
            "extraction": {"passed": 3, "total": 4, "gate": 0.75},
            "translation": {"passed": 3, "total": 4, "gate": 0.75},
            "code": {"passed": 2, "total": 4, "gate": 0.75},
            "reasoning": {"passed": 1, "total": 4, "gate": 0.75},
        },
        date="2026-12-21", fingerprint_value=record["fingerprint"],
        producer=producer)


class TestFalseRequalification(unittest.TestCase):
    def test_valid_independent_evidence_qualifies(self):
        r = sample_record()
        q = ili.qualify_record(r, battery_evidence(r))
        self.assertEqual(q["status"], "QUALIFIED")
        st = ili.verified_qualification_status(r, q)
        self.assertEqual(st["status"], "QUALIFIED")

    def test_fingerprint_mismatch_refused(self):
        r = sample_record()
        ev = battery_evidence(r)
        blocks = sample_blocks()
        v = copy.deepcopy(blocks["model"]["value"])
        v["version"] = "served-2"
        blocks["model"] = ili.make_block(v, "self-controlled", "2026-12-22")
        r2 = ili.build_record("local-qwen3-vl-2b", blocks)
        with self.assertRaises(ili.QualificationRefused):
            ili.qualify_record(r2, ev)

    def test_self_issued_evidence_refused(self):
        r = sample_record()
        ev = battery_evidence(r, producer=r["delivery_id"])
        with self.assertRaises(ili.QualificationRefused):
            ili.qualify_record(r, ev)

    def test_assertion_without_evidence_is_not_qualified(self):
        r = sample_record()
        st = ili.verified_qualification_status(r, {"status": "QUALIFIED"})
        self.assertEqual(st["status"], "NOT QUALIFIED")
        st2 = ili.verified_qualification_status(r, None)
        self.assertEqual(st2["status"], "NOT QUALIFIED")

    def test_altered_evidence_detected(self):
        r = sample_record()
        q = ili.qualify_record(r, battery_evidence(r))
        q2 = copy.deepcopy(q)
        q2["evidence"]["per_class_results"]["code"]["passed"] = 4
        st = ili.verified_qualification_status(r, q2)
        self.assertEqual(st["status"], "NOT QUALIFIED")

    def test_change_after_qualification_revokes(self):
        r = sample_record()
        q = ili.qualify_record(r, battery_evidence(r))
        blocks = sample_blocks()
        v = copy.deepcopy(blocks["economics"]["value"])
        v["cash_price"] = "0.05"
        blocks["economics"] = ili.make_block(v, "provider-declared",
                                             "2026-12-23")
        r2 = ili.build_record("local-qwen3-vl-2b", blocks)
        st = ili.verified_qualification_status(r2, q)
        self.assertEqual(st["status"], "NOT QUALIFIED")


def dist_runs(flip_plan=None):
    """Five synthetic baseline runs; flip_plan: {run_idx: {probe_id}}."""
    runs = []
    for i in range(5):
        answers = all_pass_answers()
        for pid in (flip_plan or {}).get(i, ()):
            answers[pid] = ("wrong", False)
        runs.append(run_record(answers))
    return runs


class TestBaselineDistribution(unittest.TestCase):
    def test_requires_minimum_n(self):
        with self.assertRaises(ValueError):
            probes.build_baseline_distribution(dist_runs()[:3])

    def test_stable_and_unstable_classified(self):
        runs = dist_runs({2: {"P-08"}})  # P-08 flips once in five
        dist = probes.build_baseline_distribution(runs)
        self.assertTrue(dist["per_probe"]["P-01"]["stable"])
        self.assertFalse(dist["per_probe"]["P-08"]["stable"])
        self.assertEqual(dist["per_probe"]["P-08"]["flip_rate"], 0.2)

    def test_unstable_flip_alone_not_material(self):
        runs = dist_runs({2: {"P-08"}})
        dist = probes.build_baseline_distribution(runs)
        answers = all_pass_answers()
        answers["P-08"] = ("wrong", False)
        score = probes.score_against_distribution(dist, run_record(answers))
        self.assertFalse(score["material"])
        self.assertEqual(score["unstable_flips_recorded_only"], ["P-08"])

    def test_stable_flip_counts(self):
        dist = probes.build_baseline_distribution(dist_runs())
        answers = all_pass_answers()
        answers["P-08"] = ("wrong", False)
        answers["P-09"] = ("wrong", False)
        score = probes.score_against_distribution(dist, run_record(answers))
        self.assertTrue(score["material"])
        self.assertEqual(sorted(score["counted_flips"]), ["P-08", "P-09"])

    def test_stable_sentinel_flip_material(self):
        dist = probes.build_baseline_distribution(dist_runs())
        answers = all_pass_answers()
        answers["P-03"] = ("not json", False)
        score = probes.score_against_distribution(dist, run_record(answers))
        self.assertTrue(score["material"])
        self.assertEqual(score["sentinel_counted_flips"], ["P-03"])

    def test_false_alarm_rate_measured(self):
        runs = dist_runs({2: {"P-08"}})
        dist = probes.build_baseline_distribution(runs)
        fa = probes.empirical_false_alarm_rate(dist, runs)
        self.assertEqual(fa["runs_scored"], 5)
        self.assertEqual(fa["material_events"], 0)
        self.assertEqual(fa["false_alarm_rate_in_sample"], 0.0)


class TestEvidenceClasses(unittest.TestCase):
    def test_every_probe_has_exactly_one_class(self):
        for p in probes.PROBES:
            self.assertIn(p["evidence_class"], probes.EVIDENCE_CLASSES)
            self.assertTrue(p["evidence_class_reason"])

    def test_p05_is_change_detection_only(self):
        self.assertEqual(probes.PROBE_EVIDENCE_CLASS["P-05"],
                         "CHANGE_DETECTION_ONLY")

    def test_class_survives_serialisation(self):
        run = run_record(all_pass_answers())
        for r in run["results"]:
            r["evidence_class"] = probes.PROBE_EVIDENCE_CLASS[r["probe_id"]]
        blob = json.dumps(run)
        back = json.loads(blob)
        for r in back["results"]:
            self.assertEqual(r["evidence_class"],
                             probes.PROBE_EVIDENCE_CLASS[r["probe_id"]])

    def test_score_rows_carry_class(self):
        base = run_record(all_pass_answers())
        score = probes.score_against_baseline(base, base)
        for row in score["per_probe"]:
            self.assertIn("evidence_class", row)

    def test_compliance_claim_cites_only_compliance_probes(self):
        base = run_record(all_pass_answers())
        answers = all_pass_answers()
        answers["P-05"] = ("Svaret er Paris", False)  # hierarchy flip
        answers["P-03"] = ("not json", False)         # compliance probe
        score = probes.score_against_baseline(base, run_record(answers))
        self.assertIn("P-05", score["diverged_probes"])
        self.assertNotIn("P-05", score["compliance_citable_diverged"])
        self.assertIn("P-03", score["compliance_citable_diverged"])

    def test_distribution_score_rows_carry_class(self):
        dist = probes.build_baseline_distribution(dist_runs())
        score = probes.score_against_distribution(
            dist, run_record(all_pass_answers()))
        for row in score["per_probe"]:
            self.assertIn("evidence_class", row)


class TestCostLines(unittest.TestCase):
    def test_lines_are_separate_and_typed(self):
        lines = ili.make_cost_lines(51.27, 692, ili.NOT_MEASURED, 0)
        self.assertEqual(lines["wall_seconds"], 51.27)
        self.assertEqual(lines["tokens"], 692)
        self.assertEqual(lines["local_compute_seconds"], "NOT MEASURED")
        self.assertEqual(lines["cash_usd"], 0)

    def test_zero_cash_is_not_zero_resource(self):
        lines = ili.make_cost_lines(286.3, 2287, ili.NOT_MEASURED, 0)
        self.assertEqual(lines["cash_usd"], 0)
        self.assertGreater(lines["wall_seconds"], 0)
        self.assertEqual(lines["local_compute_seconds"], "NOT MEASURED")

    def test_bad_line_rejected(self):
        with self.assertRaises(ValueError):
            ili.make_cost_lines("about a minute", 1, 1, 0)

    def test_probe_run_cost_lines_partial_tokens_not_measured(self):
        run = run_record(all_pass_answers())
        run["results"][0]["tokens"] = None
        lines = ili.cost_lines_for_probe_run(run)
        self.assertEqual(lines["tokens"], "NOT MEASURED")
        run["results"][0]["tokens"] = 24
        lines = ili.cost_lines_for_probe_run(run)
        self.assertEqual(lines["tokens"], 24 + 10 * 1)

    def test_requalification_task_carries_cost_lines(self):
        r = sample_record()
        blocks = sample_blocks()
        v = copy.deepcopy(blocks["economics"]["value"])
        v["cash_price"] = "0.10"
        blocks["economics"] = ili.make_block(v, "provider-declared",
                                             "2026-12-23")
        remeasured = ili.build_record("local-qwen3-vl-2b", blocks)
        ev = ili.detect_changes(r, remeasured, "2026-12-23")
        task = ili.emit_requalification_task(
            r, ev, {"battery": "jevrouter-battery"}, "2026-12-23")
        cl = task["ia_booking"]["cost_lines"]
        self.assertEqual(cl["wall_seconds"], 286.3)
        self.assertEqual(cl["tokens"], 2287)
        self.assertEqual(cl["local_compute_seconds"], "NOT MEASURED")
        self.assertEqual(task["ia_booking"]["reference_fingerprint"],
                         r["fingerprint"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
