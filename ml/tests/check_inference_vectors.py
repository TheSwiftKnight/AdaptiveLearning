"""Check shipped vectors with the accepted local Full Bundle. Run this file explicitly."""

import json
import subprocess
import sys
from dataclasses import asdict

import pytest

from adaptive_ml.data.ingest import fingerprint
from adaptive_ml.delivery.inference import InferencePredictor
from adaptive_ml.delivery.inference_contract import CONTRACT_VERSION, HistoryResponse, InferenceContract, InferenceRequest
from adaptive_ml.features.build import ChildProfile, SessionContext, build_one
from adaptive_ml.features.schema import dataset_feature_names, project_features, schema_document
from adaptive_ml.models.config import RELOAD_ATOL
from adaptive_ml.models.irt import MODEL_ID as IRT_MODEL_ID
from adaptive_ml.models.registry import REGISTRY
from conftest import CURRENT_BANK, ROOT


@pytest.fixture(scope="module")
def reference():
    run = ROOT / "data/report/synthetic/20261207-001754-both-n140-seed42"
    bundle = run / "engineering-bundle-full"
    received = json.loads((run / "logs/Refit-full.log").read_bytes())
    bank = json.loads(CURRENT_BANK.read_bytes())
    return bundle, received["model_version"], bank


@pytest.fixture(scope="module")
def vectors_path():
    return ROOT / "data/synthetic/t9_inference_vectors.json"


@pytest.fixture(scope="module")
def vectors(vectors_path):
    return json.loads(vectors_path.read_bytes())


@pytest.fixture(scope="module")
def python_reference(reference):
    bundle, version, bank = reference
    binding = {"expected_model_version": version, "bank": bank, "trusted_local": True}
    return InferenceContract(bundle, **binding), InferencePredictor(bundle, **binding)


def test_identity_schema_model_metadata_and_coverage(vectors, reference):
    bundle, version, bank = reference
    manifest = json.loads((bundle / "manifest.json").read_bytes())
    assert vectors["schema_version"] == "t9-cross-language-v1"
    assert vectors["source"] == "fabricated"
    assert vectors["inference_schema_version"] == CONTRACT_VERSION
    assert vectors["bundle"] == {
        "schema_version": manifest["schema_version"], "runtime": manifest["runtime"], "model_version": version,
        "purpose": "engineering", "formal_research_eligible": False,
        "bank_version": bank["bank_version"], "bank_fingerprint": fingerprint(bank),
        "feature_schema_version": schema_document()["schema_version"],
        "feature_schema_fingerprint": fingerprint(schema_document()),
    }
    assert vectors["features"] == {
        "ordered_feature_names": list(dataset_feature_names()), "atol": 1e-12, "rtol": 0,
    }
    assert vectors["models"].keys() == manifest["models"].keys() == REGISTRY.keys()
    for model_id, entry in vectors["models"].items():
        tolerance = RELOAD_ATOL.get(model_id, RELOAD_ATOL["default"])
        assert entry["tolerances"] == {
            "python_atol": tolerance, "rtol": 0,
            "cross_language_atol": 1e-6 if model_id == IRT_MODEL_ID else tolerance,
            "cross_language_comparison": "lt" if model_id == IRT_MODEL_ID else "lte",
        }
        assert {key: value for key, value in entry.items() if key != "tolerances"} == {
            key: manifest["models"][model_id][key] for key in (
                "implementation_version", "input_contract", "feature_set", "ordered_feature_names",
                "preprocessing", "serialization_format", "package_versions",
            )
        }
    assert vectors["cases"].keys() == {"empty_history", "three_response_prefix", "frozen_prefix"}


@pytest.mark.parametrize(("case_id", "count", "seq_num", "mode"), [
    ("empty_history", 0, 1, "sequential"),
    ("three_response_prefix", 3, 4, "sequential"),
    ("frozen_prefix", 3, 8, "frozen_prefix"),
])
def test_replays_all_features_and_predictions(vectors, python_reference, case_id, count, seq_num, mode):
    contract, predictor = python_reference
    case = vectors["cases"][case_id]
    request_payload = case["request"]
    child = request_payload["child_profile"]
    profile = ChildProfile(SessionContext(**child["context"]), child["age_month"])
    history = tuple(HistoryResponse(**{**row, "context": SessionContext(**row["context"])})
                    for row in request_payload["response_history"])
    candidates = tuple(request_payload["candidate_question_ids"])
    assert profile.context.child_id == "vector-child-01"
    assert profile.context.session_id == "vector-session-01"
    assert len(candidates) >= 2 and len(set(candidates)) == len(candidates)
    assert (len(history), request_payload["seq_num"], request_payload["mode"]) == (count, seq_num, mode)
    assert [feature["question_id"] for feature in case["features"]] == list(candidates)
    assert case["expected_by_model"].keys() == REGISTRY.keys()

    for model_id, expected in case["expected_by_model"].items():
        request = InferenceRequest(model_id, profile, history, candidates, seq_num, mode)
        prepared = contract.prepare(request)
        for candidate, row in zip(prepared.candidates, case["features"], strict=True):
            values = project_features(build_one(profile, prepared.response_history, candidate, mode=mode))
            assert row["values"] == list(values)
            assert row["values"][10] == count
            assert row["values"][11:] == ([None] * 4 if count == 0 else [2 / 3, 2 / 3, 4.0, 1.0])

        result = predictor.predict(request)
        actual = json.loads(json.dumps(asdict(result), allow_nan=False))
        assert {key: value for key, value in actual.items() if key not in ("predictions", "irt")} == {
            key: value for key, value in expected.items() if key not in ("predictions", "irt")
        }
        assert expected["model_version"] == vectors["bundle"]["model_version"]
        assert [p["question_id"] for p in expected["predictions"]] == list(candidates)
        atol = vectors["models"][model_id]["tolerances"]["python_atol"]
        assert [p["p_correct"] for p in actual["predictions"]] == pytest.approx(
            [p["p_correct"] for p in expected["predictions"]], abs=atol, rel=0,
        )
        if model_id == IRT_MODEL_ID:
            assert expected["irt"].keys() == {"theta_before", "se_before"}
            assert actual["irt"] == pytest.approx(expected["irt"], abs=atol, rel=0)
            if not history:
                assert expected["irt"] == {"theta_before": 0.0, "se_before": 1.0}
        else:
            assert actual["irt"] is expected["irt"] is None


def test_cli_regenerates_identical_bytes_and_preserves_existing_output(reference, vectors_path, tmp_path):
    bundle, version, _ = reference
    command = [
        sys.executable, str(ROOT / "ml/scripts/generate-inference-vectors.py"),
        "--bundle", str(bundle), "--bank", str(CURRENT_BANK), "--expected-model-version", version, "--trusted-local",
    ]
    # Git clients may translate the shipped file's newlines at checkout.
    expected = vectors_path.read_text(encoding="utf-8").encode("utf-8")
    outputs = [tmp_path / name for name in ("first.json", "second.json")]
    for out in outputs:
        subprocess.run([*command, "--out", str(out)], check=True, capture_output=True)
        assert out.read_bytes() == expected

    collision = subprocess.run([*command, "--out", str(outputs[0])], capture_output=True)
    assert collision.returncode == 2
    assert b"already exists" in collision.stderr
    inside = subprocess.run([*command, "--out", str(bundle / "vectors.json")], capture_output=True)
    assert inside.returncode == 2
    assert b"outside the Bundle" in inside.stderr
    assert not (bundle / "vectors.json").exists()
    assert outputs[0].read_bytes() == expected
