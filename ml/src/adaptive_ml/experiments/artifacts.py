"""Versioned T10 Tuned fold artifacts and trusted local reload."""

import json
from dataclasses import dataclass

from ..data.ingest import fingerprint
from ..models.artifacts import artifact_path, raw_sha256
from ..models.config import _unique_object
from ..models.registry import REGISTRY, ModelSpec, package_versions
from ..models.train import _predict_fold
from .features import resolve_projection
from .search import projection_spec


ARTIFACT_VERSION = "t10-tuned-artifacts-v1"
BINDINGS = ("configuration_fingerprint", "feature_dataset_fingerprint", "split_fingerprint")


def run_fingerprint(document):
    return fingerprint({key: value for key, value in document.items()
                        if key not in {"artifact_raw_sha256", "run_fingerprint"}})


def fold_fingerprint(document):
    return fingerprint({key: value for key, value in document.items() if key != "fold_fingerprint"})


def fold_directory(model_id, fold_id):
    return f"{model_id}/fold_{fold_id}"


def _read_checked(run_dir, run, relative):
    path = artifact_path(run_dir, relative)
    if raw_sha256(path) != run["artifact_raw_sha256"].get(relative):
        raise ValueError(f"Tuned artifact raw SHA-256 mismatch: {relative}")
    return path


def _document(path):
    result = json.loads(path.read_bytes(), object_pairs_hook=_unique_object)
    if type(result) is not dict:
        raise ValueError(f"Expected a Tuned artifact object: {path.name}")
    return result


@dataclass(frozen=True)
class LoadedTunedFold:
    model: object
    spec: ModelSpec
    manifest: dict

    def predict_records(self, records):
        """Predict validated sequential T4 records, including IRT replay diagnostics."""
        return _predict_fold(self.model, self.spec, tuple(records))


def load_tuned_fold_model(run_dir, model_id, fold_id, *, expected_run_fingerprint, trusted_local=False):
    """Verify run, fold, and codec bindings before loading a trusted estimator."""
    if trusted_local is not True:
        raise ValueError("Tuned fold reload requires a trusted local run")
    if model_id not in REGISTRY or type(fold_id) is not int or fold_id < 0:
        raise ValueError("Unknown model or invalid fold ID")
    run = _document(artifact_path(run_dir, "manifest.json"))
    if (run.get("schema_version") != ARTIFACT_VERSION or run.get("status") != "completed"
            or run.get("purpose") not in ("research", "engineering")
            or run.get("formal_research_eligible") is not (run["purpose"] == "research")
            or not expected_run_fingerprint == run.get("run_fingerprint") == run_fingerprint(run)):
        raise ValueError("Tuned run identity or purpose mismatch")
    if not 0 <= fold_id < run["outer_fold_count"]:
        raise ValueError("Unknown Tuned fold ID")
    return _load_bound_fold(run_dir, model_id, fold_id, run)


def _load_bound_fold(run_dir, model_id, fold_id, run):
    spec = REGISTRY[model_id]
    config = _document(_read_checked(run_dir, run, "experiment_config.json"))
    if config["purpose"] != run["purpose"] or fingerprint(config) != run["configuration_fingerprint"]:
        raise ValueError("Tuned configuration fingerprint mismatch")
    prefix = fold_directory(model_id, fold_id)
    fold = _document(_read_checked(run_dir, run, f"{prefix}/fold_manifest.json"))
    if (fold.get("schema_version") != ARTIFACT_VERSION or fold.get("model_id") != model_id
            or type(fold.get("fold_id")) is not int or fold["fold_id"] != fold_id
            or any(fold.get(key) != run[key] for key in BINDINGS)
            or fold.get("serialization_format") != spec.codec.format
            or fold.get("implementation_version") != spec.implementation_version
            or fold.get("required_package_versions") != package_versions(spec)
            or not fold.get("fold_fingerprint") == fold_fingerprint(fold) == run["fold_fingerprints"][model_id][fold_id]
            or fold.get("inner_split_fingerprint") != run["inner_split_fingerprints"][fold_id]):
        raise ValueError("Tuned fold identity or environment mismatch")
    inner = _document(_read_checked(run_dir, run, f"inner_splits/fold_{fold_id}.json"))
    if (fingerprint(inner) != fold["inner_split_fingerprint"] or inner.get("outer_fold") != fold_id
            or any(inner.get(key) != run[key] for key in ("split_fingerprint", "configuration_fingerprint"))):
        raise ValueError("Tuned inner split binding mismatch")
    if spec.feature_set is None:
        if fold["ordered_feature_names"] is not None or fold["selection"] is not None:
            raise ValueError("Fixed model cannot carry a Tuned projection or selection")
        projection, kwargs = None, {}
    else:
        names = fold["ordered_feature_names"]
        projection = resolve_projection({"kind": "custom", "columns": names})
        if (list(projection.names) != names or names not in config["feature_sets"][model_id]
                or names != fold["selection"]["feature_names"]):
            raise ValueError("Tuned fold feature order or selection mismatch")
        kwargs = {"ordered_features": projection.names}
        search_relative = f"{prefix}/search.jsonl"
        _read_checked(run_dir, run, search_relative)
        if run["artifact_raw_sha256"][search_relative] != fold["search_raw_sha256"]:
            raise ValueError("Tuned fold search hash mismatch")
    relative = f"{prefix}/{spec.codec.filename}"
    artifact = _read_checked(run_dir, run, relative)
    if fold["artifact_path"] != relative or fold["artifact_raw_sha256"] != run["artifact_raw_sha256"][relative]:
        raise ValueError("Tuned fold model hash or path mismatch")
    model = spec.codec.load(artifact, **kwargs)
    if spec.codec.validate_loaded is not None:
        spec.codec.validate_loaded(model, fold)
    return LoadedTunedFold(model, projection_spec(spec, projection), fold)
