"""Validate and reload complete, trusted local Engineering Bundles."""

import json
import os
import platform
import stat
from hashlib import sha256
from pathlib import Path, PureWindowsPath

from ..data.ingest import EXPECTED_SEQ, canonical, fingerprint
from ..features.artifacts import FEATURE_FILES, _identity
from ..features.dataset import _digest
from ..features.schema import schema_document
from ..models.artifacts import artifact_path, input_contract
from ..models.config import TrainingConfig, validate_config
from ..models.irt import FIT_DIAGNOSTICS_REF, MODEL_ID as IRT_MODEL_ID, PARAMETER_VERSION, configured_profile
from ..models.registry import REGISTRY, package_versions
from ..models.xgboost_models import MODEL_FEATURE_SETS, validate_refit_rounds
from .bundle import (APPROVED_BUNDLE_VERSION, AUGMENTED_BUNDLE_VERSION, PROJECTED_BUNDLE_VERSIONS,
                     BUNDLE_VERSION, PREPROCESSING, _inference_examples, bundle_input_contract)
from .refit import APPROVED_REFIT_VERSION, REFIT_VERSION
from .augmented import AUGMENTED_REFIT_VERSION, validate_transfer


DOCUMENTS = {"feature_schema.json", "refit_config.json", "training_summary.json", "inference_examples.json"}
HEADER = {
    "schema_version": BUNDLE_VERSION, "status": "complete", "purpose": "engineering",
    "intended_use": "local_python_inference", "formal_research_eligible": False,
}


def _object(data):
    def unique(pairs):
        result = dict(pairs)
        if len(result) != len(pairs):
            raise ValueError("Duplicate Bundle JSON key")
        return result

    document = json.loads(data, object_pairs_hook=unique)
    if type(document) is not dict:
        raise ValueError("Expected a Bundle JSON object")
    return document


def _plain(path, *, directory):
    info = path.lstat()
    if (getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
            or not (stat.S_ISDIR if directory else stat.S_ISREG)(info.st_mode)):
        raise ValueError(f"Bundle path must be a regular local {'directory' if directory else 'file'}: {path}")


def _local_root(path):
    if PureWindowsPath(path).drive.startswith("\\\\") or os.fspath(path).startswith(("//", "\\\\")):
        raise ValueError("Bundle must use a local filesystem path")
    root = Path(os.path.abspath(path))
    for directory in (*reversed(root.parents), root):
        _plain(directory, directory=True)
    return root


def _check_inventory(root, files):
    paths = {Path(name) for name in files}
    directories = {parent for path in paths for parent in path.parents}
    # Check each directory's exact members without traversing unexpected entries.
    for directory in sorted(directories, key=lambda path: len(path.parts)):
        target = root / directory
        _plain(target, directory=True)
        expected = {path.name for path in directories | paths if path != directory and path.parent == directory}
        if {path.name for path in target.iterdir()} != expected:
            raise ValueError(f"Unexpected or missing Bundle entries in {directory}")


