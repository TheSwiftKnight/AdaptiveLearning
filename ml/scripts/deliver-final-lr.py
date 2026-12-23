"""Build the approved 22-real -> augmented LR game delivery in a new directory."""

import argparse
import json
from pathlib import Path
from runpy import run_path
import subprocess

import numpy as np

from adaptive_ml import cli
from adaptive_ml.data.ingest import fingerprint
from adaptive_ml.delivery.augmented import refit_augmented_lr
from adaptive_ml.delivery.bundle import export_model_bundle
from adaptive_ml.delivery.portable_lr import export_portable_lr, predict_portable_lr
from adaptive_ml.experiments.approval import approval_request
from adaptive_ml.experiments.config import load_experiment_config
from adaptive_ml.features.artifacts import load_feature_dataset
from adaptive_ml.models.artifacts import raw_sha256, write_json
from adaptive_ml.models.inputs import project_model_inputs
from adaptive_ml.models.registry import REGISTRY


ROOT = Path(__file__).resolve().parents[2]


def deliver(args):
    cohort = args.cohort.resolve()
    original = args.tuning_run.resolve()
    source_features = args.source_features.resolve()
    manifest = json.loads((cohort / "augmented.manifest.json").read_bytes())
    if manifest["source_kind"] != "synthetic" or raw_sha256(cohort / "augmented.json") != manifest["input_sha256"]:
        raise ValueError("Augmented snapshot SHA-256 or source kind mismatch")
    out = args.out.resolve()
    if any(out.is_relative_to(path) for path in (cohort, original, source_features)):
        raise ValueError("Delivery must be outside its input directories")
    config = load_experiment_config(original / "experiment-config.json")
    final = json.loads((original / "final/manifest.json").read_bytes())
    request = approval_request(original / "final", expected_final_fingerprint=final["final_tuning_fingerprint"])
    approval = {**request, "decision": "approved", "reviewer": args.reviewer,
                "review_reference": args.review_reference}
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "approval.json", approval)
    for command, params in (
        ("ingest", ["--input", str(cohort / "augmented.json"), "--manifest", str(cohort / "augmented.manifest.json"),
                    "--format", "root", "--source-kind", "synthetic", "--out", str(out / "raw")]),
        ("validate", ["--input", str(out / "raw"), "--out", str(out / "clean")]),
        ("features", ["--input", str(out / "clean"), "--source-kind", "synthetic", "--out", str(out / "features")]),
    ):
        if cli.main([command, *params]) != 0:
            raise ValueError(f"Delivery stage failed: {command}; diagnostic files retained in {out}")
    quality = json.loads((out / "clean/quality_report.json").read_bytes())
    if (quality["sessions"]["valid"] != manifest["counts"]["total_sessions"] or
            quality["responses"]["valid"] != manifest["counts"]["responses"]):
        raise ValueError("Delivery validation counts disagree with approved cohort")
    result = refit_augmented_lr(source_features, out / "features", config, original / "comparison",
                                original / "final", approval=approval)
    bank = json.loads((ROOT / "content/question_bank.json").read_bytes())
    bundle = export_model_bundle(result, out / "bundle", bank=bank)
    portable = export_portable_lr(out / "bundle", model_version=bundle["model_version"], bank=bank)
    write_json(out / "game-lr.json", portable)
    vectors = run_path(str(ROOT / "ml/scripts/generate-inference-vectors.py"))["generate_vectors"](
        out / "bundle", expected_model_version=bundle["model_version"], bank=bank, trusted_local=True)
    write_json(out / "vectors.json", vectors)
    dataset = load_feature_dataset(out / "features")
    values = project_model_inputs(REGISTRY["logistic_regression"], dataset.rows)
    expected = result.models["logistic_regression"].model.predict(values)
    actual = [predict_portable_lr(portable, [row["features"][key] for key in portable["ordered_feature_names"]])
              for row in dataset.rows]
    difference = float(np.max(np.abs(np.asarray(actual) - expected)))
    if difference > 1e-12:
        raise ValueError(f"Portable preprocessing or coefficient mismatch: {difference}")
    replay = subprocess.run(["node", str(ROOT / "ml/scripts/replay-game-lr.mjs"),
                             str(out / "game-lr.json"), str(out / "vectors.json")],
                            check=True, capture_output=True, text=True)
    receipt = {
        "status": "passed", "model_version": bundle["model_version"], "bundle_schema": bundle["schema_version"],
        "parameters": portable["parameters"], "training": result.dataset_summary,
        "cohort": manifest["counts"], "tuning": {"dataset": final["dataset"],
                                                   "final_tuning_fingerprint": final["final_tuning_fingerprint"]},
        "approval_fingerprint": fingerprint(approval),
        "python_portable_parity": {"rows": len(dataset.rows), "max_abs_difference": difference},
        "javascript_vectors": json.loads(replay.stdout),
        "files": {name: raw_sha256(out / name) for name in ("game-lr.json", "vectors.json", "approval.json")},
    }
    write_json(out / "delivery-receipt.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cohort", type=Path, required=True)
    parser.add_argument("--tuning-run", type=Path, required=True)
    parser.add_argument("--source-features", type=Path, required=True)
    parser.add_argument("--reviewer", required=True)
    parser.add_argument("--review-reference", required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(deliver(args), indent=2))


if __name__ == "__main__":
    main()
