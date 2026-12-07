import io
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from adaptive_ml.cli import main
from adaptive_ml.delivery import inference
from adaptive_ml.delivery.inference_contract import CandidatePrediction, InferenceResult
from conftest import ROOT


@pytest.fixture
def payload():
    path = ROOT / "data/synthetic/t9_inference_vectors.json"
    case = json.loads(path.read_bytes())["cases"]["three_response_prefix"]
    return {**case["request"], "model_id": "per_level_mean"}


@pytest.fixture
def arguments():
    return ["predict", "--input", "example-bundle", "--expected-model-version", "example-version", "--trusted-local"]


@pytest.mark.parametrize("from_file", [False, True])
def test_predict_round_trips_json_request(monkeypatch, tmp_path, capsys, payload, arguments, from_file):
    model = Mock()
    model.predict.return_value = InferenceResult(
        "per_level_mean", "example-version", 4,
        tuple(CandidatePrediction(question_id, 0.5) for question_id in payload["candidate_question_ids"]), None,
    )
    loader = Mock(return_value=model)
    monkeypatch.setattr(inference, "InferencePredictor", loader)
    if from_file:
        path = tmp_path / "request.json"
        path.write_text(json.dumps(payload), encoding="utf-8-sig")
        request = str(path)
    else:
        payload["child_profile"]["context"]["child_id"] = "虛構幼兒"
        for row in payload["response_history"]:
            row["context"]["child_id"] = "虛構幼兒"
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(encoded), encoding="ascii"))
        request = "-"
    assert main([*arguments, "--request", request]) == 0
    captured = capsys.readouterr()
    assert captured.err == ""
    output = json.loads(captured.out)
    assert (output["model_version"], output["seq_num"], output["irt"]) == ("example-version", 4, None)
    assert [entry["question_id"] for entry in output["predictions"]] == payload["candidate_question_ids"]
    assert loader.call_args.args == (Path("example-bundle"),)
    assert loader.call_args.kwargs["expected_model_version"] == "example-version"
    assert loader.call_args.kwargs["trusted_local"] is True
    passed = model.predict.call_args.args[0]
    assert passed.candidate_question_ids == tuple(payload["candidate_question_ids"])
    assert passed.response_history[1].context == passed.child_profile.context
    assert passed.child_profile.context.child_id == payload["child_profile"]["context"]["child_id"]
    assert passed.response_history[1].selected_option_id == payload["response_history"][1]["selected_option_id"]


@pytest.mark.parametrize(("raw", "reason"), [
    ("[1]", "Expected an object"),
    ('{"model_id":"one","model_id":"two"}', "Duplicate JSON key"),
    ('{"seq_num":NaN}', "Invalid JSON constant"),
])
def test_invalid_json_request_rejects_before_bundle_load(monkeypatch, capsys, arguments, raw, reason):
    loader = Mock()
    monkeypatch.setattr(inference, "InferencePredictor", loader)
    monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(raw.encode("utf-8"))))
    with pytest.raises(SystemExit, match="2"):
        main([*arguments, "--request", "-"])
    captured = capsys.readouterr()
    assert captured.out == "" and f"adaptive-ml: {reason}" in captured.err
    loader.assert_not_called()
