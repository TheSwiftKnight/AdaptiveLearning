from dataclasses import replace
import json
from pathlib import Path

import pytest

from adaptive_ml.data.ingest import fingerprint
from adaptive_ml.delivery import bundle
from adaptive_ml.delivery.refit import refit_models
from adaptive_ml.features.build import CandidateQuestion, ChildProfile, PriorResponse, SessionContext, build_one
from adaptive_ml.models.artifacts import raw_sha256
from adaptive_ml.models.config import TrainingConfig
from adaptive_ml.models.registry import REGISTRY
from conftest import CURRENT_BANK
from test_refit import MEAN_CONFIG, ROUNDS
from test_split import _pipeline, _read_jsonl


def read(path):
    return json.loads(path.read_bytes())


@pytest.fixture(scope="module")
def bank():
    return read(CURRENT_BANK)


@pytest.fixture(scope="module")
def fixture_refit(tmp_path_factory):
    features = _pipeline(tmp_path_factory.mktemp("bundle-fixture"), children=1, source_kind="fixture")
    return refit_models(features, MEAN_CONFIG)


def test_all_models_export_with_version_schema_preprocessing_and_hashes(tmp_path, bank):
    features = _pipeline(tmp_path, children=5)
    config = TrainingConfig("engineering", "smoke", 42, tuple(REGISTRY))
    result = refit_models(features, config, xgboost_rounds=ROUNDS)
    out = tmp_path / "new" / "bundle"
    manifest = bundle.export_model_bundle(result, out, bank=bank)
    assert manifest == read(out / "manifest.json")
    assert manifest["status"] == "complete" and manifest["purpose"] == "engineering"
    assert manifest["intended_use"] == "local_python_inference"
    assert manifest["formal_research_eligible"] is False
    assert manifest["input_provenance"] == result.input_provenance
    assert manifest["input_raw_sha256"] == result.input_raw_sha256
    payload = {k: v for k, v in manifest.items() if k not in ("model_version", "bundle_fingerprint")}
    assert manifest["bundle_fingerprint"] == fingerprint(payload)
    assert manifest["model_version"] == f"t8-eng-{fingerprint(payload)}"
    files = {path.relative_to(out).as_posix(): raw_sha256(path)
             for path in out.rglob("*") if path.is_file() and path != out / "manifest.json"}
    assert files == manifest["artifact_raw_sha256"]
    assert len(files) == 4 + 2 * len(REGISTRY)

    schema = read(out / "feature_schema.json")
    assert fingerprint(schema) == result.input_provenance["feature_schema_fingerprint"]
    refit_config = read(out / "refit_config.json")
    assert refit_config == result.configuration
    assert fingerprint(refit_config) == manifest["refit_configuration_fingerprint"]
    assert fingerprint(refit_config["training_configuration"]) == manifest["training_configuration_fingerprint"]
    assert refit_config["xgboost_rounds"] == ROUNDS
    assert read(out / "training_summary.json") == result.dataset_summary
    assert manifest["models"].keys() == REGISTRY.keys()
    for model_id, entry in manifest["models"].items():
        spec = REGISTRY[model_id]
        assert Path(entry["artifact_path"]).name == spec.codec.filename
        assert entry["serialization_format"] == spec.codec.format
        assert entry["implementation_version"] == spec.implementation_version
        assert entry["package_versions"] == result.models[model_id].package_versions
        if spec.feature_set:
            assert entry["ordered_feature_names"] == schema["feature_sets"][spec.feature_set]["ordered_feature_names"]
    logistic = manifest["models"]["logistic_regression"]
    assert logistic["preprocessing"]["steps"] == ["imputer", "scaler"]
    assert "scaler_scale" in read(out / logistic["summary_path"])["training_diagnostics"]
    irt = manifest["models"]["per_level_irt"]
    parameters = read(out / irt["artifact_path"])
    assert parameters["difficulty_by_level"].keys() == set("12345")
    assert parameters["configuration_fingerprint"] == config.fingerprint
    reference, field = parameters["fit_diagnostics_ref"].split("#")
    assert out / irt["summary_path"] == (out / irt["artifact_path"]).with_name(reference)
    assert read(out / irt["summary_path"])[field]["estimated_b"] == parameters["difficulty_by_level"]

    rows = _read_jsonl(features / "features.jsonl")
    private_ids = {row[key] for row in rows for key in ("child_id", "session_id")}
    for path in out.rglob("*.json"):
        content = path.read_bytes()
        assert all(json.dumps(value).encode() not in content for value in private_ids)


