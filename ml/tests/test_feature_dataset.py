from copy import deepcopy
from hashlib import sha256
import json

import pytest

from adaptive_ml.cli import main
from adaptive_ml.data.ingest import canonical, fingerprint, ingest, read_config
from adaptive_ml.data.synthetic import generate
from adaptive_ml.data.validate import validate
from adaptive_ml.features import (
    CandidateQuestion, ChildProfile, PriorResponse, SessionContext, build_dataset, build_one, project_features,
)
from conftest import BANK, CURRENT_BANK, CURRENT_PLANS, FIXTURE, PLANS


def _write_clean(directory, result, mode="override", newline=b"\n"):
    directory.mkdir(exist_ok=True)
    for name in ("cleaned", "sessions"):
        (directory / f"{name}.jsonl").write_bytes(b"".join(canonical(row) + newline for row in result[name]))
    report = {**result["quality_report"], "metadata_mode": mode}
    (directory / "quality_report.json").write_bytes(canonical(report) + newline)
    return directory


@pytest.fixture
def historical(tmp_path, bank, plans):
    def clean(document=None, *, name="history", source_kind="fixture"):
        source = FIXTURE
        if document is not None:
            source = tmp_path / f"{name}.json"
            source.write_bytes(canonical(document))
        result = validate(ingest(source, source_kind, session_id="historical"),
                          {bank["bank_version"]: bank}, plans=[plans])
        return result, _write_clean(tmp_path / name, result)
    return clean


def test_historical_oracle_and_online_parity(historical):
    t3, path = historical()
    dataset = build_dataset(path, "fixture")
    rows, report = dataset["features"], dataset["feature_report"]
    assert (report["bank_version"], report["metadata_mode"], report["source_kind"]) == (
        "prototype-0.3.3", "override", "fixture")
    assert report["validation_policy_version"] == "m1-v2"
    assert report["formal_round1_eligible_sessions"] == 0
    assert report["label_counts"] == {"correct": 2, "incorrect": 8}
    assert report["feature_set_dimensions"] == {"static": 10, "optimized": 15}
    assert report["bank_fingerprint"] == fingerprint(read_config(BANK)[0])
    assert report["plans_fingerprint"] == fingerprint(read_config(PLANS)[0])
    assert len(rows) == 10
    features = [row["features"] for row in rows]
    assert [row["history_count"] for row in features] == list(range(10))
    assert [row["historical_accuracy"] for row in features] == [None, 0, 1/2, 2/3, 1/2, 2/5, 1/3, 2/7, 1/4, 2/9]
    assert [row["recent_accuracy"] for row in features] == [None, 0, 1/2, 2/3, 2/3, 1/3, 0, 0, 0, 0]
    assert features[3]["historical_mean_response_time"] == pytest.approx(0.5184666667, abs=1e-10)
    assert features[3]["historical_mean_audio_replays"] == 0.0
    assert all(row["type_knowledge"] == row["type_logic"] == 0 for row in features)

    context = SessionContext(rows[0]["session_id"], rows[0]["child_id"], report["bank_version"], 1, "R1")
    profile = ChildProfile(context, t3["cleaned"][0]["age_month"])
    history = []
    for raw, row in zip(t3["cleaned"], rows, strict=True):
        candidate = CandidateQuestion(context, raw["question_id"], raw["question_difficulty"],
                                      raw["question_type"], raw["n_options"], raw["seq_num"])
        assert row["features"] == build_one(profile, history, candidate)
        assert row["target"] == {"is_correct": raw["is_correct"]}
        assert row["observation"] == {"response_time": raw["response_time"], "audio_replays": raw["audio_replays"]}
        history.append(PriorResponse(candidate, raw["is_correct"], raw["response_time"], raw["audio_replays"]))


def _mutate(session, positions, bank):
    items = {item["item_id"]: item for item in bank["items"]}
    for seq in positions:
        row = session["responses"][str(seq)]
        item = items[row["question_id"]]
        row["is_correct"] = not row["is_correct"]
        index, option = next((index, option) for index, option in enumerate(item["options"])
                             if (option["option_id"] == item["correct_option_id"]) == row["is_correct"])
        row.update(selected_option=index, selected_option_id=option["option_id"], response_time=101.0, audio_replays=5)


