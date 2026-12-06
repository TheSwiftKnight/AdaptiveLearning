import os
import shutil
from dataclasses import replace

import numpy as np
import pytest

from adaptive_ml.data.ingest import fingerprint
from adaptive_ml.delivery import reload
from adaptive_ml.delivery.bundle import export_model_bundle
from adaptive_ml.delivery.refit import refit_models
from adaptive_ml.delivery.reload import load_model_bundle, validate_model_bundle
from adaptive_ml.features.build import CandidateQuestion, ChildProfile, PriorResponse, SessionContext, build_one
from adaptive_ml.models import irt
from adaptive_ml.models.artifacts import raw_sha256, write_json
from adaptive_ml.models.config import RELOAD_ATOL, TrainingConfig
from adaptive_ml.models.inputs import project_model_inputs
from adaptive_ml.models.registry import REGISTRY
from test_bundle import bank, fixture_refit, read
from test_irt import ROOT, parity_differences
from test_refit import ROUNDS
from test_split import _pipeline


@pytest.fixture(scope="module")
def all_models(tmp_path_factory, bank):
    directory = tmp_path_factory.mktemp("bundle-reload")
    features = _pipeline(directory, children=5)
    result = refit_models(features, TrainingConfig("engineering", "smoke", 42, tuple(REGISTRY)),
                          xgboost_rounds=ROUNDS)
    out = directory / "bundle"
    manifest = export_model_bundle(result, out, bank=bank)
    shutil.rmtree(features)
    return out, manifest, result


@pytest.fixture
def subset(tmp_path, fixture_refit, bank):
    out = tmp_path / "bundle"
    export_model_bundle(fixture_refit, out, bank=bank)
    return out, read(out / "manifest.json")


def _example(case):
    profile = case["child_profile"]
    context = SessionContext(**profile["context"])
    child = ChildProfile(context, profile["age_month"])

    def question(payload):
        return CandidateQuestion(**{**payload, "context": SessionContext(**payload["context"])})

    history = tuple(PriorResponse(**{**row, "question": question(row["question"])})
                    for row in case["response_history"])
    return child, history, question(case["candidate_question"])


def _irt_candidate(question):
    return irt.Candidate(question.context, question.seq_num, question.question_difficulty, question.n_options)


def test_prediction_parity_without_fit_training_data_or_bundle_writes(all_models, bank, monkeypatch):
    out, manifest, result = all_models
    version = manifest["model_version"]
    assert not result.features_dir.exists()
    before = {path: (raw_sha256(path), path.stat().st_mtime_ns) for path in out.rglob("*") if path.is_file()}

    def fail(*args, **kwargs):
        pytest.fail("Reload attempted to fit")

    for fitted in result.models.values():
        monkeypatch.setattr(type(fitted.model), "fit", fail)
        if hasattr(fitted.model, "fit_full_data"):
            monkeypatch.setattr(type(fitted.model), "fit_full_data", fail)

    loaded = load_model_bundle(out, expected_model_version=version, bank=bank, trusted_local=True)
    assert loaded.keys() == result.models.keys() == REGISTRY.keys()
    examples = read(out / "inference_examples.json")["cases"]
    for case in examples.values():
        child, history, question = _example(case)
        features = build_one(child, history, question)
        assert any(value is None for value in features.values()) == (not history)
        for model_id, model in loaded.items():
            original = result.models[model_id].model
            tolerance = RELOAD_ATOL.get(model_id, RELOAD_ATOL["default"])
            if model_id == irt.MODEL_ID:
                observations = tuple(irt.Observation(_irt_candidate(row.question), row.is_correct) for row in history)
                for level in irt.LEVELS:
                    candidate = _irt_candidate(replace(question, question_difficulty=level))
                    p, diagnostics = model.predict(candidate, observations)
                    expected, expected_diagnostics = original.predict(candidate, observations)
                    np.testing.assert_allclose([p, *diagnostics.values()], [expected, *expected_diagnostics.values()],
                                               atol=tolerance, rtol=0)
            else:
                inputs = project_model_inputs(REGISTRY[model_id], ({"features": features},))
                np.testing.assert_allclose(model.predict(inputs), original.predict(inputs), atol=tolerance, rtol=0)

    np.testing.assert_array_equal(loaded[irt.MODEL_ID].difficulty, result.models[irt.MODEL_ID].model.difficulty)
    for model_id, steps in {"logistic_regression": ("imputer", "scaler"), "random_forest": ("imputer",)}.items():
        original = result.models[model_id].model.pipeline
        reloaded = loaded[model_id].pipeline
        for name in steps:
            attrs = ("statistics_",) if name == "imputer" else ("mean_", "scale_", "var_")
            for attr in attrs:
                np.testing.assert_array_equal(getattr(reloaded[name], attr), getattr(original[name], attr))
    assert {path: (raw_sha256(path), path.stat().st_mtime_ns) for path in out.rglob("*") if path.is_file()} == before


def test_bundle_irt_matches_typescript_mock_contract(all_models, bank):
    out, manifest, _ = all_models
    loaded = load_model_bundle(out, expected_model_version=manifest["model_version"], bank=bank, trusted_local=True)
    mock = read(ROOT / "models/item_params_mock_v1.json")
    assert mock["bank_version"] == manifest["input_provenance"]["bank_version"]
    b = [mock["difficulty_by_level"][str(level)] for level in irt.LEVELS]
    assert np.all(parity_differences([b, loaded[irt.MODEL_ID].difficulty]) < 1e-6)