def test_fixture_subset_export_and_examples_are_reproducible(tmp_path, fixture_refit, bank):
    first, second = tmp_path / "first", tmp_path / "second"
    manifest = bundle.export_model_bundle(fixture_refit, first, bank=bank)
    assert bundle.export_model_bundle(fixture_refit, second, bank=bank) == manifest
    assert manifest["input_provenance"]["source_kind"] == "fixture"
    assert manifest["models"].keys() == {"per_level_mean"}

    items = {item["item_id"]: item for item in bank["items"]}

    def candidate(question):
        item = items[question["question_id"]]
        assert (item["level"], item["question_type"], item["n_options"]) == (
            question["question_difficulty"], question["question_type"], question["n_options"],
        )
        return CandidateQuestion(**{**question, "context": SessionContext(**question["context"])})

    examples = read(first / "inference_examples.json")
    assert examples["source"] == "fabricated"
    for name, count in (("empty_history", 0), ("three_response_prefix", 3)):
        case = examples["cases"][name]
        profile = case["child_profile"]
        child = ChildProfile(SessionContext(**profile["context"]), profile["age_month"])
        history = [PriorResponse(**{**row, "question": candidate(row["question"])})
                   for row in case["response_history"]]
        values = build_one(child, history, candidate(case["candidate_question"]))
        assert values["history_count"] == count
        assert values["historical_accuracy"] == (None if count == 0 else 2 / 3)


@pytest.mark.parametrize("change", ["real", "eligible", "research", "wrong_bank", "wrong_schema", "wrong_config",
                                    "empty_models"])
def test_invalid_refit_or_bank_leaves_no_output(tmp_path, fixture_refit, bank, change):
    refit = fixture_refit
    if change in ("real", "eligible", "wrong_schema"):
        key, value = {"real": ("source_kind", "real"), "eligible": ("formal_research_eligible", True),
                      "wrong_schema": ("feature_schema_fingerprint", "invalid")}[change]
        refit = replace(refit, input_provenance={**refit.input_provenance, key: value})
    elif change == "research":
        refit = replace(refit, configuration={**refit.configuration, "purpose": "research"})
    elif change == "wrong_bank":
        bank = {**bank, "changed": True}
    elif change == "wrong_config":
        refit = replace(refit, configuration_fingerprint="wrong")
    elif change == "empty_models":
        refit = replace(refit, models={})
    out = tmp_path / "absent-parent" / "bundle"
    with pytest.raises(ValueError):
        bundle.export_model_bundle(refit, out, bank=bank)
    assert not out.parent.exists()


def test_existing_output_and_input_location_are_protected(tmp_path, fixture_refit, bank):
    directory, file = tmp_path / "directory", tmp_path / "file"
    directory.mkdir()
    file.write_text("existing")
    for out in (directory, file):
        with pytest.raises(FileExistsError):
            bundle.export_model_bundle(fixture_refit, out, bank=bank)
    assert list(directory.iterdir()) == []
    assert file.read_text() == "existing"
    nested = fixture_refit.features_dir / "nested" / "bundle"
    with pytest.raises(ValueError, match="outside the T4"):
        bundle.export_model_bundle(fixture_refit, nested, bank=bank)
    assert not nested.parent.exists()


def test_codec_failure_does_not_publish_partial_output(tmp_path, fixture_refit, bank, monkeypatch):
    spec = REGISTRY["per_level_mean"]

    def fail(_, path):
        path.write_bytes(b"partial")
        raise OSError("injected codec failure")

    monkeypatch.setattr(bundle, "REGISTRY", {spec.model_id: replace(spec, codec=replace(spec.codec, save=fail))})
    with pytest.raises(OSError, match="injected codec failure"):
        bundle.export_model_bundle(fixture_refit, tmp_path / "bundle", bank=bank)
    assert list(tmp_path.iterdir()) == []


def test_publish_race_preserves_existing_empty_directory(tmp_path, fixture_refit, bank, monkeypatch):
    publish = bundle.publish_directory

    def race(stage, out):
        assert not out.exists()
        assert read(stage / "manifest.json")["status"] == "complete"
        out.mkdir()
        publish(stage, out)

    monkeypatch.setattr(bundle, "publish_directory", race)
    out = tmp_path / "bundle"
    with pytest.raises(OSError):
        bundle.export_model_bundle(fixture_refit, out, bank=bank)
    assert list(tmp_path.iterdir()) == [out]
    assert list(out.iterdir()) == []
