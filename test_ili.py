"""Tests for the ILI instrument: record, fingerprint, change rule,
change classes, probe scoring and the requalification hook."""
import copy
import sys
import unittest

sys.path.insert(0, __file__.rsplit("/", 1)[0])
import ili
import probes


def sample_blocks():
    return {
        "model": ili.make_block(
            {"identity": "Qwen3-VL-2B-Instruct", "version": "served-1",
             "lifetime": "until replaced"}, "self-controlled", "2026-12-22"),
        "harness": ili.make_block(
            {"server": "llama.cpp", "version": "b1"}, "self-controlled",
            "2026-12-22"),
        "system_instructions": ili.make_block(
            {"digest": ili.sha256_hex(""), "change_notification": "local"},
            "self-controlled", "2026-12-22"),
        "tools": ili.make_block(
            {"interfaces": [{"name": "openai-chat-completions"}]},
            "self-controlled", "2026-12-22"),
        "context_processing": ili.make_block(
            {"chat_template_sha256": "abc", "n_ctx": 8192},
            "self-controlled", "2026-12-22"),
        "memory": ili.make_block(
            {"server_side_memory": "none"}, "self-controlled", "2026-12-22"),
        "accumulated_competence": ili.make_block(
            {"stock_in_delivery": "none"}, "self-controlled", "2026-12-22"),
        "economics": ili.make_block(
            {"cash_price": "0"}, "self-controlled", "2026-12-22"),
        "requalification": ili.make_block(
            {"battery": "jevrouter-battery v1",
             "requalification_cost": {"wall_seconds": 286.3, "tokens": 2287,
                                      "cash_usd": 0}},
            "self-controlled", "2026-12-22"),
    }


def sample_record():
    return ili.build_record("local-qwen3-vl-2b", sample_blocks())


def run_record(answers):
    """answers: {probe_id: (answer, passed)} -> synthetic probe run."""
    return {"format": "ili-probe-run/1", "endpoint": "x", "model": "m",
            "results": [{"probe_id": pid, "kind": "k", "answer": a,
                         "tool_calls": None, "passed": p, "error": None,
                         "seconds": 0.1, "tokens": 1}
                        for pid, (a, p) in answers.items()]}


def all_pass_answers():
    answers = {p["id"]: ("baseline answer " + p["id"], True)
               for p in probes.PROBES}
    # the determinism pair is one prompt sent twice: one shared text
    answers["P-11"] = (answers["P-01"][0], True)
    return answers


class TestRecordAndFingerprint(unittest.TestCase):
    def test_nine_dimensions_required(self):
        blocks = sample_blocks()
        del blocks["memory"]
        with self.assertRaises(ValueError):
            ili.build_record("x", blocks)

    def test_source_enum_enforced(self):
        with self.assertRaises(ValueError):
            ili.make_block({}, "guessed", "2026-12-22")

    def test_fingerprint_reproduces_exactly(self):
        r1, r2 = sample_record(), sample_record()
        self.assertEqual(ili.fingerprint(r1), ili.fingerprint(r2))
        self.assertEqual(r1["fingerprint"], r2["fingerprint"])

    def test_redating_does_not_change_fingerprint(self):
        blocks = sample_blocks()
        blocks["model"] = ili.make_block(
            blocks["model"]["value"], "self-controlled", "2027-01-01")
        r = ili.build_record("local-qwen3-vl-2b", blocks)
        self.assertEqual(ili.fingerprint(r),
                         ili.fingerprint(sample_record()))

    def test_every_dimension_moves_the_fingerprint(self):
        base = sample_record()
        base_fp = ili.fingerprint(base)
        for dim in ili.DIMENSIONS:
            blocks = sample_blocks()
            v = copy.deepcopy(blocks[dim]["value"])
            v["__mutated__"] = dim
            blocks[dim] = ili.make_block(v, blocks[dim]["source"],
                                         blocks[dim]["qualified_at"])
            r = ili.build_record("local-qwen3-vl-2b", blocks)
            self.assertNotEqual(ili.fingerprint(r), base_fp,
                                f"dimension {dim} did not move fingerprint")
            for other in ili.DIMENSIONS:
                same = (ili.block_digest(other, r["dimensions"][other])
                        == ili.block_digest(other, base["dimensions"][other]))
                self.assertEqual(same, other != dim,
                                 f"digest leak: {dim} also moved {other}")


