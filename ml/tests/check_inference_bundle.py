"""Targeted checks against the accepted local Full Bundle. Run this file explicitly."""

import json
from dataclasses import replace

import pytest

from adaptive_ml.delivery.inference import InferencePredictor
from adaptive_ml.delivery.inference_contract import HistoryResponse, InferenceRequest
from adaptive_ml.delivery.reload import load_model_bundle
from adaptive_ml.features.build import CandidateQuestion, ChildProfile, PriorResponse, SessionContext, build_one
from adaptive_ml.models import irt
from adaptive_ml.models.config import RELOAD_ATOL
from adaptive_ml.models.inputs import project_model_inputs
from adaptive_ml.models.registry import REGISTRY
from conftest import CURRENT_BANK, ROOT


@pytest.fixture(scope="module")
def full_bundle():
    run = ROOT / "data/report/synthetic/20261207-001754-both-n140-seed42"
    path = run / "engineering-bundle-full"
    record = json.loads((run / "logs/Refit-full.log").read_bytes())
    bank = json.loads(CURRENT_BANK.read_bytes())
    binding = {"expected_model_version": record["model_version"], "bank": bank, "trusted_local": True}
    return path, binding


@pytest.fixture(scope="module")
def frozen_models(full_bundle):
    path, binding = full_bundle
    return InferencePredictor(path, **binding), load_model_bundle(path, **binding)


@pytest.fixture(scope="module")
def scenario(full_bundle):
    _, binding = full_bundle
    bank = binding["bank"]
    profile = ChildProfile(SessionContext("synthetic-1", "example-child", bank["bank_version"], 1, "R1"), 60)
    formal = [item for item in bank["items"] if item["level"] > 0]
    prior_items = formal[:3]
    history = []
    for seq_num, item in enumerate(prior_items, 1):
        selected = next(option["option_id"] for option in item["options"]
                        if (option["option_id"] == item["correct_option_id"]) == (seq_num != 2))
        history.append(HistoryResponse(profile.context, item["item_id"], seq_num, selected, 2.0 + seq_num, seq_num - 1))
    candidates = tuple(next(item for item in formal[3:] if item["level"] == level) for level in irt.LEVELS)
    return profile, tuple(history), prior_items, candidates


def question(profile, item, seq_num):
    return CandidateQuestion(profile.context, item["item_id"], item["level"], item["question_type"],
                             item["n_options"], seq_num)


def reference_irt(model, profile, history, candidate, mode):
    if mode == "frozen_prefix":
        item = irt.Candidate(profile.context, candidate.seq_num, candidate.question_difficulty, candidate.n_options)
        observations = tuple(
            irt.Observation(irt.Candidate(profile.context, r.question.seq_num, r.question.question_difficulty,
                                          r.question.n_options), r.is_correct)
            for r in history
        )
        return model.predict(item, observations)

    def record(q, correct):
        return {"session_id": profile.context.session_id, "child_id": profile.context.child_id,
                "bank_version": profile.context.bank_version, "seq_num": q.seq_num,
                "features": {"question_difficulty": q.question_difficulty, "n_options": q.n_options},
                "target": {"is_correct": correct}}

    records = [record(row.question, row.is_correct) for row in history]
    predictions, _ = irt.replay(model, records + [record(candidate, False)])
    return predictions[-1]


@pytest.mark.parametrize("model_id", tuple(REGISTRY))
@pytest.mark.parametrize(("count", "seq_num", "mode"), [
    (0, 1, "sequential"), (3, 4, "sequential"), (3, 8, "frozen_prefix"),
])
def test_ordered_batch_matches_t6(model_id, count, seq_num, mode, frozen_models, scenario, full_bundle):
    predictor, models = frozen_models
    profile, history, prior_items, candidates = scenario
    request = InferenceRequest(model_id, profile, history[:count],
                               tuple(item["item_id"] for item in candidates), seq_num, mode)
    result = predictor.predict(request)
    assert result == predictor.predict(request)
    _, binding = full_bundle
    assert result.model_version == binding["expected_model_version"]
    assert [row.question_id for row in result.predictions] == list(request.candidate_question_ids)
    reversed_result = predictor.predict(replace(request, candidate_question_ids=request.candidate_question_ids[::-1]))
    assert [row.question_id for row in reversed_result.predictions] == list(request.candidate_question_ids[::-1])
    actual = [row.p_correct for row in result.predictions]
    tolerance = RELOAD_ATOL.get(model_id, RELOAD_ATOL["default"])
    model = models[model_id]
    reference_history = tuple(
        PriorResponse(question(profile, item, response.seq_num), response.selected_option_id == item["correct_option_id"],
                      response.response_time, response.audio_replays)
        for response, item in zip(history[:count], prior_items[:count], strict=True)
    )
    questions = [question(profile, candidate, seq_num) for candidate in candidates]
    if model_id == irt.MODEL_ID:
        expected = []
        for candidate in questions:
            probability, diagnostics = reference_irt(model, profile, reference_history, candidate, mode)
            expected.append(probability)
            assert result.irt.theta_before == pytest.approx(diagnostics["theta_before"], abs=tolerance, rel=0)
            assert result.irt.se_before == pytest.approx(diagnostics["se_before"], abs=tolerance, rel=0)
    else:
        records = tuple({"features": build_one(profile, reference_history, candidate, mode=mode)}
                        for candidate in questions)
        expected = model.predict(project_model_inputs(REGISTRY[model_id], records)).tolist()
        assert result.irt is None
    assert actual == pytest.approx(expected, abs=tolerance, rel=0)
    assert [row.p_correct for row in reversed_result.predictions] == pytest.approx(actual[::-1], abs=tolerance, rel=0)


def test_irt_history_update_and_session_reset(frozen_models, scenario):
    predictor, _ = frozen_models
    profile, history, _, candidates = scenario
    request = InferenceRequest(irt.MODEL_ID, profile, (), (candidates[0]["item_id"],), 1)
    cold = predictor.predict(request)
    observed = predictor.predict(replace(request, response_history=history, seq_num=4))
    assert (cold.irt.theta_before, cold.irt.se_before) == (0.0, 1.0)
    assert observed.irt.se_before < cold.irt.se_before
    assert observed.predictions[0].p_correct != cold.predictions[0].p_correct
    second_profile = replace(profile, context=replace(profile.context, session_id="synthetic-2"))
    assert predictor.predict(replace(request, child_profile=second_profile)) == cold
    with pytest.raises(ValueError, match="same session context"):
        predictor.predict(replace(request, child_profile=second_profile, response_history=history, seq_num=4))


def test_full_bundle_version_bank_and_trust_guard(full_bundle):
    path, binding = full_bundle
    changed_bank = {**binding["bank"], "items": binding["bank"]["items"][::-1]}
    for changes, error in (
        ({"expected_model_version": "invalid"}, "model_version mismatch"),
        ({"bank": changed_bank}, "bank version or fingerprint"),
        ({"trusted_local": False}, "trusted_local=True"),
    ):
        with pytest.raises(ValueError, match=error):
            InferencePredictor(path, **{**binding, **changes})
