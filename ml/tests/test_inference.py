import json
from dataclasses import replace
from unittest.mock import Mock

import numpy as np
import pytest

from adaptive_ml.delivery import inference
from adaptive_ml.delivery.inference_contract import HistoryResponse, InferenceRequest
from adaptive_ml.features.build import ChildProfile, SessionContext
from adaptive_ml.features.schema import feature_count
from conftest import CURRENT_BANK


@pytest.fixture
def subset(monkeypatch):
    bank = json.loads(CURRENT_BANK.read_bytes())
    model = Mock(spec=["predict"])
    model.predict.side_effect = lambda rows: np.linspace(0.4, 0.6, len(rows))
    model_id = "xgboost_optimized"
    loader = Mock(return_value=(
        {"purpose": "engineering", "formal_research_eligible": False,
         "model_version": "fixture-version", "models": {model_id: {}}, "input_provenance": {
            "bank_version": bank["bank_version"], "validation_policy_version": "m1-v2",
        }},
        {model_id: model},
    ))
    monkeypatch.setattr(inference, "load_model_bundle_with_manifest", loader)
    predictor = inference.InferencePredictor(
        "fixture-bundle", expected_model_version="fixture-version", bank=bank, trusted_local=True,
    )
    loader.assert_called_once_with(
        "fixture-bundle", expected_model_version="fixture-version", bank=bank, trusted_local=True,
    )
    items = [item for item in bank["items"] if item["level"] > 0][:3]
    context = SessionContext("first-session", "child-1", bank["bank_version"], 2, "B")
    request = InferenceRequest(
        model_id, ChildProfile(context, 60), (), tuple(item["item_id"] for item in items[1:]), 1,
    )
    observation = HistoryResponse(context, items[0]["item_id"], 1, items[0]["correct_option_id"], 2.5, 1)
    return predictor, request, observation, model, loader


def test_reuses_subset_and_passes_frozen_preprocessing_inputs(subset):
    predictor, cold, observation, model, loader = subset
    initial = predictor.predict(cold)
    assert initial.model_version == "fixture-version"
    assert [row.question_id for row in initial.predictions] == list(cold.candidate_question_ids)
    assert [row.p_correct for row in initial.predictions] == [0.4, 0.6]
    assert initial.irt is None
    initial_rows = model.predict.call_args.args[0]
    assert initial_rows.shape == (2, feature_count("optimized"))
    np.testing.assert_array_equal(initial_rows[:, 10], 0)
    assert np.isnan(initial_rows[:, 11:]).all()

    later = replace(cold, response_history=(observation,), seq_num=2)
    predictor.predict(later)
    np.testing.assert_array_equal(model.predict.call_args.args[0][:, 10:], [[1, 1, 1, 2.5, 1]] * 2)
    assert predictor.predict(cold) == initial
    assert model.predict.call_count == 3
    assert loader.call_count == 1


def test_rejects_missing_model_or_cross_session_history_before_scoring(subset):
    predictor, cold, observation, model, _ = subset
    with pytest.raises(ValueError, match="missing from the bound Bundle"):
        predictor.predict(replace(cold, model_id="per_level_irt"))
    with pytest.raises(ValueError, match="same session context"):
        other_session = replace(observation.context, session_id="other-session")
        predictor.predict(replace(cold, response_history=(replace(observation, context=other_session),), seq_num=2))
    model.predict.assert_not_called()