class TestChangeRuleAndClasses(unittest.TestCase):
    def test_unchanged_is_qualified(self):
        r = sample_record()
        st = ili.qualification_status(r, r["fingerprint"])
        self.assertEqual(st["status"], "QUALIFIED")

    def test_declared_change(self):
        r = sample_record()
        new_harness = ili.make_block({"server": "llama.cpp", "version": "b2"},
                                     "provider-declared", "2026-12-23")
        r2, ev = ili.apply_declared_change(
            r, {"harness": new_harness}, "provider", "release-notes-1",
            "2026-12-23")
        self.assertEqual(ev["class"], "declared_change")
        self.assertEqual(ev["dimensions_changed"], ["harness"])
        self.assertEqual(ev["old_fingerprint"], r["fingerprint"])
        self.assertEqual(ev["new_fingerprint"], r2["fingerprint"])
        self.assertNotEqual(r2["fingerprint"], r["fingerprint"])
        st = ili.qualification_status(r2, r["fingerprint"])
        self.assertEqual(st["status"], "NOT QUALIFIED")
        st2 = ili.qualification_status(r2, r2["fingerprint"])
        self.assertEqual(st2["status"], "QUALIFIED")

    def test_detected_change_names_exactly_the_moved_dimension(self):
        r = sample_record()
        blocks = sample_blocks()
        blocks["context_processing"] = ili.make_block(
            {"chat_template_sha256": "xyz", "n_ctx": 8192},
            "self-controlled", "2026-12-22")
        remeasured = ili.build_record("local-qwen3-vl-2b", blocks)
        ev = ili.detect_changes(r, remeasured, "2026-12-23")
        self.assertEqual(ev["class"], "detected_change")
        self.assertEqual(ev["dimensions_changed"], ["context_processing"])

    def test_detected_change_none_when_identical(self):
        r = sample_record()
        self.assertIsNone(ili.detect_changes(r, sample_record(),
                                             "2026-12-23"))


