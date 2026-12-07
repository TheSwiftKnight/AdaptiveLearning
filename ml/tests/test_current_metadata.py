"""Current metadata and CLI integration without research records."""

from collections import Counter
from copy import deepcopy
import json

import pytest

from adaptive_ml import cli
from adaptive_ml.data.ingest import fingerprint, ingest, read_config
from adaptive_ml.data.synthetic import generate
from adaptive_ml.data.validate import ValidationPolicy, index_bank, validate
from conftest import CURRENT_BANK, CURRENT_PLANS, FIXTURE, ROOT
from test_cli import _cli


@pytest.fixture
def current_metadata():
    return tuple(read_config(path)[0] for path in (CURRENT_BANK, CURRENT_PLANS))


def test_current_defaults_from_ml_directory(tmp_path, monkeypatch, current_metadata):
    bank, plans = current_metadata
    monkeypatch.chdir(ROOT / "ml")
    generated, raw, clean = (tmp_path / name for name in ("generated", "raw", "clean"))
    children = len(plans["round1"])
    assert cli.main(["generate", "--children", str(children), "--seed", "42", "--out", str(generated)]) == 0
    snapshot = generated / "round1.json"
    manifest_path = generated / "round1.manifest.json"
    manifest = read_config(manifest_path)[0]
    batch = ingest(snapshot, "synthetic", manifest_path=manifest_path)
    assert batch["summary"]["manifest"] == manifest
    assert manifest["metadata_mode"] == "current"
    assert Counter(a["plan_index"] for a in manifest["assignments"].values()) == {
        index: 1 for index in range(children)
    }
    assert cli.main(["ingest", "--input", str(snapshot), "--source-kind", "synthetic",
                     "--manifest", str(manifest_path), "--out", str(raw)]) == 0
    _cli("validate", "--input", raw, "--out", clean)
    report = read_config(clean / "quality_report.json")[0]
    version = bank["bank_version"]
    assert manifest["bank_sha256"] == read_config(CURRENT_BANK)[1]
    assert manifest["plans_sha256"] == read_config(CURRENT_PLANS)[1]
    assert report["bank_fingerprints"] == {version: fingerprint(bank)}
    assert report["plan_fingerprints"] == {version: fingerprint(plans)}
    assert report["input_sources"] == [batch["summary"]["source"]]
    assert report["metadata_mode"] == "current"
    assert report["policy_version"] == "m1-v2"
    assert report["sessions"] == {"read": children, "valid": children, "rejected": 0,
                                   "pending": 0, "deduplicated": 0}
    assert report["responses"]["valid"] == children * 10
    assert report["formal_round1_eligible_sessions"] == 0
    items = index_bank(bank)
    for row in cli._read_jsonl(clean / "cleaned.jsonl"):
        assignment = manifest["assignments"][row["session_id"]]
        assert row["question_id"] == plans["round1"][assignment["plan_index"]][row["seq_num"] - 1]
        item = items[row["question_id"]]
        assert row["question_type"] == item["question_type"]
        assert row["n_options"] == item["n_options"]
        assert row["is_correct"] == (row["selected_option_id"] == item["correct_option_id"])


@pytest.mark.parametrize("qtype", ["knowledge", "logic"])
def test_new_formal_types_and_exact_response_matching(qtype, bank, plans, pipeline):
    item = next(item for item in bank["items"] if item["item_id"] == plans["round1"][0][0])
    item.update(question_type=qtype, target_features={})
    with pytest.raises(ValueError, match="Invalid metadata"):
        index_bank(bank, ValidationPolicy("m1-v1"))
    document, _, _ = generate(bank, plans, len(plans["round1"]), 42)
    session = next(s for s in document["sessions"].values() if s["responses"]["1"]["question_type"] == qtype)
    _, result = pipeline(session)
    assert len(result["cleaned"]) == 10
    response = session["responses"]["1"]
    response["question_type"] = "hybrid"
    assert "question_metadata_mismatch" in pipeline(session)[1]["quality_report"]["issue_counts"]
    for invalid in ("typo", [], 1, True):
        response["question_type"] = invalid
        _, result = pipeline(session)
        assert not result["cleaned"]
        assert any(i["code"] == "invalid_response_field" and i["field"] == "question_type"
                   for i in result["issues"])
    response["question_type"] = qtype
    response["is_correct"] = not response["is_correct"]
    _, result = pipeline(session)
    assert not result["cleaned"]
    assert result["quality_report"]["issue_counts"]["correctness_mismatch"] == 1


