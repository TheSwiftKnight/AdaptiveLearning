"""Publish a trusted local Python engineering bundle from a full-data refit."""

import os
import platform
from pathlib import Path
from tempfile import TemporaryDirectory

from ..data.ingest import fingerprint
from ..data.validate import ValidationPolicy, index_bank
from ..features.schema import feature_names, schema_document
from ..models.artifacts import input_contract, publish_directory, raw_sha256, write_json
from ..models.irt import FIT_DIAGNOSTICS_REF, MODEL_ID as IRT_MODEL_ID
from ..models.registry import REGISTRY
from .refit import APPROVED_REFIT_VERSION, REFIT_VERSION, RefitResult
from .augmented import AUGMENTED_REFIT_VERSION


BUNDLE_VERSION = "t8-engineering-bundle-v1"
APPROVED_BUNDLE_VERSION = "t8-engineering-bundle-v2"
AUGMENTED_BUNDLE_VERSION = "t8-engineering-bundle-v3"
PROJECTED_BUNDLE_VERSIONS = (APPROVED_BUNDLE_VERSION, AUGMENTED_BUNDLE_VERSION)
PREPROCESSING = {
    "per_level_mean": {"method": "none"},
    "per_level_irt": {"method": "none"},
    "logistic_regression": {"method": "fitted_pipeline", "steps": ["imputer", "scaler"],
                            "missing_value_policy": "nullable null to NaN, fitted median imputation"},
    "random_forest": {"method": "fitted_pipeline", "steps": ["imputer"],
                      "missing_value_policy": "nullable null to NaN, fitted median imputation"},
    "xgboost_static": {"method": "native_missing", "missing_value_policy": "reject missing static values"},
    "xgboost_optimized": {"method": "native_missing",
                         "missing_value_policy": "nullable null to NaN, learned default split directions"},
}


def _validate_refit(result):
    config = result.configuration
    training = config["training_configuration"]
    source = result.input_provenance
    research = config["purpose"] == "research"
    if research:
        if (config["schema_version"] != APPROVED_REFIT_VERSION or training["purpose"] != "research"
                or source["source_kind"] != "real" or source["metadata_mode"] != "current"
                or source["formal_research_eligible"] is not True
                or not 0 < source["formal_round1_eligible_sessions"] == result.dataset_summary["session_count"]):
            raise ValueError("Research Bundle requires an approved eligible current real refit")
    elif (config["schema_version"] not in (REFIT_VERSION, APPROVED_REFIT_VERSION, AUGMENTED_REFIT_VERSION) or config["purpose"] != "engineering"
            or training["purpose"] != "engineering" or source["source_kind"] not in ("synthetic", "fixture")
            or source["formal_research_eligible"] is not False or source["formal_round1_eligible_sessions"] != 0):
        raise ValueError("Bundle export requires an Engineering refit on synthetic or fixture data")
    if (fingerprint(config) != result.configuration_fingerprint
            or fingerprint(training) != config["training_configuration_fingerprint"]):
        raise ValueError("Refit configuration fingerprint mismatch")
    ids = config["approval"]["binding"]["models"] if research else training["models"]
    if not ids or len(ids) != len(result.models) or set(ids) != result.models.keys() or set(ids) - REGISTRY.keys():
        raise ValueError("Refit model selection does not match the configured production models")
    for model_id, fitted in result.models.items():
        if fitted.implementation_version != REGISTRY[model_id].implementation_version:
            raise ValueError(f"Refit implementation version mismatch for {model_id}")


def _inference_examples(bank, source):
    if (bank.get("bank_version") != source["bank_version"]
            or fingerprint(bank) != source["bank_fingerprint"]):
        raise ValueError("Inference example bank version or fingerprint disagrees with the refit")
    items = index_bank(bank, ValidationPolicy(source["validation_policy_version"]))
    ids = sorted(item_id for item_id, item in items.items() if 1 <= item["level"] <= 5)
    if len(ids) < 4:
        raise ValueError("Inference examples require four distinct formal bank items")
    context = {"child_id": "example-child", "session_id": "example-session",
               "bank_version": source["bank_version"], "round": 2, "condition": "B"}
    profile = {"age_month": 60, "context": context}

    def question(item_id, seq):
        item = items[item_id]
        return {"context": context, "question_id": item_id, "seq_num": seq,
                "question_difficulty": item["level"], "question_type": item["question_type"],
                "n_options": item["n_options"]}

    history = [{"question": question(item_id, seq), "is_correct": seq != 2,
                "response_time": 2.0 + seq, "audio_replays": 0}
               for seq, item_id in enumerate(ids[:3], start=1)]
    return {
        "source": "fabricated",
        "cases": {
            "empty_history": {"child_profile": profile, "response_history": [],
                              "candidate_question": question(ids[3], 1)},
            "three_response_prefix": {"child_profile": profile, "response_history": history,
                                      "candidate_question": question(ids[3], 4)},
        },
    }


