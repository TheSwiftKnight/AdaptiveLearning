"""Check the saved Engineering Bundle against its original fitted models."""

from dataclasses import replace

import numpy as np

from ..features.build import CandidateQuestion, ChildProfile, PriorResponse, SessionContext, build_one
from ..models import irt
from ..models.config import RELOAD_ATOL
from ..models.inputs import project_model_inputs
from ..models.registry import REGISTRY
from ..experiments.features import FeatureProjection
from ..experiments.search import projection_spec


def _irt_candidate(question):
    return irt.Candidate(question.context, question.seq_num, question.question_difficulty, question.n_options)


def verify_prediction_parity(originals, loaded, examples, *, model_metadata=None):
    if originals.keys() != loaded.keys():
        raise ValueError("Prediction parity requires the same fitted and reloaded model IDs")
    for case_id, case in examples["cases"].items():
        profile = case["child_profile"]
        child = ChildProfile(SessionContext(**profile["context"]), profile["age_month"])

        def question(payload):
            return CandidateQuestion(**{**payload, "context": SessionContext(**payload["context"])})

        candidate = question(case["candidate_question"])
        history = tuple(PriorResponse(**{**row, "question": question(row["question"])})
                        for row in case["response_history"])
        features = build_one(child, history, candidate)
        for model_id, model in loaded.items():
            original = originals[model_id].model
            tolerance = RELOAD_ATOL.get(model_id, RELOAD_ATOL["default"])
            if model_id == irt.MODEL_ID:
                if not np.array_equal(original.difficulty, model.difficulty):
                    raise ValueError("Prediction parity failed for IRT difficulty")
                observations = tuple(irt.Observation(_irt_candidate(row.question), row.is_correct) for row in history)
                for level in irt.LEVELS:
                    item = _irt_candidate(replace(candidate, question_difficulty=level))
                    p, diagnostics = model.predict(item, observations)
                    expected, expected_diagnostics = original.predict(item, observations)
                    if not np.allclose([p, *diagnostics.values()], [expected, *expected_diagnostics.values()],
                                       atol=tolerance, rtol=0):
                        raise ValueError(f"Prediction parity failed for {model_id}, {case_id}, level {level}")
            else:
                spec = REGISTRY[model_id]
                if model_metadata and model_metadata[model_id]["feature_set"] == "custom":
                    spec = projection_spec(spec, FeatureProjection(tuple(model_metadata[model_id]["ordered_feature_names"])))
                inputs = project_model_inputs(spec, ({"features": features},))
                if not np.allclose(model.predict(inputs), original.predict(inputs), atol=tolerance, rtol=0):
                    raise ValueError(f"Prediction parity failed for {model_id}, {case_id}")
