"""Training fingerprints, trusted reload, and output publication."""

import ctypes
import json
import os
import sys
from hashlib import file_digest, sha256
from pathlib import Path, PurePosixPath, PureWindowsPath
from time import sleep

from ..data.ingest import canonical, fingerprint
from ..features.schema import feature_names
from .registry import model_specs, package_versions


ARTIFACT_VERSION = "t6-artifacts-v1"


def raw_sha256(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write_json(path, value):
    path.write_bytes(canonical(value) + b"\n")


def write_jsonl(path, rows):
    with path.open("wb") as stream:
        for row in rows:
            stream.write(canonical(row) + b"\n")


def oof_fingerprint(rows):
    return fingerprint(sorted(rows, key=lambda row: (row["model_id"], row["session_id"], row["seq_num"])))


def input_contract(spec):
    names = list(feature_names(spec.feature_set)) if spec.feature_set is not None else None
    return {"input_contract": spec.input_contract, "feature_set": spec.feature_set,
            "ordered_feature_names": names, "feature_dimension": None if names is None else len(names)}


def training_identity_fields(spec, fold_id, dataset, split, config, seed, packages):
    return {
        "schema_version": ARTIFACT_VERSION,
        "model_id": spec.model_id,
        "fold_id": fold_id,
        "feature_dataset_fingerprint": dataset,
        "split_fingerprint": split,
        **input_contract(spec),
        "configuration": config,
        "seed": seed,
        "implementation_version": spec.implementation_version,
        "required_package_versions": packages,
        "serialization_format": spec.codec.format,
    }


def model_training_identity(spec, fields, diagnostics):
    if spec.identity_diagnostics:
        fields = {**fields, "fit_identity": {name: diagnostics[name] for name in spec.identity_diagnostics}}
    return fingerprint(fields)


def artifact_path(run_dir, relative):
    path = PurePosixPath(relative)
    if (relative != path.as_posix() or not path.parts or ".." in path.parts
            or path.is_absolute() or PureWindowsPath(relative).drive
            or any(separator in relative for separator in ("\\", ":", "\x00"))):
        raise ValueError(f"Invalid artifact relative path: {relative!r}")
    root = Path(run_dir).resolve()
    target = root.joinpath(*path.parts)
    if not target.resolve().is_relative_to(root):
        raise ValueError(f"Artifact path escapes the run directory: {relative!r}")
    return target


def _read_object(data):
    document = json.loads(data)
    if type(document) is not dict:
        raise ValueError("Invalid training manifest")
    return document


def load_fold_model(run_dir, model_id, fold_id, *, expected_dataset, expected_split, _test_registry=None):
    """Reload a trusted local model after checking its recorded identity and bytes."""
    spec = model_specs(_test_registry).get(model_id)
    if spec is None or not spec.implemented:
        raise ValueError(f"No implemented model codec for {model_id!r}")
    if type(fold_id) is not int or fold_id < 0:
        raise ValueError("Invalid fold ID")
    run = _read_object(artifact_path(run_dir, "manifest.json").read_bytes())
    config_bytes = artifact_path(run_dir, "training_config.json").read_bytes()
    artifact, fold = verify_fold_artifact(
        run_dir, spec, fold_id, run=run, config_bytes=config_bytes, expected_dataset=expected_dataset,
        expected_split=expected_split, test_only=_test_registry is not None,
    )
    model = spec.codec.load(artifact)
    if spec.codec.validate_loaded is not None:
        spec.codec.validate_loaded(model, fold)
    verify_fold_run_binding(run, fold)
    verify_training_run_identity(run)
    return model


def verify_training_run_identity(run):
    semantic_fields = {key: value for key, value in run.items()
                       if key not in ("artifact_raw_sha256", "training_run_fingerprint")}
    if fingerprint(semantic_fields) != run.get("training_run_fingerprint"):
        raise ValueError("Training run fingerprint mismatch")


def verify_fold_artifact(run_dir, spec, fold_id, *, run, config_bytes,
                         expected_dataset, expected_split, test_only=False):
    """Check a fold's bindings and raw bytes without opening its estimator codec."""
    model_id = spec.model_id
    if run.get("schema_version") != ARTIFACT_VERSION or run.get("test_only") is not test_only:
        raise ValueError("Incompatible training run manifest")
    relative = f"{model_id}/fold_{fold_id}/fold_manifest.json"
    data = artifact_path(run_dir, relative).read_bytes()
    fold = _read_object(data)
    if (fold.get("model_id") != model_id or type(fold.get("fold_id")) is not int
            or fold["fold_id"] != fold_id or fold.get("schema_version") != ARTIFACT_VERSION):
        raise ValueError("Fold manifest model, fold, or schema version mismatch")
    for key, expected in (("feature_dataset_fingerprint", expected_dataset), ("split_fingerprint", expected_split)):
        if fold.get(key) != expected or run.get(key) != expected:
            raise ValueError(f"Training artifact {key} mismatch")
    if (run.get("artifact_raw_sha256", {}).get("training_config.json") != sha256(config_bytes).hexdigest()
            or canonical(_read_object(config_bytes)) != canonical(fold["configuration"])
            or fingerprint(fold["configuration"]) != run.get("configuration_fingerprint")):
        raise ValueError("Fold configuration fingerprint mismatch")
    if fold.get("serialization_format") != spec.codec.format:
        raise ValueError("Unknown or incompatible serialization format")
    artifact = artifact_path(run_dir, fold["artifact_path"])
    if fold["artifact_path"] != f"{model_id}/fold_{fold_id}/{spec.codec.filename}":
        raise ValueError("Artifact relative path disagrees with the model codec")
    packages = package_versions(spec)
    if fold.get("required_package_versions") != packages:
        raise ValueError("Incompatible model package versions")
    fields = training_identity_fields(spec, fold_id, expected_dataset, expected_split,
                                      fold["configuration"], fold["seed"], packages)
    if (any(fold.get(key) != value for key, value in fields.items())
            or fold.get("model_training_identity") != model_training_identity(
                spec, fields, fold.get("training_diagnostics", {}),
            )):
        raise ValueError("Model training identity mismatch")
    files = run.get("artifact_raw_sha256", {})
    if files.get(relative) != sha256(data).hexdigest():
        raise ValueError("Fold manifest raw SHA-256 mismatch")
    digest = raw_sha256(artifact)
    if not digest == fold.get("artifact_raw_sha256") == files.get(fold["artifact_path"]):
        raise ValueError("Model artifact raw SHA-256 mismatch")
    return artifact, fold


def verify_fold_run_binding(run, fold):
    identities = run.get("model_training_identities", {}).get(fold["model_id"], [])
    fold_id = fold["fold_id"]
    if fold_id >= len(identities) or identities[fold_id] != fold["model_training_identity"]:
        raise ValueError("Run and fold model training identity mismatch")


def publish_directory(stage, out):
    """Atomically rename a complete directory, including when an empty target races us."""
    if os.name == "nt":
        for delay in (0.05, 0.1, 0.2, 0.4, 0):
            try:
                stage.rename(out)
                return
            except OSError as error:
                # An open child file can temporarily deny renaming its parent directory.
                if not delay or getattr(error, "winerror", None) not in (5, 32) or os.path.lexists(out):
                    raise
                sleep(delay)
    libc = ctypes.CDLL(None, use_errno=True)
    if sys.platform.startswith("linux") and hasattr(libc, "renameat2"):
        # AT_FDCWD and RENAME_NOREPLACE.
        result = libc.renameat2(-100, os.fsencode(stage), -100, os.fsencode(out), 1)
    elif sys.platform == "darwin" and hasattr(libc, "renamex_np"):
        # RENAME_EXCL.
        result = libc.renamex_np(os.fsencode(stage), os.fsencode(out), 4)
    else:
        raise OSError("Atomic no-replace directory publication is unavailable on this platform")
    if result:
        errno = ctypes.get_errno()
        raise OSError(errno, os.strerror(errno), str(out))
