"""Write canonical evaluation tables and record their input and output identities."""

from collections import Counter
from importlib.metadata import version
from operator import itemgetter
from platform import python_version

from ..data.ingest import fingerprint
from ..models.artifacts import raw_sha256, write_json, write_jsonl
from ..models.registry import REGISTRY
from .cold_start import STATIC_MODELS
from .config import COLD_START_K, COLD_START_SEQUENCES
from .metrics import METRIC_DIRECTIONS
from .presentation import write_presentation


ARTIFACT_VERSION = "t7-artifacts-v1"
REPORT_VERSION = "t7-report-v1"
SCOPE_KEY = ("scenario", "k", "scope", "scope_id")
MODEL_KEY = (*SCOPE_KEY, "model_id")
TABLE_KEYS = {
    "sequential_metrics.jsonl": (*MODEL_KEY, "metric", "statistic"),
    "paired_comparisons.jsonl": (*SCOPE_KEY, "left_model_id", "right_model_id", "metric"),
    "calibration_bins.jsonl": (*MODEL_KEY, "bin_id"),
    "probability_histogram.jsonl": (*MODEL_KEY, "bin_id"),
    "entity_summaries.jsonl": MODEL_KEY,
}
COLD_START_TABLE_KEYS = {
    "cold_start_predictions.jsonl": ("scenario", "k", "model_id", "session_id", "seq_num"),
    "cold_start_metrics.jsonl": (*MODEL_KEY, "metric", "statistic"),
}
BOOTSTRAP_TABLE_KEYS = {
    "bootstrap_intervals.jsonl": (*MODEL_KEY, "comparison", "reference_model_id", "reference_k", "metric"),
    "calibration_intervals.jsonl": (*MODEL_KEY, "bin_id"),
}


def _write_tables(stage, tables):
    metadata = {}
    keys = {**TABLE_KEYS, **COLD_START_TABLE_KEYS, **BOOTSTRAP_TABLE_KEYS}
    for name, rows in tables.items():
        fields = keys[name]
        key = itemgetter(*fields)
        ordered = sorted(({"schema_version": ARTIFACT_VERSION, **row} for row in rows), key=key)
        if len({key(row) for row in ordered}) != len(ordered):
            raise ValueError(f"Duplicate evaluation table key: {name}")
        path = stage / name
        write_jsonl(path, ordered)
        metadata[name] = {"schema_version": ARTIFACT_VERSION, "primary_key": list(fields),
                          "ordering": "ascending_primary_key", "row_count": len(ordered),
                          "semantic_fingerprint": fingerprint(ordered)}
    return metadata


def _summary(inputs, xgboost, mode, purpose):
    run = inputs.training_report["run"]
    provenance = inputs.split.report["input_provenance"]
    responses = len(inputs.responses)
    six_model_coverage = set(inputs.models) == REGISTRY.keys()
    sequential = mode != "cold-start"
    eligibility = [] if purpose == "research" else ["engineering_purpose"]
    if not provenance["formal_research_eligible"]:
        eligibility.append("source_not_formal_research_eligible")
    if not six_model_coverage:
        eligibility.append("evaluation_model_subset")
    return {
        "status": "completed", "requested_scope_complete": True, "six_model_coverage": six_model_coverage,
        "training_comparison_complete": run["comparison_complete"], "training_test_only": run["test_only"],
        "source_formal_research_eligible": provenance["formal_research_eligible"], "formal_evaluation_eligible": not eligibility,
        "eligibility_reasons": eligibility, "training_budget": run["budget"], "training_purpose": run["purpose"],
        "model_ids": list(inputs.models), "training_model_ids": run["completed_models"],
        "outer_fold_count": run["actual_fold_count"],
        "verified_fold_model_count": sum(map(len, inputs.manifest["model_training_identities"].values())),
        "evaluated_oof_count": responses * len(inputs.models) if sequential else 0,
        "verified_training_oof_count": responses * len(run["completed_models"]),
        "oof_count_by_model": dict.fromkeys(inputs.models, responses) if sequential else {},
        "xgboost_shared_policy_verified": xgboost is not None and xgboost["shared_policy_verified"],
    }