@pytest.mark.parametrize("positions,unchanged_through", [((4,), 4), (tuple(range(5, 11)), 4), ((2,), 2)])
def test_offline_leakage_and_allowed_suffix(historical, payload, bank, positions, unchanged_through):
    _, original = historical(payload)
    _mutate(payload, positions, bank)
    _, altered = historical(payload, name="altered")
    before, after = (build_dataset(path, "fixture")["features"] for path in (original, altered))
    for first, second in zip(before, after, strict=True):
        seq = first["seq_num"]
        assert project_features(first["features"], "static") == project_features(second["features"], "static")
        if seq <= unchanged_through:
            assert first["features"] == second["features"]
        if seq in positions:
            assert first["target"]["is_correct"] is not second["target"]["is_correct"]
            assert second["observation"] == {"response_time": 101.0, "audio_replays": 5}
    seq = min(positions)
    if seq < 10:
        assert after[seq]["features"]["history_count"] == seq
        change = int(after[seq - 1]["target"]["is_correct"]) - int(before[seq - 1]["target"]["is_correct"])
        assert after[seq]["features"]["historical_accuracy"] == pytest.approx(
            before[seq]["features"]["historical_accuracy"] + change / seq)


def test_canonical_selection_alias_statuses_and_same_child_isolation(historical, payload, bank, plans, tmp_path):
    r2 = {**deepcopy(payload), "round": 2, "condition": "A", "order_in_round2": 1}
    rejected = {**deepcopy(payload), "child_id": "REJECT", "responses": {}}
    pending = {**deepcopy(payload), "child_id": "PENDNG", "ended_at": 1}
    alias = tmp_path / "alias.json"
    alias.write_bytes(canonical({"canonical": payload}))
    outputs = []
    for index in range(2):
        source = tmp_path / f"source-{index}.json"
        source.write_bytes(canonical({"canonical": payload, "other": r2, "rejected": rejected, "pending": pending}))
        t3 = validate([ingest(source, "fixture"), ingest(alias, "fixture")],
                      {bank["bank_version"]: bank}, plans=[plans])
        # Reverse session records to put the alias before the canonical record.
        t3["sessions"].reverse()
        dataset = build_dataset(_write_clean(tmp_path / f"eligible-{index}", t3), "fixture")
        assert dataset["feature_report"]["exclusion_reasons"] == {
            "non_r1": 1, "rejected": 1, "pending": 1, "deduplicated": 1}
        outputs.append(dataset["features"])
        _mutate(r2, range(1, 11), bank)
    assert outputs[0] == outputs[1]


@pytest.mark.parametrize("artifact", ["cleaned.jsonl", "sessions.jsonl", "quality_report.json"])
def test_missing_artifacts(historical, artifact):
    _, path = historical()
    (path / artifact).unlink()
    with pytest.raises(FileNotFoundError, match=artifact):
        build_dataset(path, "fixture")


@pytest.mark.parametrize("corruption,message", [
    ("label_report", "count mismatch for correct"), ("eligible_report", "round1_eligible_sessions"),
    ("incomplete", "Incomplete canonical session"), ("duplicate_response", "Duplicate cleaned response key"),
    ("duplicate_session", "Duplicate canonical"), ("bad_context", "row context"),
    ("mixed_kind", "source kind mismatch"), ("wrong_flags", "eligibility flags"),
    ("bad_bank_hash", "bank fingerprint"), ("absent_bank_version", "bank version is absent"),
    ("bad_policy", "policy version mismatch"),
    ("bad_bank_metadata", "disagrees with validated"), ("missing_prior_observation", "audio_replays"),
    ("empty", "No eligible"),
])
def test_artifact_reconciliation(historical, payload, corruption, message):
    if corruption == "empty":
        payload["round"], payload["condition"], payload["order_in_round2"] = 2, "A", 1
    t3, path = historical(payload)
    report = t3["quality_report"]
    first = t3["cleaned"][0]
    if corruption == "label_report":
        report["responses"]["correct"] += 1
    elif corruption == "eligible_report":
        report["round1_eligible_sessions"] = 0
    elif corruption == "incomplete":
        t3["cleaned"].pop()
    elif corruption == "duplicate_response":
        t3["cleaned"][-1] = first
    elif corruption == "duplicate_session":
        t3["sessions"].append(t3["sessions"][0])
    elif corruption == "bad_context":
        first["round"] = True
    elif corruption == "mixed_kind":
        t3["sessions"][0]["source_kind"] = "synthetic"
    elif corruption == "wrong_flags":
        first["eligible_round1"] = False
    elif corruption == "bad_bank_hash":
        report["bank_fingerprints"][payload["bank_version"]] = "bad"
    elif corruption == "absent_bank_version":
        del report["bank_fingerprints"][payload["bank_version"]]
    elif corruption == "bad_policy":
        first["policy_version"] = "m1-v1"
    elif corruption == "bad_bank_metadata":
        first["bank_metadata"]["n_options"] = 9
    elif corruption == "missing_prior_observation":
        del first["audio_replays"]
    _write_clean(path, t3)
    with pytest.raises((ValueError, KeyError), match=message):
        build_dataset(path, "fixture")


