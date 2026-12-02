import hashlib
import json

import pytest

from adaptive_ml.data.ingest import ingest
from adaptive_ml.data.validate import validate
from conftest import FIXTURE, OLD_FIXTURE


def _canonical_json_sha256(raw: bytes) -> str:
    """Hash fixture content independently of the ingestion fingerprint."""
    canonical = json.dumps(
        json.loads(raw), sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


@pytest.mark.parametrize(
    "formatted",
    [
        pytest.param(b'{\r\n  "name": "shape",\r\n  "answers": [1, 2]\r\n}\r\n', id="crlf"),
        pytest.param(b'{\n    "name": "shape",\n    "answers": [1, 2]\n}\n', id="indentation"),
        pytest.param(b'{"name":"shape","answers":[1,2]}', id="compact"),
        pytest.param(b'{\n  "answers": [1, 2],\n  "name": "shape"\n}\n', id="object-key-order"),
    ],
)
def test_fixture_hash_ignores_json_formatting(formatted):
    original = b'{\n  "name": "shape",\n  "answers": [1, 2]\n}\n'
    assert _canonical_json_sha256(formatted) == _canonical_json_sha256(original)


@pytest.mark.parametrize(
    "changed",
    [
        pytest.param(b'{"name":"color","answers":[1,2]}', id="field-value"),
        pytest.param(b'{"name":"shape","answers":[2,1]}', id="array-order"),
    ],
)
def test_fixture_hash_detects_json_content_changes(changed):
    original = b'{"name":"shape","answers":[1,2]}'
    assert _canonical_json_sha256(changed) != _canonical_json_sha256(original)


def test_current_and_legacy_fixture(bank, plans):
    # Derived from the historical raw hashes: CRLF for FIXTURE and LF for OLD_FIXTURE.
    known_hashes = {
        FIXTURE: "474ce83a5349abe918e442d49244f6ec2df173108574fad7e2a0e7c5b6a8bba6",
        OLD_FIXTURE: "e14a009cea29267c7f2b110eced501a638a543edb0baa0c7fcd4d0f381450b7d",
    }
    for path, expected in known_hashes.items():
        before = path.read_bytes()
        assert _canonical_json_sha256(before) == expected
        raw = ingest(path, "fixture")
        result = validate(raw, {bank["bank_version"]: bank}, plans=[plans])
        assert len(raw["sessions"]) == 1 and len(raw["raw_rows"]) == 10
        assert all(type(row["is_correct"]) is bool for row in raw["raw_rows"])
        assert path.read_bytes() == before
        if path == FIXTURE:
            assert raw["sessions"][0]["id_origin"] == "fixture_fingerprint"
            assert len(result["cleaned"]) == 10 and not result["rejects"]
            assert result["quality_report"]["responses"]["correct"] == 2
            assert [row["question_id"] for row in result["cleaned"]] == plans["round1"][0]
            assert all(not row["eligible_formal_round1"] for row in result["cleaned"])
        else:
            assert len(result["rejects"]) == 10
            assert result["quality_report"]["issue_counts"]["unknown_bank_version"] == 1


def test_fixture_id_uses_canonical_payload(tmp_path, payload):
    moved = tmp_path / "sorted.json"
    moved.write_text(json.dumps(payload, sort_keys=True), encoding="utf-8")
    original, reordered = ingest(FIXTURE, "fixture"), ingest(moved, "fixture")
    assert original["sessions"][0]["session_id"] == reordered["sessions"][0]["session_id"]
    assert original["summary"]["source"]["source_sha256"] != reordered["summary"]["source"]["source_sha256"]


@pytest.mark.parametrize(("envelope", "array_offset"), [
    ("single", None), ("root", None), ("sessions", None),
    ("root", 0), ("sessions", 1), ("single", 0), ("single", 1),
])
def test_envelopes_and_responses_have_same_core(payload, pipeline, envelope, array_offset):
    key = "trusted-test-key"
    _, original = pipeline(payload, session_id=key, name="original.json")
    responses = payload["responses"]
    if array_offset is not None:
        payload["responses"] = [None] * array_offset + [responses[str(i)] for i in range(1, 11)]
    document = {"sessions": {key: payload}} if envelope == "root" else {key: payload} if envelope == "sessions" else payload
    raw, result = pipeline(document, session_id=key if envelope == "single" else None)
    assert raw["summary"]["input_format"] == envelope
    assert not result["rejects"]
    fields = ("session_id", "child_id", "age_month", "round", "condition", "bank_version", "raw_response", "bank_metadata")
    assert [{k: row[k] for k in fields} for row in result["cleaned"]] == [
        {k: row[k] for k in fields} for row in original["cleaned"]
    ]
    first = raw["raw_rows"][0]
    assert first["response_key"] == ("0" if array_offset == 0 else "1")
    assert first["json_path"].endswith('["responses"]["1"]' if array_offset is None else f'["responses"][{array_offset}]')


def test_real_session_id_requires_delivery_key(payload, pipeline):
    payload["session_id"] = "embedded-key"
    raw, result = pipeline(payload, source="real")
    assert raw["sessions"][0]["session_id"] is None
    assert result["quality_report"]["issue_counts"]["missing_session_id"] == 1
    _, result = pipeline(payload, source="real", session_id="different")
    assert result["quality_report"]["issue_counts"]["session_id_conflict"] == 1
    _, result = pipeline(payload, source="real", session_id="embedded-key")
    assert len(result["cleaned"]) == 10
    assert result["quality_report"]["issue_counts"]["missing_uploaded_at"] == 1


@pytest.mark.parametrize(("document", "shape", "code"), [
    (b'{', "auto", "invalid_json"),
    ({}, "auto", "ambiguous_format"),
    ({"sessions": {}}, "auto", "ambiguous_format"),
    ({"sessions": {}}, "root", "empty_sessions"),
    ([], "root", "invalid_envelope"),
    ({"sessions": []}, "root", "invalid_envelope"),
    ({"broken": []}, "sessions", "invalid_session"),
    ({"child_id": "AAAAAA", "responses": {}, "sessions": {"S": {}}}, "auto", "ambiguous_format"),
])
def test_malformed_input_has_diagnostics(document, shape, code, pipeline):
    raw, result = pipeline(document, shape=shape)
    assert code in raw["summary"]["issue_counts"]
    assert code in result["quality_report"]["issue_counts"]
    assert not result["cleaned"]


@pytest.mark.parametrize("leading_null", [False, True])
def test_sparse_array_retains_original_index(payload, pipeline, leading_null):
    answers = [payload["responses"][str(i)] for i in range(1, 11)]
    answers[3] = None
    payload["responses"] = ([None] if leading_null else []) + answers
    raw, result = pipeline(payload)
    assert len(raw["raw_rows"]) == 9
    assert result["quality_report"]["responses"]["missing"] == 1
    fifth = next(row for row in result["rejects"] if row["seq_num"] == 5)
    assert fifth["json_path"].endswith("[5]" if leading_null else "[4]")
    assert fifth["status"] == "quarantined_with_session"


def test_duplicate_nested_and_root_keys_are_located(payload, pipeline):
    original = json.dumps(payload)
    duplicate_response = original.replace('"seq_num": 1,', '"seq_num": 1, "seq_num": 9,', 1)
    raw, result = pipeline(duplicate_response.encode())
    issue = next(i for i in result["issues"] if i["code"] == "duplicate_json_key")
    assert issue["json_path"] == '$["responses"]["1"]["seq_num"]'
    assert issue["raw_value"] == {"first": 1, "repeated": 9}
    assert raw["raw_rows"][0]["seq_num"] == 1
    dup_root = ('{"sessions":{"s":' + original + '},"sessions":{"t":' + original + '}}').encode()
    _, result = pipeline(dup_root)
    assert len(result["rejects"]) == 10 and not result["cleaned"]
