"""Validate current-bank real + supplied synthetic sessions for engineering use.

No data are generated. Invalid synthetic child IDs alone are deterministically
re-keyed in a new snapshot, with a private mapping. All other payloads are kept.
Run from the repository root with an installed adaptive-ml package, or PYTHONPATH=ml/src.
"""

import argparse
from collections import Counter
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import tempfile

from adaptive_ml.data.ingest import canonical, ingest, read_config
from adaptive_ml.data.validate import CHILD_ID, validate


ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ23456789"


def remap_id(old, occupied):
    attempt = 0
    while True:
        value = int.from_bytes(hashlib.sha256(f"final-cohort-v1:{old}:{attempt}".encode()).digest(), "big")
        candidate = "".join(ALPHABET[(value >> (5 * i)) & 31] for i in range(6))
        if candidate not in occupied:
            return candidate
        attempt += 1


def write(path, value):
    path.write_bytes(canonical(value) + b"\n")


def current_sessions(document, version):
    return {key: deepcopy(session) for key, session in document["sessions"].items()
            if session["bank_version"] == version and session["round"] == 1 and session["condition"] == "R1"}


def snapshot(sessions, original_children):
    children = {}
    for session in sessions.values():
        child = session["child_id"]
        if child not in original_children:
            raise ValueError("Missing child node for a selected session")
        children[child] = deepcopy(original_children[child])
    return {"children": children, "sessions": deepcopy(sessions)}


def prepare(real_path, synthetic_path, bank_path, plans_path, out):
    # Existing parsers reject repeated JSON keys; never merge ambiguous input.
    real, real_hash = read_config(real_path)
    synthetic, synthetic_hash = read_config(synthetic_path)
    bank, _ = read_config(bank_path)
    plans, _ = read_config(plans_path)
    version = bank["bank_version"]
    real_validation = validate(ingest(real_path, "real", "root"), {version: bank}, plans=[plans])
    valid_real = {row["session_id"] for row in real_validation["sessions"]
                  if row["status"] == "valid" and row["eligible_formal_round1"]}
    selected_real = {key: deepcopy(value) for key, value in real["sessions"].items() if key in valid_real}
    selected_synthetic = current_sessions(synthetic, version)
    if not selected_real or not selected_synthetic:
        raise ValueError("Need both valid current-bank real and supplied synthetic sessions")
    all_real_ids = {session["child_id"] for session in real["sessions"].values()}
    all_synthetic_ids = {session["child_id"] for session in synthetic["sessions"].values()}
    if all_real_ids & all_synthetic_ids or real["sessions"].keys() & synthetic["sessions"].keys():
        raise ValueError("Real/synthetic identity collision; do not silently overwrite or re-key collisions")
    occupied = all_real_ids | all_synthetic_ids
    mapping = {}
    children = deepcopy(synthetic["children"])
    for session in selected_synthetic.values():
        old = session["child_id"]
        if CHILD_ID.fullmatch(old):
            continue
        if old not in mapping:
            mapping[old] = remap_id(old, occupied)
            occupied.add(mapping[old])
            children[mapping[old]] = deepcopy(children[old])
        session["child_id"] = mapping[old]
    merged = snapshot(selected_real, real["children"])
    synthetic_snapshot = snapshot(selected_synthetic, children)
    merged["children"].update(synthetic_snapshot["children"])
    merged["sessions"].update(selected_synthetic)
    if len({s["child_id"] for s in merged["sessions"].values()}) != len(merged["sessions"]):
        raise ValueError("Expected one session per child in the final cohort")
    # Reuse T1/T3 before publishing; wrong answers, plans or metadata are never repaired.
    with tempfile.TemporaryDirectory(prefix="final-cohort-") as temporary:
        candidate = Path(temporary) / "augmented.json"
        write(candidate, merged)
        validation = validate(ingest(candidate, "synthetic", "root"), {version: bank}, plans=[plans])
    quality = validation["quality_report"]
    if quality["sessions"]["valid"] != len(merged["sessions"]) or any(
            quality["sessions"][key] for key in ("rejected", "pending", "deduplicated")):
        raise ValueError(f"Cohort validation failed: {quality['issue_counts']}")
    manifest = {
        "source_kind": "synthetic", "intended_use": "engineering",
        "schema_version": "final-cohort-v1", "bank_version": version,
        "bank_fingerprint": hashlib.sha256(canonical(bank)).hexdigest(),
        "plans_fingerprint": hashlib.sha256(canonical(plans)).hexdigest(),
        "real_input_sha256": real_hash, "synthetic_input_sha256": synthetic_hash,
        "real_validation_sessions": real_validation["quality_report"]["sessions"],
        "real_validation_issues": real_validation["quality_report"]["issue_counts"],
        "generation": "supplied synthetic snapshot; generation method and seed not supplied",
        "counts": {"real_sessions": len(selected_real), "synthetic_sessions": len(selected_synthetic),
                   "total_sessions": len(merged["sessions"]), "responses": quality["responses"]["valid"],
                   "synthetic_child_ids_rekeyed": len(mapping)},
        "excluded_bank_versions": {
            "real": dict(Counter(s["bank_version"] for s in real["sessions"].values()
                                 if s["bank_version"] != version)),
            "synthetic": dict(Counter(s["bank_version"] for s in synthetic["sessions"].values()
                                      if s["bank_version"] != version))},
        "evaluation_limit": "Mixed-cohort CV is engineering diagnosis, not independent real-child validation",
    }
    provenance = {"synthetic_child_id_mapping": mapping,
                  "sessions": [{"session_id": key, "source": "real" if key in selected_real else "synthetic"}
                               for key in sorted(merged["sessions"])]}
    # All source and validation errors occur before output creation. Never reuse an output.
    out.mkdir(parents=True, exist_ok=False)
    write(out / "augmented.json", merged)
    manifest["input_sha256"] = hashlib.sha256((out / "augmented.json").read_bytes()).hexdigest()
    write(out / "augmented.manifest.json", manifest)
    write(out / "provenance.json", provenance)
    write(out / "validation-summary.json", {"sessions": quality["sessions"],
                                            "responses": quality["responses"],
                                            "issue_counts": quality["issue_counts"]})
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--real", type=Path, default=Path("round1_data.json"))
    parser.add_argument("--synthetic", type=Path, default=Path("synthetic_data.json"))
    parser.add_argument("--bank", type=Path, default=Path("content/question_bank.json"))
    parser.add_argument("--plans", type=Path, default=Path("web/src/setup/question-plans.json"))
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    manifest = prepare(args.real, args.synthetic, args.bank, args.plans, args.out)
    print(json.dumps(manifest, indent=2))


if __name__ == "__main__":
    main()