def test_mixed_eligible_bank_versions(tmp_path, payload, bank, plans):
    second = {**payload, "child_id": "OTHER2", "bank_version": "different"}
    source = tmp_path / "both.json"
    source.write_bytes(canonical({"one": payload, "two": second}))
    result = validate(ingest(source, "fixture"), {bank["bank_version"]: bank,
                      "different": {**bank, "bank_version": "different"}}, plans=[plans])
    with pytest.raises(ValueError, match="single bank version"):
        build_dataset(_write_clean(tmp_path / "mixed", result), "fixture")


@pytest.fixture
def current_real(tmp_path):
    bank, plans = (read_config(path)[0] for path in (CURRENT_BANK, CURRENT_PLANS))
    document, _, _ = generate(bank, plans, 3, 42)
    source = tmp_path / "mock-real.json"
    source.write_bytes(canonical(document))
    result = validate(ingest(source, "real"), {bank["bank_version"]: bank}, plans=[plans])
    return result, _write_clean(tmp_path / "real-clean", result, "current")


def test_real_cli_and_fail_closed(tmp_path, current_real):
    _, clean = current_real
    with pytest.raises(ValueError, match="trusted current"):
        build_dataset(clean, "real")
    out = tmp_path / "features"
    assert main(["features", "--input", str(clean), "--source-kind", "real", "--out", str(out)]) == 0
    report = json.loads((out / "feature_report.json").read_bytes())
    assert report["formal_round1_eligible_sessions"] == 3
    assert report["source_kind"] == "real"
    assert "mock-real.json" not in (out / "feature_report.json").read_text()


@pytest.mark.parametrize("change,message", [
    ("version", "Stale real artifact.*version"), ("bank", "bank fingerprint differs"),
    ("plans", "plans fingerprint differs"), ("override", "current T3 metadata mode"),
    ("missing_plans", "one matching bank and plans"), ("formal_flag", "eligibility flags"),
])
def test_formal_current_guard(tmp_path, current_real, change, message):
    result, clean = current_real
    metadata = [CURRENT_BANK, CURRENT_PLANS]
    if change in ("version", "bank", "plans"):
        index = int(change == "plans")
        document = read_config(metadata[index])[0]
        if change == "version":
            document["bank_version"] = "newer"
        else:
            document["test_metadata"] = "same version with changed snapshot"
        metadata[index] = tmp_path / "current-test-metadata.json"
        metadata[index].write_bytes(canonical(document))
    elif change == "missing_plans":
        result["quality_report"].update(plan_versions=[], plan_fingerprints={})
    elif change == "formal_flag":
        result["sessions"][0]["eligible_formal_round1"] = False
    _write_clean(clean, result, "override" if change == "override" else "current")
    with pytest.raises(ValueError, match=message):
        build_dataset(clean, "real", current_metadata=tuple(metadata))


def test_stale_real_cli_publishes_no_output(tmp_path, current_real, capsys):
    result, clean = current_real
    report = result["quality_report"]
    version = next(iter(report["bank_fingerprints"]))
    report["bank_fingerprints"][version] = "0" * 64
    _write_clean(clean, result, "current")
    out = tmp_path / "stale"
    with pytest.raises(SystemExit) as error:
        main(["features", "--input", str(clean), "--source-kind", "real", "--out", str(out)])
    assert error.value.code == 2
    assert "Stale real artifact" in capsys.readouterr().err
    assert not out.exists()


