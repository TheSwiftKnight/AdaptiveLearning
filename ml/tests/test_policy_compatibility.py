"""m1-v1 regression cases built from a synthetic game, without research records."""

from copy import deepcopy
import json

import pytest

from adaptive_ml.data.ingest import ingest
from adaptive_ml.data.synthetic import generate
from adaptive_ml.data.validate import ValidationPolicy, load_banks, validate


@pytest.fixture
def game(bank, plans):
    snapshot, _, _ = generate(bank, plans, 1, seed=42)
    return next(iter(snapshot["sessions"].values()))


def read_root(tmp_path, sessions, children):
    path = tmp_path / "example.json"
    path.write_text(json.dumps({"sessions": sessions, "children": children}), encoding="utf-8")
    # Exercise the real-export code path with entirely invented participants.
    return ingest(path, "real", "root")


def test_mixed_version_root_arrays(tmp_path, bank, plans, game):
    version = bank["bank_version"]
    alternate = deepcopy(bank)
    alternate["bank_version"] = "alternate"
    first = game["responses"]["1"]
    item = next(i for i in alternate["items"] if i["item_id"] == first["question_id"])
    other_choice = next(o["option_id"] for o in item["options"]
                        if o["option_id"] != first["selected_option_id"])
    item["correct_option_id"] = other_choice if first["is_correct"] else first["selected_option_id"]

    sessions = {}
    for sid, child, ver in [
        ("original", "DEMOAA", version),
        ("alternate", "DEMOBB", "alternate"),
        ("unavailable", "DEMOCC", "unavailable"),
        ("legacy", "a" * 32, version),
    ]:
        session = deepcopy(game)
        session.update(child_id=child, bank_version=ver)
        answers = [session["responses"][str(i)] for i in range(1, 11)]
        if sid == "alternate":
            answers[0]["is_correct"] = not first["is_correct"]
        session["responses"] = [None, *answers]
        sessions[sid] = session
    # DEMOBB has no node. DEMODD has a node but never played.
    children = {child: {"created_at": 1} for child in ("DEMOAA", "DEMOCC", "DEMODD")}
    raw = read_root(tmp_path, sessions, children)
    assert raw["summary"]["children"] == children
    assert raw["summary"]["issue_counts"] == {}
    assert len(raw["raw_rows"]) == 40
    for row in raw["raw_rows"]:
        seq = row["seq_num"]
        assert row["response_key"] == str(seq)
        assert row["json_path"].endswith(f'["responses"][{seq}]')
        assert row["raw_response"] == sessions[row["session_id"]]["responses"][seq]

    result = validate(raw, {version: bank, "alternate": alternate},
                      plans=[plans, {**plans, "bank_version": "alternate"}])
    assert {s["session_id"]: s["status"] for s in result["sessions"]} == {
        "original": "valid", "alternate": "valid", "unavailable": "rejected", "legacy": "rejected",
    }
    assert {(i["session_id"], i["code"], i["field"]) for i in result["issues"]
            if i["severity"] != "structural"} == {
        ("alternate", "missing_child_node", None),
        ("unavailable", "unknown_bank_version", "bank_version"),
        ("legacy", "invalid_session_field", "child_id"),
    }
    assert [(i["session_id"], i["code"]) for i in result["warnings"]] == [
        ("alternate", "missing_child_node")]
    assert len(result["cleaned"]) == len(result["rejects"]) == 20
    assert all(r["status"] == "quarantined_with_session" for r in result["rejects"])
    assert result["quality_report"]["responses"]["missing"] == 0