def _check_config(document, manifest):
    training = document["training_configuration"]
    config = TrainingConfig(training["purpose"], training["budget"], training["master_seed"],
                            training["models"], training["schema_version"])
    validate_config(config, REGISTRY, test_run=False)
    training_hash = fingerprint(training)
    rounds = document["xgboost_rounds"]
    ids = list(config.models)
    if manifest["purpose"] == "research":
        ids = sorted(manifest["models"])
    expected = {
        "schema_version": REFIT_VERSION, "purpose": manifest["purpose"], "seed": config.master_seed,
        "training_configuration": config.document(), "training_configuration_fingerprint": training_hash,
        "xgboost_rounds": rounds,
    }
    if manifest["schema_version"] in PROJECTED_BUNDLE_VERSIONS:
        approval = document["approval"]
        binding = approval["binding"]
        source = manifest["input_provenance"]
        if (approval.get("schema_version") != "t10-manual-approval-v1" or approval.get("decision") != "approved"
                or any(type(approval.get(key)) is not str or not approval[key].strip()
                       for key in ("reviewer", "review_reference"))
                or fingerprint(approval) != document["approval_fingerprint"]
                or (manifest["schema_version"] == APPROVED_BUNDLE_VERSION and (
                    binding["dataset"] != source["feature_dataset_fingerprint"]
                    or binding["feature_raw_sha256"] != manifest["input_raw_sha256"]))
                or binding["models"] != ids or set(binding["selections"]) != set(ids)
                or not all(_digest(binding[key]) for key in ("comparison", "experiment", "final_tuning_fingerprint"))
                or type(document["seed"]) is not int or not 0 <= document["seed"] < 2**32):
            raise ValueError("Invalid approved Bundle binding")
        for model_id, metadata in manifest["models"].items():
            spec = REGISTRY[model_id]
            selection = binding["selections"][model_id]
            if any(metadata[key] != value for key, value in bundle_input_contract(spec, document).items()):
                raise ValueError("Approved Bundle feature projection mismatch")
            if spec.feature_set is None and selection is not None:
                raise ValueError("Fixed model cannot carry an approved feature projection")
            if model_id in MODEL_FEATURE_SETS and selection["parameters"]["n_estimators"] != rounds[model_id]:
                raise ValueError("Approved Bundle boosting rounds mismatch")
        expected.update(schema_version=APPROVED_REFIT_VERSION, seed=document["seed"], approval=approval,
                        approval_fingerprint=document["approval_fingerprint"])
        if manifest["schema_version"] == AUGMENTED_BUNDLE_VERSION:
            validate_transfer(document, manifest)
            expected.update(schema_version=AUGMENTED_REFIT_VERSION,
                            **{key: document[key] for key in ("tuning_provenance", "target_binding", "cohort")})
    if (config.purpose != manifest["purpose"] or canonical(document) != canonical(expected)
            or fingerprint(document) != manifest["refit_configuration_fingerprint"]
            or training_hash != manifest["training_configuration_fingerprint"]
            or set(ids) != manifest["models"].keys()):
        raise ValueError("Bundle refit or training configuration mismatch")
    if type(rounds) is not dict or rounds.keys() != set(ids).intersection(MODEL_FEATURE_SETS):
        raise ValueError("Bundle full-data XGBoost model selection mismatch")
    for model_id, count in rounds.items():
        validate_refit_rounds(count, training["model_settings"][model_id])


def _check_documents(documents, manifest, bank):
    source = manifest["input_provenance"]
    schema = schema_document()
    research = manifest["purpose"] == "research"
    expected_source = {
        **_identity(source), "feature_schema_version": schema["schema_version"],
        "feature_schema_fingerprint": fingerprint(schema),
        "feature_dataset_fingerprint": source["feature_dataset_fingerprint"],
        "formal_round1_eligible_sessions": documents["training_summary.json"]["session_count"] if research else 0,
        "formal_research_eligible": research,
    }
    hashes = manifest["input_raw_sha256"]
    allowed_sources = ("real",) if research else ("fixture", "synthetic")
    if (source["source_kind"] not in allowed_sources or (research and source["metadata_mode"] != "current")
            or canonical(source) != canonical(expected_source)
            or not _digest(source["feature_dataset_fingerprint"])
            or hashes.keys() != set(FEATURE_FILES) or not all(map(_digest, hashes.values()))):
        raise ValueError("Invalid Bundle Engineering source provenance")
    if canonical(documents["feature_schema.json"]) != canonical(schema):
        raise ValueError("Bundle Feature Schema mismatch")
    if canonical(documents["inference_examples.json"]) != canonical(_inference_examples(bank, source)):
        raise ValueError("Bundle inference examples disagree with the bound bank")
    _check_config(documents["refit_config.json"], manifest)
    summary = documents["training_summary.json"]
    if manifest["schema_version"] == AUGMENTED_BUNDLE_VERSION:
        cohort = documents["refit_config.json"]["cohort"]
        if cohort["real_sessions"] + cohort["synthetic_sessions"] != summary["session_count"]:
            raise ValueError("Augmented cohort counts disagree with training summary")
    if (summary.keys() != {"child_count", "session_count", "response_count", "correct_count", "incorrect_count"}
            or any(type(count) is not int or count < 0 for count in summary.values())
            or not 0 < summary["child_count"] <= summary["session_count"]
            or summary["response_count"] != len(EXPECTED_SEQ) * summary["session_count"]
            or summary["response_count"] != summary["correct_count"] + summary["incorrect_count"]):
        raise ValueError("Invalid Bundle training summary")


