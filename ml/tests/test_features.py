from dataclasses import replace

import pytest

from adaptive_ml.data.ingest import fingerprint
from adaptive_ml.features import (
    CandidateQuestion, ChildProfile, PriorResponse, SessionContext, build_one,
    feature_count, feature_names, project_features, schema_document,
)


@pytest.fixture
def example():
    context = SessionContext("session", "CHILD2", "bank", 1, "R1")
    profile = ChildProfile(context, 48)
    questions = [CandidateQuestion(context, f"item-{seq}", 3, "knowledge", 9, seq) for seq in range(1, 11)]
    responses = [PriorResponse(question, correct, rt, replays) for question, correct, rt, replays in zip(
        questions, [False, True, True, False, False, True, True, False, True, False],
        (0, 2, 5, 61, 3, 4, 5, 6, 7, 8), range(10), strict=True)]
    return profile, questions, responses


def test_schema_and_feature_order(example):
    expected_static = (
        "age_month",
        "question_difficulty",
        "n_options",
        "seq_num",
        "type_color",
        "type_shape",
        "type_size",
        "type_hybrid",
        "type_knowledge",
        "type_logic",
    )
    expected_optimized = (
        *expected_static,
        "history_count",
        "historical_accuracy",
        "recent_accuracy",
        "historical_mean_response_time",
        "historical_mean_audio_replays",
    )
    assert feature_names("static") == expected_static == feature_names()[:10]
    assert feature_names() == expected_optimized
    assert (feature_count("static"), feature_count()) == (10, 15)
    schema = schema_document()
    assert schema["feature_sets"]["optimized"]["groups"] == ["static", "historical_basic"]
    assert schema["feature_sets"]["static"]["groups"] == ["static"]
    assert schema["feature_sets"]["static"]["ordered_feature_names"] == list(expected_static)
    assert schema["feature_sets"]["optimized"]["ordered_feature_names"] == list(expected_optimized)
    assert schema["nullable_fields"] == list(expected_optimized[11:])
    assert fingerprint(schema) == fingerprint(schema_document())
    profile, questions, _ = example
    values = build_one(profile, [], questions[0])
    shuffled = dict(reversed(tuple(values.items())))
    assert project_features(shuffled, "static") == (48, 3, 9, 1, 0, 0, 0, 0, 1, 0)
    assert project_features(shuffled) == (*project_features(shuffled, "static"), 0, None, None, None, None)
    with pytest.raises(ValueError, match="Unknown feature set"):
        project_features(values, "extended")


@pytest.mark.parametrize("kind", ["color", "shape", "size", "hybrid", "knowledge", "logic"])
def test_one_hot_and_actual_option_count(example, kind):
    profile, questions, _ = example
    candidate = replace(questions[0], question_type=kind, n_options=6)
    values = build_one(profile, [], candidate)
    assert values["n_options"] == 6
    assert values[f"type_{kind}"] == 1
    assert sum(values[name] for name in feature_names("static")[4:]) == 1
    assert all(type(values[name]) is int for name in feature_names("static"))


@pytest.mark.parametrize("field,value", [
    ("question_type", "unknown"), ("question_type", "practice"), ("question_difficulty", 0),
    ("question_difficulty", True), ("n_options", 3.0), ("n_options", True), ("seq_num", True),
])
def test_invalid_candidate(example, field, value):
    with pytest.raises(ValueError, match=field):
        replace(example[1][0], **{field: value})


@pytest.mark.parametrize("count,accuracy,recent,rt,replays", [
    (0, None, None, None, None), (1, 0, 0, 0, 0), (2, 1/2, 1/2, 1, 1/2),
    (3, 2/3, 2/3, 7/3, 1), (4, 1/2, 2/3, 17, 1.5), (5, 2/5, 1/3, 71/5, 2),
])
def test_history_math(example, count, accuracy, recent, rt, replays):
    profile, questions, responses = example
    features = build_one(profile, responses[:count], questions[count])
    assert project_features(features)[10:] == (count, accuracy, recent, rt, replays)
    if count:
        assert all(type(value) is float for value in project_features(features)[11:])


