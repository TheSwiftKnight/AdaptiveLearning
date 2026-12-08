"""Bind a researcher's explicit selection and approval to immutable experiment evidence."""

import json
from pathlib import Path
from tempfile import mkdtemp

from ..data.ingest import canonical, fingerprint
from ..features.artifacts import load_feature_dataset
from ..features.dataset import _digest
from ..models.artifacts import artifact_path, publish_directory, raw_sha256, write_json
from ..models.config import _models, _unique_object
from ..models.registry import REGISTRY
from .artifacts import _document
from .config import TABULAR_MODELS
from .evaluation import COMPARISON_VERSION
from .nested import _Progress, _append
from .search import inner_partitions, parameter_candidates, select_candidate


FINAL_VERSION = "t10-final-tuning-v1"
APPROVAL_VERSION = "t10-manual-approval-v1"


def _evidence(root, version, identity_key, expected):
    root = Path(root).resolve()
    document = _document(root / "manifest.json")
    identity = {key: value for key, value in document.items() if key != identity_key}
    if document.get("schema_version") != version or not expected == document.get(identity_key) == fingerprint(identity):
        raise ValueError(f"{version} evidence fingerprint mismatch")
    for relative, digest in document["files"].items():
        if raw_sha256(artifact_path(root, relative)) != digest:
            raise ValueError(f"{version} evidence file changed: {relative}")
    return document


def _comparison(path, expected, dataset, config):
    result = _evidence(path, COMPARISON_VERSION, "comparison_fingerprint", expected)
    if config.training.purpose == "research" and not dataset.provenance["formal_research_eligible"]:
        raise ValueError("Research requires eligible current real Round 1 data")
    if (result["purpose"] != config.training.purpose
            or result["dataset"] != dataset.provenance["feature_dataset_fingerprint"]
            or result["feature_raw_sha256"] != dataset.raw_sha256 or result["experiment"] != config.fingerprint
            or result["models"] != sorted(REGISTRY) or result["mode"] not in ("sequential", "both")):
        raise ValueError("Final tuning requires matching six-model sequential comparison evidence")
    return result


def run_final_tuning(features_dir, comparison_dir, config, out, *, model_ids, expected_comparison_fingerprint,
                     progress=None):
    """Tune only explicitly chosen models using Group CV over the full T4 dataset."""
    models = sorted(_models(model_ids, REGISTRY))
    dataset = load_feature_dataset(features_dir)
    evidence = _comparison(comparison_dir, expected_comparison_fingerprint, dataset, config)
    sources = (Path(features_dir).resolve(), Path(comparison_dir).resolve())
    out = Path(out).resolve()
    if out.exists() or any(out.is_relative_to(path) for path in sources):
        raise ValueError("Final tuning requires a new output directory outside its inputs")
    policy = config.tuning
    parts, split = inner_partitions(dataset.rows, policy.inner_folds)
    selections = {}
    out.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(mkdtemp(dir=out.parent, prefix=".t10-final-"))
    tracker = _Progress(stage, progress)
    try:
        grids = {model: parameter_candidates(policy, TABULAR_MODELS[model])
                 for model in models if model in TABULAR_MODELS}
        tracker.planned_fits = policy.inner_folds * sum(len(grid) * len(config.feature_sets[model])
                                                     for model, grid in grids.items())
        tracker.finish()
        write_json(stage / "assignments.json", split)
        for model in models:
            selections[model] = None
            if model in grids:
                def record(candidate):
                    _append(stage / f"{model}.jsonl", candidate)

                # The full-cohort CV uses outer coordinate zero in the existing inner-fit seed formula.
                selections[model] = select_candidate(REGISTRY[model], config, 0, dataset.rows, parts,
                                                     grids[model], record, tracker)
        deterministic_files = [path for path in stage.iterdir() if path.name != "progress.jsonl"]
        identity = {"schema_version": FINAL_VERSION, "purpose": config.training.purpose, "score_use": "tuning_only",
                    "dataset": evidence["dataset"], "feature_raw_sha256": dataset.raw_sha256,
                    "experiment": config.fingerprint, "comparison": expected_comparison_fingerprint,
                    "models": models, "selections": selections, "split": fingerprint(split),
                    "files": {path.name: raw_sha256(path) for path in deterministic_files}}
        manifest = {**identity, "final_tuning_fingerprint": fingerprint(identity)}
        write_json(stage / "manifest.json", manifest)
        write_json(stage / "cost.json", tracker.cost())
        tracker.start("publish")
        publish_directory(stage, out)
    except (Exception, KeyboardInterrupt) as error:
        try:
            tracker.fail(error)
        except OSError as diagnostic_error:
            error.add_note(f"Could not write final tuning diagnostics: {diagnostic_error}")
        if isinstance(error, KeyboardInterrupt):
            raise
        raise ValueError(f"Final tuning failed during {tracker.work['phase']}; diagnostics at {stage}: {error}") from error
    return manifest