@pytest.mark.parametrize("different_contents", [False, True])
def test_duplicate_bank_version(tmp_path, bank, different_contents):
    other = deepcopy(bank)
    if different_contents:
        other["items"][0]["prompt_text"] += " updated"
    paths = [tmp_path / "first.json", tmp_path / "second.json"]
    for path, snapshot in zip(paths, (bank, other)):
        path.write_text(json.dumps(snapshot), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate bank version"):
        load_banks(paths)


def test_duplicate_plan_version(game, bank, plans, pipeline):
    raw, _ = pipeline(game)
    with pytest.raises(ValueError, match="unique matching bank version"):
        validate(raw, {bank["bank_version"]: bank}, plans=[plans, deepcopy(plans)])


def test_plans_membership_and_optional_matching(game, bank, plans, pipeline):
    raw, _ = pipeline(game)
    banks = {bank["bank_version"]: bank}
    sequence = [game["responses"][str(i)]["question_id"] for i in range(1, 11)]
    different = next(plan for plan in plans["round1"] if plan != sequence)
    for sequences in ([sequence, different], [different, sequence]):
        result = validate(raw, banks, plans=[{**plans, "round1": sequences}])
        assert "round1_plan_mismatch" not in result["quality_report"]["issue_counts"]
        assert len(result["cleaned"]) == 10
    wrong = {**plans, "round1": [different]}
    assert validate(raw, banks, plans=[wrong])["quality_report"]["issue_counts"]["round1_plan_mismatch"] == 1
    banks["other"] = {**bank, "bank_version": "other"}
    result = validate(raw, banks, plans=[{**wrong, "bank_version": "other"}])
    assert "round1_plan_mismatch" not in result["quality_report"]["issue_counts"]
    assert len(result["cleaned"]) == 10


def test_six_level_plan_is_unsupported(game, bank, plans, pipeline):
    raw, _ = pipeline(game)
    items = {i["item_id"]: i for i in bank["items"]}
    sequence = list(plans["round1"][0])
    levels = [items[key]["level"] for key in sequence]
    index = next(i for i, level in enumerate(levels) if levels.count(level) > 1)
    extra = {**items[sequence[index]], "item_id": "extra-six", "level": 6}
    sequence[index] = extra["item_id"]
    banks = {bank["bank_version"]: {**bank, "items": [*bank["items"], extra]}}
    assert len(validate(raw, banks)["cleaned"]) == 10
    with pytest.raises(ValueError, match="Invalid Round 1 plan"):
        validate(raw, banks, plans=[{**plans, "round1": [sequence]}])


@pytest.mark.parametrize("condition,order", [("A", 1), ("B", 2)])
def test_real_round2_eligibility(game, pipeline, condition, order):
    game.update(round=2, condition=condition, order_in_round2=order)
    if condition == "B":
        game["model_version"] = "test-model"
        for response in game["responses"].values():
            response.update(theta_before=0, theta_after=0, se_before=1, se_after=1, p_predicted=0.7)
    _, result = pipeline(game, source="real", session_id="round-two")
    assert len(result["cleaned"]) == 10
    for record in [*result["sessions"], *result["cleaned"]]:
        assert record["status"] == "valid"
        assert not record["eligible_round1"] and not record["eligible_formal_round1"]
    report = result["quality_report"]
    assert report["round1_eligible_sessions"] == report["formal_round1_eligible_sessions"] == 0


def test_missing_round2_irt_fields(game, pipeline):
    game.update(round=2, condition="B", order_in_round2=2, model_version="test-model")
    _, result = pipeline(game)
    assert not result["cleaned"]
    missing = [i for i in result["issues"] if i["code"] == "missing_required_field"]
    assert len(missing) == 50
    assert {i["field"] for i in missing} == {
        "theta_before", "theta_after", "se_before", "se_after", "p_predicted",
    }


def test_all_correct_and_clock_boundaries(game, bank, pipeline):
    items = {i["item_id"]: i for i in bank["items"]}
    for response in game["responses"].values():
        item = items[response["question_id"]]
        correct = item["correct_option_id"]
        index = next(i for i, option in enumerate(item["options"]) if option["option_id"] == correct)
        response.update(selected_option=index, selected_option_id=correct, is_correct=True)
    for seq, rt in enumerate((0, 0.099, 0.1, 60, 60.001), 1):
        game["responses"][str(seq)]["response_time"] = rt
    game["uploaded_at"] = game["ended_at"] - 1
    root = {"children": {game["child_id"]: {"created_at": 1}}, "sessions": {"example": game}}
    _, result = pipeline(root, source="real")
    assert len(result["cleaned"]) == result["quality_report"]["responses"]["correct"] == 10
    assert result["sessions"][0]["eligible_formal_round1"]
    assert [(i["code"], i["response_key"]) for i in result["warnings"]] == [("long_response_time", "5")]


def test_historical_policy_reproduces_fixture(payload, pipeline, bank, plans):
    raw, _ = pipeline(payload)
    result = validate(raw, {bank["bank_version"]: bank}, ValidationPolicy("m1-v1"), plans=[plans])
    report = result["quality_report"]
    assert report["policy_version"] == "m1-v1"
    assert (report["responses"]["valid"], report["responses"]["correct"],
            report["responses"]["incorrect"]) == (10, 2, 8)
