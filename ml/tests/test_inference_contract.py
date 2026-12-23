import json
from dataclasses import replace
from pathlib import Path

import pytest

from adaptive_ml.delivery import inference_contract as contract
from adaptive_ml.features.build import ChildProfile, SessionContext, build_one
from conftest import CURRENT_BANK


@pytest.fixture
def binding(monkeypatch):
    bank = json.loads(CURRENT_BANK.read_bytes())
    path = Path("example-bundle")
    models = ("per_level_irt", "xgboost_optimized")
    calls = []

    def preflight(path, *, expected_model_version, bank, trusted_local):
        calls.append((path, expected_model_version, bank, trusted_local))
        return {
            "model_version": expected_model_version,
            "models": dict.fromkeys(models), "purpose": "engineering", "formal_research_eligible": False,
            "input_provenance": {"bank_version": bank["bank_version"], "validation_policy_version": "m1-v2"},
        }

    monkeypatch.setattr(contract, "validate_model_bundle", preflight)
    bound = contract.InferenceContract(path, expected_model_version="example-version",
                                       bank=bank, trusted_local=True)
    assert calls == [(path, "example-version", bank, True)]
    assert calls[0][2] is not bank
    return bound, bank


@pytest.fixture
def request_at_three(binding):
    _, bank = binding
    items = [item for item in bank["items"] if item["level"] > 0][:4]
    context = SessionContext("session-A", "child-1", bank["bank_version"], 2, "A")
    first, second = items[:2]
    wrong = next(option["option_id"] for option in second["options"]
                 if option["option_id"] != second["correct_option_id"])
    history = (
        contract.HistoryResponse(context, first["item_id"], 1, first["correct_option_id"], 2.5, 0),
        contract.HistoryResponse(context, second["item_id"], 2, wrong, 3.5, 2),
    )
    return contract.InferenceRequest("per_level_irt", ChildProfile(context, 60), history,
                                     tuple(item["item_id"] for item in items[2:]), 3)


def test_prepares_batch_for_t4_and_binds_ordered_irt_result(binding, request_at_three):
    bound, bank = binding
    bank["items"].clear()  # Caller changes cannot change the bound snapshot.
    prepared = bound.prepare(request_at_three)
    assert tuple(candidate.question_id for candidate in prepared.candidates) == request_at_three.candidate_question_ids
    assert [row.is_correct for row in prepared.response_history] == [True, False]
    for candidate in prepared.candidates:
        features = build_one(prepared.child_profile, prepared.response_history, candidate)
        assert (features["seq_num"], features["history_count"], features["historical_accuracy"]) == (3, 2, 0.5)
        assert features["historical_mean_response_time"] == 3.0
        assert features["historical_mean_audio_replays"] == 1.0

    diagnostics = contract.IRTDiagnostics(0.25, 0.9)
    result = prepared.result((0.7, 0.4), irt=diagnostics)
    assert result.model_version == "example-version"
    assert (result.model_id, result.seq_num, result.schema_version) == ("per_level_irt", 3, "t9-inference-v1")
    assert (result.purpose, result.formal_research_eligible, result.irt) == ("engineering", False, diagnostics)
    assert [(row.question_id, row.p_correct) for row in result.predictions] == list(
        zip(request_at_three.candidate_question_ids, (0.7, 0.4), strict=True)
    )


@pytest.mark.parametrize(("mode", "seq_num", "empty"), [
    ("sequential", 1, True), ("frozen_prefix", 7, True), ("frozen_prefix", 7, False),
])
def test_prepares_cold_start_or_fixed_prefix(binding, request_at_three, mode, seq_num, empty):
    bound, _ = binding
    request = replace(request_at_three, model_id="xgboost_optimized", mode=mode, seq_num=seq_num,
                      response_history=() if empty else request_at_three.response_history)
    prepared = bound.prepare(request)
    features = build_one(prepared.child_profile, prepared.response_history, prepared.candidates[0], mode=mode)
    assert features["seq_num"] == seq_num
    assert features["history_count"] == (0 if empty else 2)
    assert features["historical_accuracy"] == (None if empty else 0.5)
    assert prepared.result((0.5, 0.5)).irt is None


