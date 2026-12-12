from collections import Counter
from hashlib import sha256

import pytest

from adaptive_ml.data.ingest import canonical, fingerprint
from adaptive_ml.data.split import load_splits
from conftest import CURRENT_BANK, CURRENT_PLANS, HISTORICAL_BANK, HISTORICAL_PLANS
from test_split import _run
from training_support import read_json, read_jsonl
from test_group_kfold import assert_legacy_split_identity


METADATA = {
    "0.4.2": (HISTORICAL_BANK, HISTORICAL_PLANS),
    "0.5.0": (CURRENT_BANK, CURRENT_PLANS),
}
LEVEL_EXPOSURE = {1: 336, 2: 196, 3: 336, 4: 196, 5: 336}
TYPE_EXPOSURE = {"color": 244, "shape": 120, "size": 104, "knowledge": 64, "logic": 868}


@pytest.fixture(scope="module", params=METADATA, ids=METADATA)
def versioned_export(request, tmp_path_factory):
    version = request.param
    root = tmp_path_factory.mktemp(f"bank-{version}")
    bank, plans = METADATA[version]
    options = {"bank": bank, "plans": plans} if version == "0.4.2" else {}
    generated = _run("generate", root / "generated", children=140, seed=42, **options)
    document = generated / "round1.json"
    manifest = generated / "round1.manifest.json"
    raw = _run("ingest", root / "raw", input=document, manifest=manifest, source_kind="synthetic")
    payload = read_json(document)["sessions"]
    summary, = read_json(raw / "ingestion_summary.json")
    assert summary["sessions_read"] == 140 and summary["responses_read"] == 1400
    assert not summary["input_failed"] and summary["responses_skipped"] == 0
    assert summary["source"]["source_kind"] == "synthetic"
    assert summary["source"]["source_sha256"] == sha256(document.read_bytes()).hexdigest()
    assert summary["source"]["manifest_sha256"] == sha256(manifest.read_bytes()).hexdigest()
    assert summary["manifest"] == read_json(manifest)
    assert summary["manifest"]["bank_sha256"] == sha256(bank.read_bytes()).hexdigest()
    assert summary["manifest"]["plans_sha256"] == sha256(plans.read_bytes()).hexdigest()
    rows = read_jsonl(raw / "raw_responses.jsonl")
    assert len({(row["session_id"], row["response_key"]) for row in rows}) == 1400
    for row in rows:
        original = payload[row["session_id"]]
        assert row["bank_version"] == original["bank_version"] == f"prototype-{version}"
        assert row["child_id"] == original["child_id"]
        assert row["question_id"] == original["responses"][row["response_key"]]["question_id"]
    return version, raw, payload


@pytest.mark.parametrize("target", METADATA)
def test_metadata_isolation(versioned_export, target, tmp_path):
    version, raw, _ = versioned_export
    bank, plans = METADATA[target]
    options = {"bank": bank, "plans": plans} if target == "0.4.2" else {}
    clean = _run("validate", tmp_path / "clean", input=raw, **options)
    report = read_json(clean / "quality_report.json")
    assert report["formal_round1_eligible_sessions"] == 0
    assert report["sessions"]["pending"] == 0
    assert report["sessions"]["valid"] == (140 if version == target else 0)
    assert report["sessions"]["rejected"] == (0 if version == target else 140)
    rows = read_jsonl(clean / "cleaned.jsonl")
    if version != target:
        assert rows == []
        assert report["issue_counts"]["unknown_bank_version"] == 140
    else:
        assert len(rows) == 1400
        items = {item["item_id"]: item for item in read_json(bank)["items"]}
        for row in rows:
            item = items[row["question_id"]]
            selected_id = item["options"][row["selected_option"]]["option_id"]
            assert row["selected_option_id"] == selected_id
            assert row["is_correct"] == (selected_id == item["correct_option_id"])
            assert row["n_options"] == item["n_options"]


def test_matched_bank_rejects_corrupted_observations(versioned_export, tmp_path):
    version, _, payload = versioned_export
    bank, plans = METADATA[version]
    session_id, session = next(iter(payload.items()))
    responses = {key: dict(row) for key, row in session["responses"].items()}
    responses["1"]["is_correct"] = not responses["1"]["is_correct"]
    responses["2"]["selected_option_id"] = "unknown-option"
    responses["3"]["n_options"] = 6 if responses["3"]["n_options"] == 9 else 9
    source = tmp_path / "corrupt.json"
    source.write_bytes(canonical({"sessions": {session_id: {**session, "responses": responses}}}))
    raw = _run("ingest", tmp_path / "raw", input=source, source_kind="synthetic")
    clean = _run("validate", tmp_path / "clean", input=raw, bank=bank, plans=plans)
    report = read_json(clean / "quality_report.json")
    assert report["sessions"]["rejected"] == 1 and report["formal_round1_eligible_sessions"] == 0
    for reason in ("correctness_mismatch", "selected_option_id_mismatch", "question_metadata_mismatch"):
        assert report["issue_counts"][reason] == 1
    assert any(issue["field"] == "n_options" for issue in read_jsonl(clean / "issues.jsonl"))