def _cold_start_summary(tables, models):
    support_fields = ("row_count", "child_count", "session_count", "positive_count", "negative_count")
    pooled = {row["k"]: {field: row[field] for field in support_fields}
              for row in tables["cold_start_metrics.jsonl"]
              if row["scope"] == "pooled" and row["model_id"] == models[0] and row["metric"] == "brier_score"}
    return {
        "prefix_lengths": list(COLD_START_K), "target_sequences": list(COLD_START_SEQUENCES),
        "prediction_count": len(tables["cold_start_predictions.jsonl"]), "common_coverage_verified": True,
        "static_models_verified": sorted(set(models).intersection(STATIC_MODELS)),
        "support_by_k": [{"k": k, **pooled[k]} for k in COLD_START_K],
    }


def write_evaluation(stage, inputs, config, tables, unrequested, xgboost, *, training_details=None):
    table_metadata = _write_tables(stage, tables)
    provenance = dict(inputs.split.report["input_provenance"])
    provenance.pop("input_artifact_sha256")
    training_keys = ("schema_version", "configuration_fingerprint", "training_run_fingerprint",
                     "model_training_identities", "oof_fingerprints")
    identity = {
        "schema_version": ARTIFACT_VERSION,
        "implementation_version": f"t7-{config.mode}-v2",
        "dataset": provenance, "split": inputs.split.report["fingerprints"],
        "training": {key: inputs.manifest[key] for key in training_keys},
        "evaluation_configuration": config.document(), "evaluation_configuration_fingerprint": config.fingerprint,
        "dependency_versions": {
            "python": python_version(), **{name: version(name) for name in ("numpy", "scipy", "scikit-learn")},
        },
        "table_semantic_fingerprints": {name: item["semantic_fingerprint"] for name, item in table_metadata.items()},
    }
    identity_fingerprint = fingerprint(identity)
    support = inputs.split.report["dataset_summary"]
    summary = {
        **_summary(inputs, xgboost, config.mode, config.purpose), "schema_version": ARTIFACT_VERSION,
        "evaluation_profile": config.profile, "mode": config.mode,
        "support": {key: support[key] for key in ("child_count", "session_count", "response_count",
                                                  "correct_count", "incorrect_count")},
        "evaluation_run_fingerprint": identity_fingerprint,
        "bootstrap": {**config.document()["bootstrap_policy"],
                      "interval_row_count": len(tables["bootstrap_intervals.jsonl"]),
                      "calibration_interval_row_count": len(tables.get("calibration_intervals.jsonl", ()))},
        "presentation": {"version": REPORT_VERSION, "entrypoint": "report/index.html"},
    }
    if config.mode != "sequential":
        summary["cold_start"] = _cold_start_summary(tables, inputs.models)
    metrics = tables.get("sequential_metrics.jsonl", []) + tables.get("cold_start_metrics.jsonl", [])
    undefined = Counter(row["reason"] for row in metrics if row["reason"] is not None)
    if training_details is None:
        training_details = {
            "training_settings": {model: inputs.training_config.document()["model_settings"][model]
                                  for model in inputs.models},
            "training_seed": inputs.training_config.document()["master_seed"],
            "training_config_version": inputs.training_config.document()["schema_version"],
        }
    write_json(stage / "evaluation_config.json", config.document())
    write_json(stage / "evaluation_report.json", {
        **summary, **training_details,
        "metric_definitions": {key: {"direction": direction, "ideal_value": ideal}
                                          for key, (direction, ideal) in METRIC_DIRECTIONS.items()},
        "unrequested_comparisons": unrequested, "undefined_metric_counts": dict(undefined),
        "xgboost_comparison": xgboost,
    })
    presentation = write_presentation(stage, table_metadata, identity)
    paths = (*tables, "evaluation_config.json", "evaluation_report.json", *presentation)
    write_json(stage / "manifest.json", {
        "schema_version": ARTIFACT_VERSION, "evaluation_run_fingerprint": identity_fingerprint,
        "semantic_identity": identity, "tables": table_metadata,
        "artifact_raw_sha256": {name: raw_sha256(stage / name) for name in paths},
    })
    return summary
