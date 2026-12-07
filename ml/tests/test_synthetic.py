import hashlib

import pytest

from adaptive_ml.data.ingest import canonical
from adaptive_ml.data.synthetic import ANOMALIES, generate


@pytest.mark.parametrize("size", [10, 30, 140, 141])
def test_generation_matches_all_plan_assignments(bank, plans, pipeline, size):
    document, manifest, _ = generate(bank, plans, size, 42)
    _, result = pipeline(document, source="synthetic")
    assert len(result["cleaned"]) == 10 * size
    assert len(document["children"]) == len(document["sessions"]) == size
    assert {warning["code"] for warning in result["warnings"]} <= {"all_incorrect"}
    assert not result["rejects"]
    assert all(not row["eligible_formal_round1"] for row in result["cleaned"])
    for key, session in document["sessions"].items():
        assignment = manifest["assignments"][key]
        assert [r["question_id"] for r in session["responses"].values()] == plans["round1"][assignment["plan_index"]]
        assert session["started_at"] <= session["ended_at"] < session["uploaded_at"]
    for cycle in {item["cycle"] for item in manifest["assignments"].values()}:
        assigned = [row["plan_index"] for row in manifest["assignments"].values() if row["cycle"] == cycle]
        assert len(assigned) == len(set(assigned))


def test_same_seed_is_byte_reproducible(bank, plans):
    first = generate(bank, plans, 30, 42, ["duplicate-key"])
    second = generate(bank, plans, 30, 42, ["duplicate-key"])
    assert canonical(first[:2]) == canonical(second[:2]) and first[2] == second[2]
    other = generate(bank, plans, 30, 43, ["duplicate-key"])
    assert hashlib.sha256(canonical(first[0])).digest() != hashlib.sha256(canonical(other[0])).digest()


@pytest.mark.parametrize("name", ANOMALIES)
def test_anomaly_fixtures_use_shared_validation(bank, plans, pipeline, name):
    _, _, cases = generate(bank, plans, 10, 42, [name])
    _, result = pipeline(cases[name], source="synthetic")
    report = result["quality_report"]
    issue = ANOMALIES[name]
    if issue:
        assert report["issue_counts"][issue] == 1
    if name in {"long-rt", "all-incorrect", "replay"}:
        assert len(result["cleaned"]) == 10
    else:
        assert not result["cleaned"]
        assert len(result["rejects"]) == (9 if name == "missing-response" else 10)
    assert sum(report["responses"][k] for k in (
        "valid", "rejected", "quarantined_with_session", "pending", "deduplicated"
    )) == report["responses"]["read"]
    assert sum(group["read"] for group in report["breakdowns"]["seq_num"].values()) == report["responses"]["read"]