def test_fingerprints_and_deterministic_order(tmp_path, historical, payload, bank):
    t3, clean = historical(payload)
    base = build_dataset(clean, "fixture")
    t3["cleaned"].reverse()
    for record in (*t3["cleaned"], *t3["sessions"], *t3["quality_report"]["input_sources"]):
        record["source_file"] = "different machine/source.json"
    reordered = build_dataset(_write_clean(tmp_path / "reordered", t3, newline=b"\r\n"), "fixture")
    assert base["features"] == reordered["features"]
    assert [row["seq_num"] for row in reordered["features"]] == list(range(1, 11))
    report, reordered_report = (dataset["feature_report"] for dataset in (base, reordered))
    for field in ("schema_fingerprint", "feature_dataset_fingerprint"):
        assert report[field] == reordered_report[field]
    assert report["input_artifact_sha256"] != reordered_report["input_artifact_sha256"]
    assert report["schema_fingerprint"] == fingerprint(base["feature_schema"])
    for name, digest in report["input_artifact_sha256"].items():
        assert digest == sha256((clean / name).read_bytes()).hexdigest()

    for change in ("label", "observation"):
        modified = deepcopy(payload)
        if change == "label":
            _mutate(modified, (10,), bank)
            for field in ("response_time", "audio_replays"):
                modified["responses"]["10"][field] = payload["responses"]["10"][field]
        else:
            modified["responses"]["10"]["audio_replays"] += 1
        _, changed_clean = historical(modified, name=f"last-{change}")
        changed = build_dataset(changed_clean, "fixture")
        assert [row["features"] for row in base["features"]] == [row["features"] for row in changed["features"]]
        assert report["feature_dataset_fingerprint"] != changed["feature_report"]["feature_dataset_fingerprint"]


def test_synthetic_cli_preserves_rows_and_serializes_standard_json(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["generate", "--children", "8", "--seed", "42", "--out", "generated"]) == 0
    assert main(["ingest", "--input", "generated/round1.json", "--source-kind", "synthetic", "--out", "raw"]) == 0
    assert main(["validate", "--input", "raw", "--out", "clean"]) == 0
    command = ["features", "--input", "clean", "--source-kind", "synthetic", "--out", "features"]
    assert main(command) == 0
    output = tmp_path / "features"
    assert {file.name for file in output.iterdir()} == {"features.jsonl", "feature_schema.json", "feature_report.json"}
    original = (output / "features.jsonl").read_bytes()
    assert b"null" in original and b"NaN" not in original and b"Infinity" not in original
    rows = [json.loads(line) for line in original.splitlines()]
    cleaned = [json.loads(line) for line in (tmp_path / "clean/cleaned.jsonl").read_bytes().splitlines()]
    by_key = {(line["session_id"], line["seq_num"]): line for line in cleaned}
    assert len(rows) == len(by_key) == 80
    keys = [(row["session_id"], row["seq_num"]) for row in rows]
    assert keys == sorted(by_key)
    for row, key in zip(rows, keys, strict=True):
        validated = by_key[key]
        assert row["target"]["is_correct"] is validated["is_correct"]
        assert row["question_type"] == validated["question_type"]
        assert row["is_anchor"] is validated["bank_metadata"]["is_anchor"]
        assert row["features"]["n_options"] == validated["n_options"]
        assert row["features"]["type_hybrid"] == 0
        for kind in ("knowledge", "logic"):
            assert row["features"][f"type_{kind}"] == int(validated["question_type"] == kind)
    report = json.loads((output / "feature_report.json").read_bytes())
    assert report["formal_round1_eligible_sessions"] == 0
    assert report["history_count_distribution"] == {str(count): 8 for count in range(10)}
    assert {key for key, count in report["missing_feature_counts"].items() if count == 8} == set(
        json.loads((output / "feature_schema.json").read_bytes())["nullable_fields"])
    with pytest.raises(SystemExit) as error:
        main(command)
    assert error.value.code == 2
    assert "already exists" in capsys.readouterr().err
    assert (output / "features.jsonl").read_bytes() == original


def test_cli_help_and_errors_publish_no_partial_output(tmp_path, historical, capsys):
    _, clean = historical()
    with pytest.raises(SystemExit) as error:
        main(["features", "--help"])
    assert error.value.code == 0
    assert "--source-kind {fixture,synthetic,real}" in capsys.readouterr().out
    out = tmp_path / "out"
    for source_kind, message in (("invalid", "invalid choice"), ("synthetic", "source kind mismatch"),
                                 ("fixture", "cleaned.jsonl")):
        if source_kind == "fixture":
            (clean / "cleaned.jsonl").unlink()
        with pytest.raises(SystemExit) as error:
            main(["features", "--input", str(clean), "--source-kind", source_kind, "--out", str(out)])
        assert error.value.code == 2
        assert message in capsys.readouterr().err
        assert not out.exists()
