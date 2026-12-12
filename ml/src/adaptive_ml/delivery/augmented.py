"""Refit an approved real-only LR selection on a validated augmented cohort."""

from copy import deepcopy
from dataclasses import replace
from math import isfinite
from pathlib import Path

from ..data.ingest import fingerprint
from ..experiments.approval import validate_approval
from ..experiments.features import FeatureProjection
from ..experiments.search import candidate_configuration, fit_model, projection_spec
from ..features.artifacts import load_feature_dataset
from ..features.dataset import _digest
from ..features.schema import feature_names
from ..models.inputs import TrainingInputs, project_model_inputs, targets
from ..models.registry import REGISTRY, package_versions
from .refit import RefitResult, RefittedModel


AUGMENTED_REFIT_VERSION = "t8-augmented-refit-v1"


def validate_transfer(document, manifest):
    """Check the two independent dataset bindings in a portable v3 bundle."""
    source = document["tuning_provenance"]
    target = document["target_binding"]
    approval = document["approval"]
    binding = approval["binding"]
    cohort = document["cohort"]
    names = list(feature_names("optimized"))
    selection = binding["selections"]["logistic_regression"]
    params = selection["parameters"]
    c = params.get("C")
    if (document["schema_version"] != AUGMENTED_REFIT_VERSION
            or document["purpose"] != "engineering" or manifest["purpose"] != "engineering"
            or manifest["formal_research_eligible"] is not False
            or manifest["input_provenance"]["source_kind"] != "synthetic"
            or approval.get("schema_version") != "t10-manual-approval-v1"
            or approval.get("decision") != "approved"
            or any(type(approval.get(k)) is not str or not approval[k].strip()
                   for k in ("reviewer", "review_reference"))
            or fingerprint(approval) != document["approval_fingerprint"]
            or source["source_kind"] != "real" or source["metadata_mode"] != "current"
            or source["formal_research_eligible"] is not True
            or binding["dataset"] != source["feature_dataset_fingerprint"]
            or binding["models"] != ["logistic_regression"]
            or set(binding["selections"]) != {"logistic_regression"}
            or set(manifest["models"]) != {"logistic_regression"}
            or selection["feature_names"] != names
            or set(params) != {"C", "class_weight"}
            or type(c) not in (int, float) or not isfinite(c) or not 1e-4 <= c <= 100
            or params["class_weight"] not in (None, "balanced")
            or not all(_digest(binding[k]) for k in ("dataset", "comparison", "experiment", "final_tuning_fingerprint"))
            or target != {"dataset": manifest["input_provenance"]["feature_dataset_fingerprint"],
                          "feature_raw_sha256": manifest["input_raw_sha256"]}
            or set(cohort) != {"real_sessions", "synthetic_sessions", "real_rows_fingerprint"}
            or any(type(cohort[k]) is not int or cohort[k] <= 0
                   for k in ("real_sessions", "synthetic_sessions"))
            or cohort["real_sessions"] != source["formal_round1_eligible_sessions"]
            or not _digest(cohort["real_rows_fingerprint"])):
        raise ValueError("Invalid augmented LR source/target binding")
    for key in ("bank_version", "bank_fingerprint", "plans_fingerprint", "feature_schema_fingerprint"):
        if source[key] != manifest["input_provenance"][key]:
            raise ValueError("Augmented LR metadata differs from tuning metadata")
    hashes = binding["feature_raw_sha256"]
    if set(hashes) != {"features.jsonl", "feature_schema.json", "feature_report.json"} or not all(
            _digest(x) for x in hashes.values()):
        raise ValueError("Invalid real-only tuning artifact hashes")


def refit_augmented_lr(source_features, target_features, experiment, comparison_dir, final_dir, *, approval):
    source = load_feature_dataset(source_features)
    target = load_feature_dataset(target_features)
    final = validate_approval(approval, expected_approval_fingerprint=None, dataset=source, config=experiment,
                              comparison_dir=comparison_dir, final_dir=final_dir)
    if final["models"] != ["logistic_regression"]:
        raise ValueError("Augmented transfer supports exactly Logistic Regression")
    if (source.provenance["source_kind"] != "real" or not source.provenance["formal_research_eligible"]
            or target.provenance["source_kind"] != "synthetic"):
        raise ValueError("Augmented transfer requires real tuning and synthetic target data")
    source_keys = {(row["session_id"], row["seq_num"]) for row in source.rows}
    retained = tuple({**row, "source_kind": "real"} for row in target.rows
                     if (row["session_id"], row["seq_num"]) in source_keys)
    if fingerprint(retained) != fingerprint(source.rows):
        raise ValueError("Augmented cohort must preserve every real tuning response and feature")
    real_children = {row["child_id"] for row in source.rows}
    extra = [row for row in target.rows if (row["session_id"], row["seq_num"]) not in source_keys]
    if not extra or real_children & {row["child_id"] for row in extra}:
        raise ValueError("Synthetic children must be disjoint from real tuning children")
    selection = final["selections"]["logistic_regression"]
    training = replace(experiment.training, purpose="engineering", models=("logistic_regression",))
    document = {
        "schema_version": AUGMENTED_REFIT_VERSION, "purpose": "engineering", "seed": experiment.tuning.seed,
        "training_configuration": training.document(), "training_configuration_fingerprint": training.fingerprint,
        "approval": deepcopy(approval), "approval_fingerprint": fingerprint(approval), "xgboost_rounds": {},
        "tuning_provenance": source.provenance,
        "target_binding": {"dataset": target.provenance["feature_dataset_fingerprint"],
                           "feature_raw_sha256": target.raw_sha256},
        "cohort": {"real_sessions": source.summary["session_count"],
                   "synthetic_sessions": target.summary["session_count"] - source.summary["session_count"],
                   "real_rows_fingerprint": fingerprint(retained)},
    }
    validate_transfer(document, {"purpose": "engineering", "formal_research_eligible": False,
                                "input_provenance": target.provenance, "input_raw_sha256": target.raw_sha256,
                                "models": {"logistic_regression": {}}})
    projection = FeatureProjection(tuple(selection["feature_names"]))
    spec = REGISTRY["logistic_regression"]
    settings, rounds = candidate_configuration(training, spec.model_id, selection["parameters"])
    inputs = TrainingInputs(project_model_inputs(projection_spec(spec, projection), target.rows),
                            targets(target.rows), tuple(row["child_id"] for row in target.rows))
    model, diagnostics = fit_model(spec, settings, experiment.tuning.seed, inputs, projection, rounds)
    fitted = RefittedModel(model, diagnostics, spec.implementation_version, package_versions(spec))
    return RefitResult(document, fingerprint(document), target.provenance, target.raw_sha256,
                       target.summary, {spec.model_id: fitted}, Path(target_features).resolve())