def _approval_binding(final):
    return {key: final[key] for key in ("dataset", "feature_raw_sha256", "experiment", "comparison", "models",
                                      "final_tuning_fingerprint", "selections")}


def _check_final_selections(final_dir, final, config):
    models = sorted(_models(final["models"], REGISTRY))
    if models != final["models"] or set(models) != final["selections"].keys():
        raise ValueError("Final tuning model inventory mismatch")
    for model in models:
        selected = final["selections"][model]
        if model not in TABULAR_MODELS:
            if selected is not None:
                raise ValueError(f"Fixed model cannot have a search result: {model}")
            continue
        relative = f"{model}.jsonl"
        if relative not in final["files"]:
            raise ValueError(f"Missing bound final search record for {model}")
        rows = [json.loads(line, object_pairs_hook=_unique_object)
                for line in artifact_path(final_dir, relative).read_bytes().splitlines()]
        admissible = {canonical({"feature_names": projection.names, "parameters": parameters})
                      for projection in config.feature_sets[model]
                      for parameters in parameter_candidates(config.tuning, TABULAR_MODELS[model])}
        observed = {canonical({key: row[key] for key in ("feature_names", "parameters")}) for row in rows}
        if len(rows) != len(admissible) or observed != admissible:
            raise ValueError(f"Final search candidates do not match the experiment for {model}")
        best = min(rows, key=lambda row: config.tuning.rank_key(row["score"], row["feature_names"], row["parameters"]))
        if canonical(best) != canonical(selected):
            raise ValueError(f"Final search selection is inconsistent for {model}")


def approval_request(final_dir, *, expected_final_fingerprint):
    """Return the evidence fields for a human to review and approve explicitly."""
    final = _evidence(final_dir, FINAL_VERSION, "final_tuning_fingerprint", expected_final_fingerprint)
    return {"schema_version": APPROVAL_VERSION, "binding": _approval_binding(final)}


def validate_approval(approval, *, expected_approval_fingerprint, dataset, config, comparison_dir, final_dir):
    if (type(approval) is not dict or approval.keys() != {"schema_version", "binding", "decision", "reviewer",
                                                          "review_reference"}
            or approval.get("schema_version") != APPROVAL_VERSION or approval.get("decision") != "approved"
            or any(type(approval.get(key)) is not str or not approval[key].strip()
                   for key in ("reviewer", "review_reference"))
            or (expected_approval_fingerprint is not None and fingerprint(approval) != expected_approval_fingerprint)):
        raise ValueError("An explicit manual approval matching any supplied fingerprint is required")
    binding = approval["binding"]
    if (type(binding) is not dict or binding.keys() != {"dataset", "feature_raw_sha256", "experiment", "comparison",
                                                        "models", "final_tuning_fingerprint", "selections"}
            or not all(_digest(binding[key]) for key in ("dataset", "experiment", "comparison", "final_tuning_fingerprint"))):
        raise ValueError("Invalid manual approval binding")
    final = _evidence(final_dir, FINAL_VERSION, "final_tuning_fingerprint", binding["final_tuning_fingerprint"])
    _comparison(comparison_dir, binding["comparison"], dataset, config)
    if (canonical(binding) != canonical(_approval_binding(final))
            or final["dataset"] != dataset.provenance["feature_dataset_fingerprint"]
            or final["feature_raw_sha256"] != dataset.raw_sha256 or final["experiment"] != config.fingerprint
            or final["purpose"] != config.training.purpose or final["score_use"] != "tuning_only"):
        raise ValueError("Manual approval does not match the final tuning evidence or dataset")
    _check_final_selections(final_dir, final, config)
    return final