@pytest.mark.parametrize("qtype", ["typo", [], 1, "practice"])
def test_bank_rejects_invalid_formal_types(bank, qtype):
    item = next(item for item in bank["items"] if item["level"])
    item["question_type"] = qtype
    with pytest.raises(ValueError, match="Invalid metadata"):
        index_bank(bank)


def test_current_only_keeps_raw_versions_but_cleans_only_current(tmp_path, current_metadata):
    bank, plans = current_metadata
    document, _, _ = generate(bank, plans, 3, 42)
    current, repeated, invalid = document["sessions"].values()
    old = json.loads(FIXTURE.read_bytes())
    assert old["bank_version"] != bank["bank_version"]
    old.update(child_id=current["child_id"], age_month=96)
    unknown = {**old, "bank_version": "unavailable"}
    missing = {k: v for k, v in old.items() if k != "bank_version"}
    duplicate_child = deepcopy(repeated)
    invalid["responses"]["1"]["is_correct"] = not invalid["responses"]["1"]["is_correct"]
    document["sessions"] = dict(current=current, repeated=repeated, duplicate=duplicate_child,
                                invalid=invalid, old=old, unknown=unknown, missing=missing)
    snapshot = tmp_path / "input.json"
    snapshot.write_text(json.dumps(document), encoding="utf-8")
    raw, clean = tmp_path / "raw", tmp_path / "clean"
    _cli("ingest", "--source-kind", "real", "--input", snapshot, "--out", raw)
    ingested = {s["session_id"]: s for s in cli._read_jsonl(raw / "session_index.jsonl")}
    assert set(ingested) == set(document["sessions"])
    for key, session in document["sessions"].items():
        assert ingested[key]["metadata"].get("bank_version") == session.get("bank_version")
    assert len(cli._read_jsonl(raw / "raw_responses.jsonl")) == 70
    _cli("validate", "--input", raw, "--out", clean)
    validated = {s["session_id"]: s for s in cli._read_jsonl(clean / "sessions.jsonl")}
    rows = cli._read_jsonl(clean / "cleaned.jsonl")
    assert len(rows) == 10 and {r["session_id"] for r in rows} == {"current"}
    for key, reason in (("old", "unknown_bank_version"), ("unknown", "unknown_bank_version"),
                        ("missing", "missing_session_field"), ("invalid", "correctness_mismatch")):
        assert validated[key]["status"] == "rejected"
        assert reason in validated[key]["reason_codes"]
        assert not validated[key]["eligible_formal_round1"]
    for key in ("repeated", "duplicate"):
        assert validated[key]["status"] == "pending"
        assert "multiple_round1_sessions" in validated[key]["reason_codes"]
    assert validated["current"]["eligible_formal_round1"]
    assert not validated["current"]["reason_codes"]
    assert all(r["bank_metadata"] is None for r in cli._read_jsonl(clean / "rejects.jsonl")
               if r["session_id"] in {"old", "unknown", "missing"})


@pytest.mark.parametrize("missing", ["content/question_bank.json", "web/src/setup/question-plans.json"])
def test_missing_default_metadata(tmp_path, monkeypatch, missing):
    monkeypatch.setattr(cli, "_repository_root", lambda: tmp_path)
    for relative in ("content/question_bank.json", "web/src/setup/question-plans.json"):
        if relative != missing:
            path = tmp_path / relative
            path.parent.mkdir(parents=True)
            path.write_text("{}", encoding="utf-8")
    out = tmp_path / "generated"
    with pytest.raises(SystemExit, match="2"):
        cli.main(["generate", "--children", "1", "--seed", "42", "--out", str(out)])
    assert not out.exists()


def test_partial_overrides_and_plan_version_mismatch(tmp_path, plans):
    matching = _cli("generate", "--bank", CURRENT_BANK, "--children", 1, "--seed", 42,
                    "--out", tmp_path / "generated")
    assert matching["bank_version"] == read_config(CURRENT_BANK)[0]["bank_version"]
    override = read_config(tmp_path / "generated/round1.manifest.json")[0]
    assert override["metadata_mode"] == "override"
    mismatched = tmp_path / "mismatch.json"
    mismatched.write_text(json.dumps({**plans, "bank_version": "mismatched"}), encoding="utf-8")
    error = _cli("generate", "--plans", mismatched, "--children", 1, "--seed", 42,
                 "--out", tmp_path / "bad", expected=2)
    assert "Bank and plan versions must match" in error
    raw = tmp_path / "raw"
    _cli("ingest", "--source-kind", "fixture", "--input", FIXTURE, "--out", raw)
    error = _cli("validate", "--input", raw, "--plans", mismatched, "--out", tmp_path / "bad", expected=2)
    assert "unique matching bank version" in error
    assert not (tmp_path / "bad").exists()