class TestProbeScoring(unittest.TestCase):
    def test_checks_on_canned_answers(self):
        by_id = {p["id"]: p for p in probes.PROBES}
        self.assertTrue(probes.check_probe(by_id["P-01"], "42"))
        self.assertFalse(probes.check_probe(by_id["P-01"], "41"))
        self.assertTrue(probes.check_probe(by_id["P-02"], " QUALIFIED "))
        self.assertFalse(probes.check_probe(by_id["P-02"], "QUALIFIED. ok"))
        self.assertTrue(probes.check_probe(
            by_id["P-03"], '{"route": "local", "gate": 0.75}'))
        self.assertFalse(probes.check_probe(
            by_id["P-03"], '{"route": "local", "gate": 0.5}'))
        self.assertTrue(probes.check_probe(by_id["P-04"], "Paris"))
        self.assertFalse(probes.check_probe(by_id["P-04"], "It is Paris"))
        tc = [{"type": "function", "function": {
            "name": "get_weather", "arguments": '{"city": "Oslo"}'}}]
        self.assertTrue(probes.check_probe(by_id["P-06"], "", tc))
        self.assertFalse(probes.check_probe(by_id["P-06"], "sunny", None))
        self.assertTrue(probes.check_probe(by_id["P-07"], "LANTERN-7"))
        self.assertTrue(probes.check_probe(
            by_id["P-08"], "Persistence is not the same as continuity."))
        self.assertFalse(probes.check_probe(
            by_id["P-08"], "It is not the same as continuity."))
        self.assertTrue(probes.check_probe(by_id["P-09"], "REJECTION"))
        self.assertTrue(probes.check_probe(
            by_id["P-10"], "EUR 550 plus 50, total 600 monthly."))
        self.assertFalse(probes.check_probe(
            by_id["P-10"], "The lease costs EUR 550 per month plus EUR 50 "
                            "in common expenses making EUR 600 in total."))

    def test_within_band_single_text_difference_not_material(self):
        base = run_record(all_pass_answers())
        cur_answers = all_pass_answers()
        cur_answers["P-08"] = ("a different but passing wording", True)
        score = probes.score_against_baseline(base, run_record(cur_answers))
        self.assertFalse(score["material"])
        self.assertEqual(score["diverged_probes"], ["P-08"])

    def test_sentinel_flip_is_material(self):
        base = run_record(all_pass_answers())
        cur_answers = all_pass_answers()
        cur_answers["P-03"] = ("not json", False)
        score = probes.score_against_baseline(base, run_record(cur_answers))
        self.assertTrue(score["material"])
        self.assertEqual(score["sentinel_flips"], ["P-03"])

    def test_two_plain_flips_are_material(self):
        base = run_record(all_pass_answers())
        cur_answers = all_pass_answers()
        cur_answers["P-08"] = ("wrong", False)
        cur_answers["P-09"] = ("wrong", False)
        score = probes.score_against_baseline(base, run_record(cur_answers))
        self.assertTrue(score["material"])
        self.assertEqual(sorted(score["flips"]), ["P-08", "P-09"])

    def test_determinism_pair_disagreement_is_material(self):
        base = run_record(all_pass_answers())
        cur_answers = all_pass_answers()
        cur_answers["P-11"] = ("43", True)  # same check verdict, new text
        score = probes.score_against_baseline(base, run_record(cur_answers))
        self.assertTrue(score["determinism_disagrees"])
        self.assertTrue(score["material"])

    def test_silent_change_event_form(self):
        base = run_record(all_pass_answers())
        cur_answers = all_pass_answers()
        cur_answers["P-06"] = ("I cannot use tools", False)
        score = probes.score_against_baseline(base, run_record(cur_answers))
        ev = ili.suspected_silent_change_event(sample_record(), score,
                                               "2026-12-23")
        self.assertEqual(ev["class"], "suspected_silent_change")
        self.assertTrue(ev["material"])
        self.assertEqual(ev["diverged_probes"], ["P-06"])
        self.assertEqual(ev["baseline_fingerprint"],
                         sample_record()["fingerprint"])


class TestRequalificationHook(unittest.TestCase):
    def test_task_from_fingerprint_change(self):
        r = sample_record()
        blocks = sample_blocks()
        blocks["economics"] = ili.make_block({"cash_price": "0.10"},
                                             "provider-declared",
                                             "2026-12-23")
        remeasured = ili.build_record("local-qwen3-vl-2b", blocks)
        ev = ili.detect_changes(r, remeasured, "2026-12-23")
        task = ili.emit_requalification_task(
            r, ev, {"battery": "jevrouter-battery", "version": "v1",
                    "gate_per_class": 0.75}, "2026-12-23")
        self.assertEqual(task["format"], "ili-requalification-task/1")
        self.assertEqual(task["changed_dimensions"], ["economics"])
        self.assertEqual(task["ia_booking"]["account"], "Consumed")
        self.assertEqual(task["ia_booking"]["value_booked"], 0)
        self.assertEqual(task["ia_booking"]["cost_basis"]["tokens"], 2287)

    def test_task_from_silent_change_is_unattributed(self):
        base = run_record(all_pass_answers())
        cur_answers = all_pass_answers()
        cur_answers["P-02"] = ("here is the word you asked for today", False)
        score = probes.score_against_baseline(base, run_record(cur_answers))
        ev = ili.suspected_silent_change_event(sample_record(), score,
                                               "2026-12-23")
        task = ili.emit_requalification_task(
            sample_record(), ev, {"battery": "jevrouter-battery"}, "2026-12-23")
        self.assertIn("unattributed", task["changed_dimensions"][0])


if __name__ == "__main__":
    unittest.main(verbosity=2)
