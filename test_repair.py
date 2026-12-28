"""Tests for the evidence-backed repair-object lifecycle."""

import unittest

import repair


class TestRepairObject(unittest.TestCase):
    def make_repair(self):
        return repair.make_repair(
            claim_id="emissions.gap",
            original_value=12,
            verified_value=-22,
            unit="percent",
            source_evidence=(repair.make_source_evidence(
                "owid-2020", "https://example.test/2020",
                "consumption_vs_territorial",
                {"consumption": 78, "territorial": 100}, "index"),),
            procedure_name="consumption_gap_percent",
            procedure_inputs={"consumption": 78, "territorial": 100},
            procedure_expression=(
                "100 * (consumption - territorial) / territorial"),
            proposed_text=(
                "Consumption-based emissions are 22% below territorial "
                "emissions."),
            semantic_implication="consumption below territorial",
            created_at="2026-12-28T00:00:00Z",
        )

    def test_full_lifecycle_requires_independent_evidence_and_variation(self):
        item = self.make_repair()
        repair.calculate(
            item,
            lambda values: 100 * (
                values["consumption"] - values["territorial"]
            ) / values["territorial"],
        )
        self.assertEqual(repair.apply(item), -22)
        repair.record_independent_verification(
            item, "decimal-independent-v1", True, ("owid-2020",),
            verified_at="2026-12-28T00:01:00Z")
        self.assertEqual(repair.admit(item, True), "ADMITTED")
        repair.validate(item)

    def test_wrong_procedure_is_rejected(self):
        item = self.make_repair()
        with self.assertRaises(repair.RepairRefused):
            repair.calculate(item, lambda values: 12)
        self.assertEqual(item["status"], "REJECTED")

    def test_repair_cannot_be_admitted_without_variation_test(self):
        item = self.make_repair()
        repair.calculate(
            item,
            lambda values: 100 * (
                values["consumption"] - values["territorial"]
            ) / values["territorial"],
        )
        repair.record_independent_verification(item, "independent", True)
        self.assertEqual(repair.admit(item, False), "NOT_ADMITTED")

    def test_semantic_gate_is_separate_from_numeric_correction(self):
        self.assertFalse(repair.semantic_consistency_check(
            "consumption below territorial",
            "consumption above territorial"))
        self.assertTrue(repair.semantic_consistency_check(
            "consumption below territorial",
            "consumption below territorial"))

    def test_registry_is_append_only_and_filters_admitted(self):
        registry = repair.RepairRegistry()
        item = self.make_repair()
        registry.append(item)
        self.assertEqual(len(registry.all()), 1)
        self.assertEqual(registry.admitted(), ())

    def test_digest_is_stable_for_a_repair_payload(self):
        item = self.make_repair()
        self.assertEqual(repair.digest(item), repair.digest(item))
        self.assertTrue(repair.digest(item).startswith("sha256:"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