@pytest.mark.parametrize("context_changes", [
    {"session_id": "session-B"},
    {"child_id": "child-2"},
    {"condition": "B"},
    {"round": 1, "condition": "R1"},
    {"bank_version": "old-version"},
])
def test_rejects_history_from_a_different_context(binding, request_at_three, context_changes):
    bound, _ = binding
    first, second = request_at_three.response_history
    changed = replace(first, context=replace(first.context, **context_changes))
    request = replace(request_at_three, response_history=(changed, second))
    with pytest.raises(ValueError, match="same session context"):
        bound.prepare(request)


def test_rejects_invalid_candidates_model_and_request_version(binding, request_at_three):
    bound, bank = binding
    candidate, _ = request_at_three.candidate_question_ids
    answered = request_at_three.response_history[0].question_id
    practice = next(item["item_id"] for item in bank["items"] if item["level"] == 0)
    profile = request_at_three.child_profile
    for changes, error in [
        ({"candidate_question_ids": (candidate, answered)}, "excluding the candidate"),
        ({"candidate_question_ids": (candidate, candidate)}, "must be unique"),
        ({"candidate_question_ids": ()}, "nonempty"),
        ({"candidate_question_ids": ("unknown",)}, "Unknown question_id"),
        ({"candidate_question_ids": (practice,)}, "formal level"),
        ({"model_id": "xgboost_static"}, "missing from the bound Bundle"),
        ({"child_profile": replace(profile, context=replace(profile.context, bank_version="old"))},
         "bound bank_version"),
        ({"seq_num": True}, "seq_num"),
        ({"mode": "unknown"}, "Unknown feature construction mode"),
    ]:
        with pytest.raises(ValueError, match=error):
            bound.prepare(replace(request_at_three, **changes))


def test_rejects_invalid_or_future_observations(binding, request_at_three):
    bound, _ = binding
    first, second = request_at_three.response_history
    for changes, error in [
        ({"response_history": (first,), "seq_num": 1}, "future responses"),
        ({"response_history": (first,), "seq_num": 3}, "every prior response"),
        ({"response_history": (second, first)}, "ordered contiguous prefix"),
        ({"response_history": (first, replace(first, seq_num=2))}, "unique question IDs"),
        ({"response_history": (replace(first, selected_option_id="unknown"), second)}, "selected_option_id"),
        ({"response_history": (replace(first, response_time=float("nan")), second)}, "response_time"),
        ({"response_history": (replace(first, audio_replays=2**53), second)}, "audio_replays"),
    ]:
        with pytest.raises(ValueError, match=error):
            bound.prepare(replace(request_at_three, **changes))


def test_rejects_invalid_outputs(binding, request_at_three):
    bound, _ = binding
    irt_request = bound.prepare(request_at_three)
    other_request = bound.prepare(replace(request_at_three, model_id="xgboost_optimized"))
    diagnostics = contract.IRTDiagnostics(0.0, 1.0)
    with pytest.raises(ValueError, match="require theta_before and se_before"):
        irt_request.result((0.5, 0.5))
    with pytest.raises(ValueError, match="only available for per_level_irt"):
        other_request.result((0.5, 0.5), irt=diagnostics)
    with pytest.raises(ValueError, match="exactly one probability"):
        other_request.result((0.5,))
    for invalid in (True, -0.1, 1.1, float("inf"), float("nan")):
        with pytest.raises(ValueError, match="p_correct"):
            other_request.result((0.5, invalid))
    with pytest.raises(ValueError, match="theta_before"):
        contract.IRTDiagnostics(float("inf"), 1.0)
    for invalid in (-0.1, float("nan")):
        with pytest.raises(ValueError, match="se_before"):
            contract.IRTDiagnostics(0.0, invalid)