@pytest.mark.parametrize("correct", [True, False])
def test_uniform_history_and_finite_large_rt(example, correct):
    profile, questions, responses = example
    history = [replace(response, is_correct=correct, response_time=1.5e308) for response in responses[:9]]
    vector = build_one(profile, history, questions[9])
    assert project_features(vector)[10:] == (9, float(correct), float(correct), 1.5e308, 4.0)


@pytest.mark.parametrize("field,value", [
    ("response_time", float("nan")), ("response_time", float("inf")), ("response_time", -1),
    ("response_time", True), ("audio_replays", -1), ("audio_replays", 0.5), ("audio_replays", True),
    ("is_correct", 0),
])
def test_invalid_observation(example, field, value):
    with pytest.raises(ValueError, match=field):
        replace(example[2][0], **{field: value})


def test_invalid_age_and_round(example):
    profile, _, _ = example
    with pytest.raises(ValueError, match="age_month"):
        replace(profile, age_month=True)
    with pytest.raises(ValueError, match="round/condition"):
        replace(profile.context, round=True)


def test_identity_context_is_required(example):
    profile, questions, responses = example
    with pytest.raises(ValueError, match="SessionContext"):
        replace(profile, context=None)
    with pytest.raises(ValueError, match="SessionContext"):
        replace(questions[0], context=None)
    with pytest.raises(ValueError, match="CandidateQuestion"):
        replace(responses[0], question=None)


@pytest.mark.parametrize("positions", [(2, 1, 3), (1, 1, 3), (1, 3), (1, 2), (1, 2, 3, 4), (1, 2, 3, 5)])
def test_invalid_sequential_prefix(example, positions):
    profile, questions, responses = example
    with pytest.raises(ValueError, match="[Hh]istory"):
        build_one(profile, [responses[seq - 1] for seq in positions], questions[3])


@pytest.mark.parametrize("changes", [
    {"session_id": "different"}, {"child_id": "OTHER2"}, {"bank_version": "different"},
    {"round": 2, "condition": "A"},
])
def test_context_isolation(example, changes):
    profile, questions, responses = example
    other = replace(profile.context, **changes)
    with pytest.raises(ValueError, match="contexts differ"):
        build_one(profile, [replace(responses[0], question=replace(questions[0], context=other))], questions[1])
    with pytest.raises(ValueError, match="contexts differ"):
        build_one(profile, [], replace(questions[0], context=other))


def test_same_round_cross_condition(example):
    profile, questions, responses = example
    condition_a = replace(profile.context, round=2, condition="A")
    condition_b = replace(condition_a, condition="B")
    with pytest.raises(ValueError, match="contexts differ"):
        build_one(replace(profile, context=condition_a),
                  [replace(responses[0], question=replace(questions[0], context=condition_b))],
                  replace(questions[1], context=condition_a))


def test_candidate_id_cannot_recur_in_history(example):
    profile, questions, responses = example
    with pytest.raises(ValueError, match="excluding the candidate"):
        build_one(profile, responses[:1], replace(questions[1], question_id=questions[0].question_id))


@pytest.mark.parametrize("k", [0, 3, 5])
def test_frozen_prefix_has_actual_position_and_stays_frozen(example, k):
    profile, questions, responses = example
    mutated = [replace(response, is_correct=not response.is_correct, response_time=999, audio_replays=8)
               if index >= max(3, k) else response for index, response in enumerate(responses)]
    for candidate in questions[5:]:
        vector = build_one(profile, responses[:k], candidate, mode="frozen_prefix")
        assert vector == build_one(profile, mutated[:k], candidate, mode="frozen_prefix")
        assert (vector["seq_num"], vector["history_count"]) == (candidate.seq_num, k)
        assert vector["historical_accuracy"] == (None if k == 0 else (2 / k))


def test_frozen_invalid_prefix_and_unknown_mode(example):
    profile, questions, responses = example
    with pytest.raises(ValueError, match="contiguous"):
        build_one(profile, [responses[0], responses[2]], questions[7], mode="frozen_prefix")
    with pytest.raises(ValueError, match="Unknown feature construction mode"):
        build_one(profile, [], questions[0], mode="extended")
