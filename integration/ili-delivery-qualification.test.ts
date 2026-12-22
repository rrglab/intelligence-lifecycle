import { test } from "node:test";
import assert from "node:assert/strict";
import type { CapabilityManifest } from "../src/types.js";
import {
  deliveryQualificationView,
  isModelQualified,
  minimumQualifiedPool,
} from "../src/qualification.js";

function model(id: string, qualification?: Record<string, unknown>): CapabilityManifest {
  return {
    id,
    name: id,
    type: "model",
    description: id,
    risk: { level: "low" },
    metadata: qualification ? { qualification } : {},
  };
}

const baseQualification = {
  status: "qualified",
  task_classes: ["summarisation"],
  evidence_source: "jevrouter-battery/run-2026-12-21",
};

const iliQualified = {
  delivery_id: "reht-vps-local-qwen3vl-2b",
  status: "QUALIFIED",
  fingerprint: "sha256:bc05036b6d340575a6d144ecf7eb34f36b9c3ed8d400024241cf355582294117",
  evidence_digest: "evidence-digest-1",
};

test("ILI QUALIFIED delivery keeps the route selectable", () => {
  const candidate = model("model.ili-ok", { ...baseQualification, ili: iliQualified });
  assert.equal(isModelQualified(candidate, "summarisation"), true);
  assert.deepEqual(deliveryQualificationView(candidate), iliQualified);
});

test("ILI NOT QUALIFIED delivery is not selectable as a qualified route", () => {
  const candidate = model("model.ili-stale", {
    ...baseQualification,
    ili: { ...iliQualified, status: "NOT QUALIFIED", fingerprint: "sha256:changed" },
  });
  assert.equal(isModelQualified(candidate, "summarisation"), false);
  assert.equal(deliveryQualificationView(candidate)?.status, "NOT QUALIFIED");
  assert.deepEqual(minimumQualifiedPool([candidate], "summarisation"), []);
});

test("route without ILI state keeps legacy behaviour and a null view", () => {
  const candidate = model("model.legacy", { ...baseQualification });
  assert.equal(isModelQualified(candidate, "summarisation"), true);
  assert.equal(deliveryQualificationView(candidate), null);
});

test("malformed ILI state is ignored, never treated as qualified evidence", () => {
  const candidate = model("model.ili-bad", {
    ...baseQualification,
    ili: { delivery_id: "x", status: "QUALIFIED" },
  });
  assert.equal(deliveryQualificationView(candidate), null);
  assert.equal(isModelQualified(candidate, "summarisation"), true);
});
