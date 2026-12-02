from copy import deepcopy

import pytest

from adaptive_ml.data.validate import validate


@pytest.mark.parametrize(("field", "value", "code"), [
    ("is_correct", "false", "invalid_response_field"),
    ("audio_replays", True, "invalid_response_field"),
    ("response_time", -0.1, "invalid_response_time"),
    ("response_time", float("nan"), "invalid_response_time"),
    ("response_time", float("inf"), "invalid_response_time"),
    ("response_time", None, "missing_response_field"),
    ("seq_num", 2, "duplicate_seq_num"),
    ("selected_option_id", "Z", "selected_option_id_mismatch"),
    ("question_difficulty", 3, "question_metadata_mismatch"),
    ("n_options", 6, "question_metadata_mismatch"),
    ("question_type", "shape", "question_metadata_mismatch"),
    ("theta_before", 0, "unexpected_conditional_field"),
    ("presented_at", "bad", "invalid_response_field"),
])
def test_bad_response_quarantines_whole_session(payload, pipeline, field, value, code):
    payload["responses"]["1"][field] = value
    _, result = pipeline(payload)
    report = result["quality_report"]
    assert report["issue_counts"][code] >= 1
    assert report["responses"]["valid"] == 0
    assert report["responses"]["rejected"] + report["responses"]["quarantined_with_session"] == 10
    assert result["rejects"][0]["raw_response"][field] is not None or value is None


def test_absent_and_explicit_null_are_structural(payload, pipeline):
    del payload["model_version"]
    payload["responses"]["1"]["theta_before"] = None
    _, result = pipeline(payload)
    first = result["cleaned"][0]
    assert first["model_version"] is None and "model_version" not in first["session_fields_present"]
    assert first["theta_before"] is None and "theta_before" in first["response_fields_present"]
    counts = result["quality_report"]["structural_missing"]
    assert counts == {
        "order_in_round2": 1, "model_version": 1, "uploaded_at": 1,
        "theta_before": 10, "se_before": 10, "p_predicted": 10, "theta_after": 10, "se_after": 10,
    }


def test_only_matching_snapshot_defines_correctness(payload, pipeline, bank):
    raw, _ = pipeline(payload)
    alternate = deepcopy(bank)
    alternate["bank_version"] = "alternate"
    item = next(i for i in alternate["items"] if i["item_id"] == "level1_01")
    item["correct_option_id"] = payload["responses"]["1"]["selected_option_id"]
    banks = {b["bank_version"]: b for b in (bank, alternate)}
    assert len(validate(raw, banks)["cleaned"]) == 10
    payload["bank_version"] = "alternate"
    other, _ = pipeline(payload, name="other.json")
    result = validate(other, banks)
    assert result["quality_report"]["issue_counts"]["correctness_mismatch"] == 1
    assert not result["cleaned"]


def test_exact_duplicate_and_conflicting_session_ids(payload, pipeline, bank):
    first, _ = pipeline({"s": payload}, name="first.json")
    second, _ = pipeline({"sessions": {"s": payload}}, name="same.json")
    banks = {bank["bank_version"]: bank}
    result = validate([first, second], banks)
    assert result["quality_report"]["sessions"] == {
        "read": 2, "valid": 1, "rejected": 0, "pending": 0, "deduplicated": 1
    }
    assert result["quality_report"]["responses"]["deduplicated"] == 10
    assert len(result["cleaned"]) == 10
    payload["responses"]["1"]["audio_replays"] += 1
    changed, _ = pipeline({"s": payload}, name="changed.json")
    result = validate([first, changed], banks)
    assert not result["cleaned"]
    assert result["quality_report"]["issue_counts"]["conflicting_session_id"] == 2


def test_identity_and_clock_warnings_are_pending(payload, pipeline):
    other = deepcopy(payload)
    other["age_month"] += 1
    other["responses"]["2"]["presented_at"] = other["responses"]["1"]["presented_at"] - 1
    _, result = pipeline({"sessions": {"one": payload, "two": other}})
    report = result["quality_report"]
    assert report["sessions"]["pending"] == 2
    assert report["responses"]["pending"] == 20
    assert report["issue_counts"]["multiple_round1_sessions"] == 2
    assert report["issue_counts"]["child_age_conflict"] == 2
    assert report["issue_counts"]["presented_at_out_of_order"] == 1


def test_plan_mismatch_warns_and_retains_complete_history(payload, pipeline, bank):
    replacement = next(i for i in bank["items"] if i["item_id"] == "level1_04")
    key = replacement["correct_option_id"]
    index = next(i for i, option in enumerate(replacement["options"]) if option["option_id"] == key)
    payload["responses"]["3"].update(
        question_id=replacement["item_id"], question_type=replacement["question_type"],
        selected_option=index, selected_option_id=key, is_correct=True,
    )
    _, result = pipeline(payload)
    assert result["quality_report"]["issue_counts"]["round1_plan_mismatch"] == 1
    assert len(result["cleaned"]) == 10


def test_round2_validation_keeps_records_outside_round1(payload, pipeline):
    payload.update(round=2, condition="B", order_in_round2=2, model_version="test-model")
    for row in payload["responses"].values():
        row.update(theta_before=0.0, theta_after=0.1, se_before=1.0, se_after=0.9, p_predicted=0.55)
    _, result = pipeline(payload)
    assert len(result["cleaned"]) == 10
    assert not any(row["eligible_round1"] for row in result["cleaned"])
    payload["responses"]["1"]["p_predicted"] = 0.2
    _, result = pipeline(payload)
    assert result["quality_report"]["issue_counts"]["prediction_below_guessing_floor"] == 1
    assert not result["cleaned"]


def test_malformed_session_fields_are_rejected_without_crashing(payload, pipeline):
    payload.update(child_id=[], bank_version={}, age_month=True)
    _, result = pipeline(payload)
    assert result["quality_report"]["issue_counts"]["invalid_session_field"] == 3
    assert len(result["rejects"]) == 10