def _preflight(root, expected_model_version, bank):
    manifest_path = root / "manifest.json"
    _plain(manifest_path, directory=False)
    manifest = _object(manifest_path.read_bytes())
    bundle_version = manifest.get("schema_version")
    header = {**HEADER, "schema_version": bundle_version}
    if bundle_version == APPROVED_BUNDLE_VERSION and manifest.get("purpose") == "research":
        header.update(purpose="research", formal_research_eligible=True)
    if (bundle_version not in (BUNDLE_VERSION, *PROJECTED_BUNDLE_VERSIONS) or manifest.keys() != HEADER.keys() | {
        "input_provenance", "input_raw_sha256", "refit_configuration_fingerprint",
        "training_configuration_fingerprint", "runtime", "models", "artifact_raw_sha256",
        "bundle_fingerprint", "model_version",
    } or canonical({key: manifest[key] for key in HEADER}) != canonical(header)):
        raise ValueError("Incompatible or incomplete Engineering Bundle manifest")
    identity = fingerprint({key: value for key, value in manifest.items()
                            if key not in {"bundle_fingerprint", "model_version"}})
    if (manifest["bundle_fingerprint"] != identity
            or manifest["model_version"] != f"t8-eng-{identity}"
            or manifest["model_version"] != expected_model_version):
        raise ValueError("Bundle fingerprint or model_version mismatch")
    if manifest["runtime"] != {
        "implementation": platform.python_implementation(), "python_version": platform.python_version(),
    }:
        raise ValueError("Incompatible Bundle Python runtime version")

    models = manifest["models"]
    if type(models) is not dict or not models or models.keys() - REGISTRY.keys():
        raise ValueError("Invalid Bundle model selection")
    documents, artifacts = set(DOCUMENTS), set()
    for model_id, metadata in models.items():
        spec = REGISTRY[model_id]
        base = f"models/{model_id}"
        summary_name = FIT_DIAGNOSTICS_REF.split("#")[0] if model_id == IRT_MODEL_ID else "training_summary.json"
        expected = {
            **input_contract(spec), "artifact_path": f"{base}/{spec.codec.filename}",
            "summary_path": f"{base}/{summary_name}", "serialization_format": spec.codec.format,
            "implementation_version": spec.implementation_version, "package_versions": package_versions(spec),
            "preprocessing": PREPROCESSING[model_id],
        }
        if bundle_version in PROJECTED_BUNDLE_VERSIONS and spec.feature_set is not None:
            expected.update({key: metadata[key] for key in ("feature_set", "ordered_feature_names", "feature_dimension")})
        if canonical(metadata) != canonical(expected):
            raise ValueError(f"Incompatible Bundle model metadata or path for {model_id}")
        documents.add(expected["summary_path"])
        artifacts.add(expected["artifact_path"])

    hashes = manifest["artifact_raw_sha256"]
    if type(hashes) is not dict or hashes.keys() != documents | artifacts:
        raise ValueError("Incomplete or invalid Bundle artifact inventory")
    _check_inventory(root, hashes.keys() | {"manifest.json"})
    parsed = {}
    for name, digest in hashes.items():
        path = artifact_path(root, name)
        _plain(path, directory=False)
        data = path.read_bytes()
        if sha256(data).hexdigest() != digest:
            raise ValueError(f"Bundle artifact SHA-256 mismatch: {name}")
        if name in documents:
            parsed[name] = _object(data)
    _check_documents(parsed, manifest, bank)
    config = parsed["refit_config.json"]
    for model_id, metadata in models.items():
        summary = parsed[metadata["summary_path"]]
        if summary.keys() != {"training_diagnostics"} or type(summary["training_diagnostics"]) is not dict:
            raise ValueError(f"Invalid Bundle training diagnostics for {model_id}")
        diagnostics = summary["training_diagnostics"]
        if model_id in MODEL_FEATURE_SETS:
            rounds = config["xgboost_rounds"][model_id]
            if any(type(diagnostics.get(key)) is not int or diagnostics[key] != rounds
                   for key in ("selected_rounds", "final_boosted_rounds")):
                raise ValueError(f"Bundle full-data XGBoost round mismatch for {model_id}")
        elif model_id == IRT_MODEL_ID:
            if (diagnostics.get("parameter_schema_version") != PARAMETER_VERSION
                    or canonical(diagnostics.get("profile")) != canonical(dict(configured_profile(
                        config["training_configuration"],
                    ))) or type(diagnostics.get("estimated_b")) is not dict):
                raise ValueError("Invalid Bundle IRT configuration or diagnostics")
    return manifest, parsed


