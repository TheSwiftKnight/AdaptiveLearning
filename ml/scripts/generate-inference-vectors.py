"""Generate T9 reference vectors from a trusted, already-fitted local Bundle."""

import argparse
import json
from dataclasses import asdict, replace
from pathlib import Path

from adaptive_ml.delivery.inference import InferencePredictor
from adaptive_ml.delivery.inference_contract import (
    CONTRACT_VERSION, HistoryResponse, InferenceContract, InferenceRequest,
)
from adaptive_ml.delivery.reload import validate_model_bundle
from adaptive_ml.delivery.bundle import PROJECTED_BUNDLE_VERSIONS
from adaptive_ml.features.build import ChildProfile, SessionContext, build_one
from adaptive_ml.features.schema import dataset_feature_names, project_features
from adaptive_ml.models.config import RELOAD_ATOL
from adaptive_ml.models.irt import MODEL_ID as IRT_MODEL_ID


VECTOR_VERSION = "t9-cross-language-v1"


def synthetic_inputs(bank):
    items = sorted((item for item in bank["items"] if 1 <= item["level"] <= 5), key=lambda item: item["item_id"])
    if len(items) < 5:
        raise ValueError("Test vectors require three formal history items and at least two distinct candidates")
    context = SessionContext("vector-session-01", "vector-child-01", bank["bank_version"], 2, "B")
    profile = ChildProfile(context, 60)
    history = []
    for seq_num, item in enumerate(items[:3], 1):
        correct = item["correct_option_id"]
        selected = correct if seq_num != 2 else min(
            option["option_id"] for option in item["options"] if option["option_id"] != correct
        )
        history.append(HistoryResponse(context, item["item_id"], seq_num, selected, 2.0 + seq_num, seq_num - 1))

    # Keep one available candidate per level, using the same order in every case.
    by_level = {}
    for item in items[3:]:
        by_level.setdefault(item["level"], item["item_id"])
    candidates = tuple(by_level[level] for level in sorted(by_level))
    if len(candidates) < 2:
        candidates = tuple(item["item_id"] for item in items[3:5])
    return profile, tuple(history), candidates


def model_metadata(manifest):
    metadata = {}
    for model_id, model in sorted(manifest["models"].items()):
        tolerance = RELOAD_ATOL.get(model_id, RELOAD_ATOL["default"])
        metadata[model_id] = {
            **{key: model[key] for key in (
                "implementation_version", "input_contract", "feature_set", "ordered_feature_names",
                "preprocessing", "serialization_format", "package_versions",
            )},
            "tolerances": {
                "python_atol": tolerance,
                "cross_language_atol": 1e-6 if model_id == IRT_MODEL_ID else tolerance,
                "cross_language_comparison": "lt" if model_id == IRT_MODEL_ID else "lte",
                "rtol": 0,
            },
        }
    return metadata


def generate_vectors(path, *, expected_model_version, bank, trusted_local):
    binding = {"expected_model_version": expected_model_version, "bank": bank, "trusted_local": trusted_local}
    manifest = validate_model_bundle(path, **binding)
    contract = InferenceContract._from_validated_manifest(manifest, bank)
    predictor = InferencePredictor(path, **binding)
    profile, history, candidates = synthetic_inputs(bank)
    model_ids = sorted(manifest["models"])
    cases = {}
    approved = manifest["schema_version"] in PROJECTED_BUNDLE_VERSIONS
    for case_id, prefix, seq_num, mode in (
        ("empty_history", (), 1, "sequential"),
        ("three_response_prefix", history, 4, "sequential"),
        ("frozen_prefix", history, 8, "frozen_prefix"),
    ):
        request = InferenceRequest(model_ids[0], profile, prefix, candidates, seq_num, mode)
        prepared = contract.prepare(request)
        shared_request = asdict(request)
        del shared_request["model_id"]
        cases[case_id] = {
            "request": shared_request,
            "features": [
                {
                    "question_id": candidate.question_id,
                    "values": project_features(build_one(profile, prepared.response_history, candidate, mode=mode)),
                }
                for candidate in prepared.candidates
            ],
            "expected_by_model": {
                model_id: asdict(predictor.predict(replace(request, model_id=model_id)))
                for model_id in model_ids
            },
        }
        if approved:
            names = dataset_feature_names()
            cases[case_id]["inputs_by_model"] = {
                model_id: [{"question_id": row["question_id"],
                            "values": [row["values"][names.index(column)]
                                       for column in manifest["models"][model_id]["ordered_feature_names"]]}
                           for row in cases[case_id]["features"]]
                for model_id in model_ids if manifest["models"][model_id]["ordered_feature_names"] is not None
            }

    source = manifest["input_provenance"]
    return {
        "schema_version": "t9-cross-language-v2" if approved else VECTOR_VERSION,
        "source": "fabricated",
        "inference_schema_version": CONTRACT_VERSION,
        "bundle": {
            **{key: manifest[key] for key in (
                "schema_version", "model_version", "purpose", "formal_research_eligible", "runtime",
            )},
            **{key: source[key] for key in (
                "bank_version", "bank_fingerprint", "feature_schema_version", "feature_schema_fingerprint",
            )},
        },
        "features": {"ordered_feature_names": dataset_feature_names(), "atol": RELOAD_ATOL["default"], "rtol": 0},
        "models": model_metadata(manifest),
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--bank", type=Path, required=True)
    parser.add_argument("--expected-model-version", required=True)
    parser.add_argument("--trusted-local", action="store_true", required=True)
    parser.add_argument("--out", type=Path, required=True, help="New JSON file outside the Bundle")
    args = parser.parse_args()
    try:
        if args.out.resolve().is_relative_to(args.bundle.resolve()):
            raise ValueError("Vector output must be outside the Bundle")
        if args.out.exists():
            raise FileExistsError(f"Vector output already exists: {args.out}")
        document = generate_vectors(
            args.bundle, expected_model_version=args.expected_model_version,
            bank=json.loads(args.bank.read_bytes()), trusted_local=args.trusted_local,
        )
        payload = json.dumps(document, indent=2, ensure_ascii=True, allow_nan=False) + "\n"
        with args.out.open("x", encoding="utf-8", newline="\n") as output:
            output.write(payload)
    except (ValueError, OSError) as error:
        parser.exit(2, f"{error}\n")
    print(args.out)


if __name__ == "__main__":
    main()