def test_acceptance_current_bank_140_children(tmp_path):
    bank, plans = map(read_json, (CURRENT_BANK, CURRENT_PLANS))
    assert bank["bank_version"] == plans["bank_version"] == "prototype-0.5.0"
    assert fingerprint(bank) == "dc01f733d78c579b30e4cc523b9d736b1e9ff3943cf81b3f57a970deb63213dc"
    assert fingerprint(plans) == "b6e4420c4c02f07d60a7b6546a485e7ecce24c84ed2472cb62d6ed44a91d8091"
    practice, = (item for item in bank["items"] if item["level"] == 0)
    assert (practice["item_id"], practice["n_options"], practice["question_type"]) == ("practice_01", 1, "practice")
    formal = {item["item_id"]: item for item in bank["items"] if item["level"]}
    assert len(bank["items"]) == 61 and len(formal) == 60
    assert Counter(item["level"] for item in formal.values()) == dict.fromkeys(range(1, 6), 12)
    assert Counter(item["question_type"] for item in formal.values()) == {
        "color": 7, "shape": 7, "size": 6, "knowledge": 4, "logic": 36,
    }
    assert all(key.startswith("v5_level") and item["n_options"] == 9 for key, item in formal.items())
    assert len(plans["round1"]) == 140
    anchors = {key for key, item in formal.items() if item["is_anchor"]}
    assert len(anchors) == 3
    for plan in plans["round1"]:
        assert len(set(plan)) == 10 and anchors <= set(plan)
        assert {formal[key]["level"] for key in plan} == set(LEVEL_EXPOSURE)

    runs = []
    for run in (tmp_path / "first", tmp_path / "repeat"):
        generated = _run("generate", run / "generated", children=140, seed=42)
        raw = _run("ingest", run / "raw", input=generated / "round1.json",
                   manifest=generated / "round1.manifest.json", source_kind="synthetic")
        clean = _run("validate", run / "clean", input=raw)
        quality = read_json(clean / "quality_report.json")
        assert quality["policy_version"] == "m1-v2" and quality["metadata_mode"] == "current"
        assert quality["sessions"] == {"read": 140, "valid": 140, "rejected": 0, "pending": 0, "deduplicated": 0}
        assert quality["formal_round1_eligible_sessions"] == 0
        assert (quality["responses"]["valid"], quality["responses"]["correct"],
                quality["responses"]["incorrect"]) == (1400, 787, 613)
        features = _run("features", run / "features", input=clean, source_kind="synthetic")
        folds = _run("split", run / "folds", input=features)
        split = load_splits(features, folds)
        report = read_json(features / "feature_report.json")
        assert report["feature_set_dimensions"] == {"static": 10, "optimized": 15}
        assert report["schema_fingerprint"] == "fc72d54b51cd68ef080fc1656267d6c6ccc41d81a973c2e5591ebf2a24b5fea2"
        assert_legacy_split_identity(split, "499bc82c052460cd578286c3c3b0c6bc3e4f897b5dfd62c5a63a3c52e33be567")
        records = read_jsonl(features / "features.jsonl")
        assert Counter(row["features"]["history_count"] for row in records) == dict.fromkeys(range(10), 140)
        assert Counter(row["features"]["question_difficulty"] for row in records) == LEVEL_EXPOSURE
        assert Counter(row["question_type"] for row in records) == TYPE_EXPOSURE
        assert all(row["features"]["n_options"] == 9 and row["features"]["type_hybrid"] == 0 for row in records)
        for field in read_json(features / "feature_schema.json")["nullable_fields"]:
            assert sum(row["features"][field] is None for row in records) == 140
            assert all(row["features"][field] is None for row in records if row["seq_num"] == 1)
        assert all(split.report["integrity_checks"].values())
        assert len(split.report["folds"]) == 5
        for fold in split.report["folds"]:
            assert (fold["train_child_count"], fold["test_child_count"]) == (112, 28)
            assert (fold["train_response_count"], fold["test_response_count"]) == (1120, 280)
        for name, digest in split.report["input_provenance"]["input_artifact_sha256"].items():
            assert digest == sha256((features / name).read_bytes()).hexdigest()
        runs.append((read_json(generated / "round1.json"), records, split.child_folds, split.response_folds,
                     report["feature_dataset_fingerprint"], split.report["fingerprints"]))

    assert runs[0] == runs[1]
    assert runs[0][4] == "f04b8e3562fb5bb457f239c47d97dd06af5fb5921e609a5251a81cf284528bbc"
    assert runs[0][5] == {
        "child_assignment_fingerprint": "7c20caceefb42f0e0631ca461ef7201c3f660f0510cfd165a6b7423f7049dbcf",
        "response_assignment_fingerprint": "7c92fa77983dd93f52524013a605764d849da1b6f2ee65785a9dd8288fa516ff",
        "split_fingerprint": "afddb680c002846ee7397e5cf80dc3a18c2a948aedfb0b48ef058367b313cd13",
    }