def test_valid_subset_and_metadata_only_api(subset, bank, monkeypatch):
    out, manifest = subset
    binding = {"expected_model_version": manifest["model_version"], "bank": bank, "trusted_local": True}
    assert load_model_bundle(out, **binding).keys() == manifest["models"].keys()
    _forbid_codec_load(monkeypatch)
    assert validate_model_bundle(out, **binding) == manifest


def _resign(out, manifest):
    identity = fingerprint({key: value for key, value in manifest.items()
                            if key not in {"bundle_fingerprint", "model_version"}})
    manifest.update(bundle_fingerprint=identity, model_version=f"t8-eng-{identity}")
    write_json(out / "manifest.json", manifest)


@pytest.mark.parametrize("change, message", [
    ("untrusted", "trusted_local"), ("version", "model_version"), ("bank", "bank version or fingerprint"),
    ("tamper", "SHA-256"), ("missing", "missing Bundle entries"), ("extra", "Unexpected"),
    ("manifest_tamper", "model_version"), ("incomplete", "incomplete Engineering"),
    ("traversal", "metadata or path"), ("absolute", "metadata or path"), ("hash_path", "inventory"),
    ("runtime", "runtime version"), ("codec", "metadata or path"), ("implementation", "metadata or path"),
    ("package", "metadata or path"), ("schema", "Feature Schema"), ("configuration", "configuration mismatch"),
    ("selection", "configuration mismatch"), ("origin", "source provenance"),
    ("eligibility", "source provenance"), ("research", "Engineering Bundle"), ("purpose", "Engineering Bundle"),
])
def test_reject_before_any_codec(subset, bank, monkeypatch, change, message):
    out, manifest = subset
    entry = manifest["models"]["per_level_mean"]
    artifact = out / entry["artifact_path"]
    binding = {"bank": bank, "trusted_local": True}
    if change == "untrusted":
        binding["trusted_local"] = False
    elif change == "bank":
        binding["bank"] = {**bank, "bank_version": "wrong"}
    elif change == "tamper":
        artifact.write_bytes(artifact.read_bytes() + b" ")
    elif change == "missing":
        artifact.unlink()
    elif change == "extra":
        (out / "extra.json").touch()
    elif change == "manifest_tamper":
        write_json(out / "manifest.json", {**manifest, "runtime": {}})
    elif change == "incomplete":
        manifest["status"] = "incomplete"
    elif change == "traversal":
        entry["artifact_path"] = "../parameters.json"
    elif change == "absolute":
        entry["artifact_path"] = str(artifact)
    elif change == "hash_path":
        manifest["artifact_raw_sha256"]["../extra.json"] = "a" * 64
    elif change == "runtime":
        manifest["runtime"]["python_version"] = "0.0.0"
    elif change in {"codec", "implementation", "package"}:
        key = {"codec": "serialization_format", "implementation": "implementation_version",
               "package": "package_versions"}[change]
        entry[key] = "wrong"
    elif change in {"schema", "configuration", "selection"}:
        name = "feature_schema.json" if change == "schema" else "refit_config.json"
        document = read(out / name)
        if change == "schema":
            document["schema_version"] = "wrong"
        elif change == "configuration":
            document["seed"] += 1
        else:
            document["training_configuration"]["models"] = ["per_level_irt"]
            training_hash = fingerprint(document["training_configuration"])
            document["training_configuration_fingerprint"] = training_hash
            manifest["training_configuration_fingerprint"] = training_hash
        write_json(out / name, document)
        manifest["artifact_raw_sha256"][name] = raw_sha256(out / name)
        if change != "schema":
            manifest["refit_configuration_fingerprint"] = fingerprint(document)
    elif change == "origin":
        manifest["input_provenance"]["source_kind"] = "real"
    elif change == "eligibility":
        manifest["input_provenance"]["formal_research_eligible"] = True
    elif change == "research":
        manifest["purpose"] = "research"
    elif change == "purpose":
        manifest["intended_use"] = "deployment"

    if change not in {"untrusted", "version", "bank", "tamper", "missing", "extra", "manifest_tamper"}:
        _resign(out, manifest)
    _forbid_codec_load(monkeypatch)
    version = "wrong" if change == "version" else manifest["model_version"]
    with pytest.raises(ValueError, match=message):
        load_model_bundle(out, expected_model_version=version, **binding)


def _forbid_codec_load(monkeypatch):
    def fail(_):
        pytest.fail("Estimator codec opened before validation completed")

    monkeypatch.setattr(reload, "REGISTRY", {
        model_id: replace(spec, codec=replace(spec.codec, load=fail)) for model_id, spec in REGISTRY.items()
    })


def test_reject_locally_linked_artifact(subset, bank, tmp_path):
    out, manifest = subset
    artifact = out / manifest["models"]["per_level_mean"]["artifact_path"]
    target = tmp_path / "outside.json"
    artifact.rename(target)
    try:
        os.symlink(target, artifact)
    except OSError as error:
        pytest.skip(f"Symlink creation unavailable: {error}")
    try:
        with pytest.raises(ValueError, match="escapes|regular local file"):
            load_model_bundle(out, expected_model_version=manifest["model_version"], bank=bank, trusted_local=True)
    finally:
        artifact.unlink()
