"""ILI integration patch for JevRouter src/qualification.ts.
Anchored replacements; fails loudly if an anchor is absent.
This is the exact patch applied to the operative JevRouter checkout
(/srv/reht/src/jevrouter) on 2026-12-22."""
import sys

PATH = "/srv/reht/src/jevrouter/src/qualification.ts"
src = open(PATH, encoding="utf-8").read()

def rep(old, new):
    global src
    if old not in src:
        print("ANCHOR MISSING:", old[:70])
        sys.exit(1)
    src = src.replace(old, new, 1)

# 1. ILI interface + field on ModelQualification
rep("""export interface ModelQualification {
  status: "qualified" | "unqualified";""",
"""/**
 * Intelligence Lifecycle Intelligence (ILI) delivery state, carried
 * from the delivery's ili-qualification/1 object. When present, it
 * binds this route's qualification to one whole intelligence delivery
 * (model + harness + instructions + tools + context + memory +
 * competence + economics + requalification), not to the model alone.
 */
export interface IliDeliveryQualification {
  delivery_id: string;
  status: "QUALIFIED" | "NOT QUALIFIED";
  /** sha256 fingerprint of the qualified delivery record. */
  fingerprint: string;
  /** Digest of the independent qualification evidence object. */
  evidence_digest?: string;
}

export interface ModelQualification {
  status: "qualified" | "unqualified";
  /** ILI delivery qualification state, when the route carries one. */
  ili?: IliDeliveryQualification;""")

# 2. parse the ili block in readQualification
rep("""    ...(typeof value.compute === "string" ? { compute: value.compute } : {}),
  };
}""",
"""    ...(typeof value.compute === "string" ? { compute: value.compute } : {}),
    ...(readIli(value.ili) ? { ili: readIli(value.ili) as IliDeliveryQualification } : {}),
  };
}

function readIli(raw: unknown): IliDeliveryQualification | null {
  if (!raw || typeof raw !== "object") return null;
  const value = raw as Record<string, unknown>;
  if (value.status !== "QUALIFIED" && value.status !== "NOT QUALIFIED") return null;
  if (typeof value.delivery_id !== "string" || !value.delivery_id.trim()) return null;
  if (typeof value.fingerprint !== "string" || !value.fingerprint.trim()) return null;
  return {
    delivery_id: value.delivery_id,
    status: value.status,
    fingerprint: value.fingerprint,
    ...(typeof value.evidence_digest === "string" ? { evidence_digest: value.evidence_digest } : {}),
  };
}

/**
 * The route view of a candidate's ILI delivery state: the delivery id,
 * its QUALIFIED / NOT QUALIFIED status and the fingerprint it was
 * qualified under. Null when the route carries no ILI state.
 */
export function deliveryQualificationView(candidate: CapabilityManifest): IliDeliveryQualification | null {
  const qualification = readQualification(candidate);
  return qualification?.ili ?? null;
}""")

# 3. enforce the ILI gate inside isModelQualified
rep("""  if (!qualification || qualification.status !== "qualified") return false;
  if (!qualification.evidence_source?.trim()) return false;""",
"""  if (!qualification || qualification.status !== "qualified") return false;
  if (!qualification.evidence_source?.trim()) return false;
  // ILI gate: a route that carries a delivery record is selectable as
  // a qualified route only while that delivery stands QUALIFIED under
  // its qualified fingerprint. A NOT QUALIFIED delivery is excluded
  // even when the model-level qualification above still says qualified:
  // the delivery changed, the model did not have to.
  if (qualification.ili && qualification.ili.status !== "QUALIFIED") return false;""")

open(PATH, "w", encoding="utf-8").write(src)
print("patched OK")