def check_bundle_destination(out: str | Path, features_dir: Path) -> Path:
    out = Path(out)
    if not out.name or out.name in (".", ".."):
        raise ValueError("Supply a named bundle output directory")
    out = out.parent.resolve() / out.name
    if os.path.lexists(out):
        raise FileExistsError(f"Bundle output already exists: {out}")
    if out.is_relative_to(features_dir.resolve()):
        raise ValueError("Bundle output must be outside the T4 feature directory")
    return out


def export_model_bundle(result: RefitResult, out: str | Path, *, bank: dict, verify=None) -> dict:
    """Publish a new bundle after any requested verification of the staged files."""
    out = check_bundle_destination(out, result.features_dir)

    _validate_refit(result)
    source = result.input_provenance
    schema = schema_document()
    if (schema["schema_version"] != source["feature_schema_version"]
            or fingerprint(schema) != source["feature_schema_fingerprint"]):
        raise ValueError("Refit feature schema does not match the installed feature builder")
    examples = _inference_examples(bank, source)

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent, prefix=".t8-") as temporary:
        stage = Path(temporary) / "bundle"
        stage.mkdir()
        manifest = _write_bundle(stage, result, schema, examples)
        if manifest["schema_version"] in PROJECTED_BUNDLE_VERSIONS:
            from .parity import verify_prediction_parity
            from .reload import load_model_bundle

            restored = load_model_bundle(stage, expected_model_version=manifest["model_version"], bank=bank,
                                         trusted_local=True)
            verify_prediction_parity(result.models, restored, examples, model_metadata=manifest["models"])
        if verify is not None:
            verify(stage, manifest, examples)
        publish_directory(stage, out)
    return manifest


def bundle_input_contract(spec, configuration):
    fields = input_contract(spec)
    if configuration["schema_version"] in (APPROVED_REFIT_VERSION, AUGMENTED_REFIT_VERSION) and spec.feature_set is not None:
        from ..experiments.features import resolve_projection

        names = configuration["approval"]["binding"]["selections"][spec.model_id]["feature_names"]
        projection = resolve_projection({"kind": "custom", "columns": names})
        if list(projection.names) != names:
            raise ValueError("Approved bundle projection must use canonical T4 order")
        if spec.model_id == "xgboost_static" and set(names) - set(feature_names("static")):
            raise ValueError("Approved Static XGBoost projection includes historical columns")
        fields.update(feature_set="custom", ordered_feature_names=names, feature_dimension=len(names))
    return fields


def _write_bundle(stage, result, schema, examples):
    documents = {
        "feature_schema.json": schema,
        "refit_config.json": result.configuration,
        "training_summary.json": result.dataset_summary,
        "inference_examples.json": examples,
    }
    models = {}
    model_files = []
    for model_id in result.models:
        fitted = result.models[model_id]
        spec = REGISTRY[model_id]
        directory = stage / "models" / model_id
        directory.mkdir(parents=True)
        artifact = f"models/{model_id}/{spec.codec.filename}"
        spec.codec.save(fitted.model, stage / artifact)
        model_files.append(artifact)
        # The IRT codec has a relative diagnostics reference shared with T6.
        summary_name = FIT_DIAGNOSTICS_REF.split("#")[0] if model_id == IRT_MODEL_ID else "training_summary.json"
        summary_path = f"models/{model_id}/{summary_name}"
        documents[summary_path] = {"training_diagnostics": fitted.diagnostics}
        models[model_id] = {
            **bundle_input_contract(spec, result.configuration),
            "artifact_path": artifact,
            "summary_path": summary_path,
            "serialization_format": spec.codec.format,
            "implementation_version": fitted.implementation_version,
            "package_versions": fitted.package_versions,
            "preprocessing": PREPROCESSING[model_id],
        }

    for path, document in documents.items():
        write_json(stage / path, document)
    payload = {
        "schema_version": (AUGMENTED_BUNDLE_VERSION if result.configuration["schema_version"] == AUGMENTED_REFIT_VERSION
                           else APPROVED_BUNDLE_VERSION if result.configuration["schema_version"] == APPROVED_REFIT_VERSION
                           else BUNDLE_VERSION),
        "status": "complete",
        "purpose": result.configuration["purpose"],
        "intended_use": "local_python_inference",
        "formal_research_eligible": result.configuration["purpose"] == "research",
        "input_provenance": result.input_provenance,
        "input_raw_sha256": result.input_raw_sha256,
        "refit_configuration_fingerprint": result.configuration_fingerprint,
        "training_configuration_fingerprint": result.configuration["training_configuration_fingerprint"],
        "runtime": {"implementation": platform.python_implementation(), "python_version": platform.python_version()},
        "models": models,
        "artifact_raw_sha256": {path: raw_sha256(stage / path) for path in sorted([*documents, *model_files])},
    }
    identity = fingerprint(payload)
    manifest = {**payload, "bundle_fingerprint": identity, "model_version": f"t8-eng-{identity}"}
    write_json(stage / "manifest.json", manifest)
    return manifest