def _validated(path, expected_model_version, bank, trusted_local):
    if trusted_local is not True:
        raise ValueError("Bundle access requires explicit trusted_local=True for a trusted local artifact")
    try:
        root = _local_root(path)
        manifest, documents = _preflight(root, expected_model_version, bank)
    except (OSError, KeyError, AttributeError, TypeError) as error:
        raise ValueError(f"Invalid or incomplete Bundle: {error}") from error
    return root, manifest, documents


def validate_model_bundle(path, *, expected_model_version: str, bank: dict, trusted_local: bool = False) -> dict:
    """Return the validated manifest without invoking any estimator codec."""
    _, manifest, _ = _validated(path, expected_model_version, bank, trusted_local)
    return manifest


def load_model_bundle(path, *, expected_model_version: str, bank: dict, trusted_local: bool = False) -> dict:
    """Return fitted models keyed by ID. The trusted local directory must be stable during loading."""
    _, loaded = load_model_bundle_with_manifest(
        path, expected_model_version=expected_model_version, bank=bank, trusted_local=trusted_local,
    )
    return loaded


def load_model_bundle_with_manifest(
    path, *, expected_model_version: str, bank: dict, trusted_local: bool = False,
) -> tuple[dict, dict]:
    """Return the validated manifest and fitted models from a single preflight."""
    root, manifest, documents = _validated(path, expected_model_version, bank, trusted_local)
    config = documents["refit_config.json"]
    loaded = {}
    for model_id, metadata in manifest["models"].items():
        codec = REGISTRY[model_id].codec
        diagnostics = documents[metadata["summary_path"]]["training_diagnostics"]
        kwargs = {"ordered_features": metadata["ordered_feature_names"]} if metadata["feature_set"] == "custom" else {}
        model = codec.load(root / metadata["artifact_path"], **kwargs)
        if model_id in MODEL_FEATURE_SETS:
            model.validate_full_data(config["xgboost_rounds"][model_id])
        elif codec.validate_loaded is not None:
            codec.validate_loaded(model, {"configuration": config["training_configuration"],
                                          "training_diagnostics": diagnostics})
        elif kwargs:
            expected = config["approval"]["binding"]["selections"][model_id]["parameters"]
            actual = model.pipeline.named_steps["model"].get_params(deep=False)
            if any(actual[key] != value for key, value in expected.items()):
                raise ValueError(f"Reloaded sklearn estimator disagrees with approved hyperparameters for {model_id}")
        loaded[model_id] = model
    return manifest, loaded
