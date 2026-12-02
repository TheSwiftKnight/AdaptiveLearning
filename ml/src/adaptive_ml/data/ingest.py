"""Loss-aware reader for local session snapshots."""

import hashlib
import json
from collections import Counter
from math import isfinite
from pathlib import Path


SESSION_FIELDS = set("""
    session_id child_id age_month round condition order_in_round2 started_at ended_at
    uploaded_at bank_version model_version app_version device responses
""".split())
B_FIELDS = ("theta_before", "se_before", "p_predicted", "theta_after", "se_after")
RESPONSE_FIELDS = set("""
    seq_num question_id question_difficulty question_type n_options selected_option
    selected_option_id is_correct response_time audio_replays presented_at
""".split()) | set(B_FIELDS)
EXPECTED_SEQ = set(range(1, 11))


class ObjectPairs(list):
    """Distinguish JSON objects from arrays before checking repeated keys."""


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
                      allow_nan=False).encode("utf-8")


def fingerprint(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def json_path(parent, key):
    return f"{parent}[{key}]" if type(key) is int else f"{parent}[{json.dumps(key)}]"


def _read(data):
    def read_float(token):
        value = float(token)
        return value if isfinite(value) else {"$nonfinite_number": token}

    issues = []

    def visit(value, path):
        if isinstance(value, ObjectPairs):
            result = {}
            for key, child in value:
                location = (*path, key)
                parsed = visit(child, location)
                if key in result:
                    issues.append((location, "duplicate_json_key",
                                   {"first": result[key], "repeated": parsed}))
                else:
                    result[key] = parsed
            return result
        if isinstance(value, list):
            return [visit(child, (*path, index)) for index, child in enumerate(value)]
        return value

    parsed = json.loads(data.decode("utf-8-sig"), object_pairs_hook=ObjectPairs,
                        parse_float=read_float,
                        parse_constant=lambda token: {"$nonfinite_number": token})
    return visit(parsed, ()), issues


def read_config(path):
    """Read a trusted local configuration, rejecting ambiguous JSON."""
    data = Path(path).read_bytes()
    value, issues = _read(data)
    if issues or not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object with unique keys in {path}")
    return value, hashlib.sha256(data).hexdigest()


def _format(document):
    if not isinstance(document, dict) or not document:
        return None
    fields = {"responses", "child_id", "round", "bank_version"}

    def looks_like_payload(node):
        return isinstance(node, dict) and (
            isinstance(node.get("responses"), (dict, list))
            or any(key in node and not isinstance(node[key], dict) for key in fields - {"responses"})
        )

    root_sessions = document.get("sessions")
    children = document.get("children")
    root = (isinstance(root_sessions, dict) and bool(root_sessions) and not looks_like_payload(root_sessions)
            or isinstance(children, dict) and not looks_like_payload(children))
    candidates = [
        shape for shape, matches in (
            ("root", root),
            ("single", looks_like_payload(document) and not (
                set(document) == {"responses"} and looks_like_payload(document["responses"])
            )),
            ("sessions", any(looks_like_payload(value) for value in document.values())),
        ) if matches
    ]
    return candidates[0] if len(candidates) == 1 else None


def ingest(path, source_kind, input_format="auto", session_id=None, *, manifest_path=None):
    """Return raw_rows, sessions, and an ingestion summary without editing input."""
    if source_kind not in {"fixture", "synthetic", "real"}:
        raise ValueError("source_kind must be fixture, synthetic, or real")
    if input_format not in {"auto", "single", "root", "sessions"}:
        raise ValueError("Unknown input format")
    path = Path(path)
    data = path.read_bytes()
    source = {"source_kind": source_kind, "source_file": str(path.resolve()),
              "source_sha256": hashlib.sha256(data).hexdigest()}
    sidecar = path.with_name(path.stem + ".manifest.json")
    manifest = None
    if manifest_path is not None or sidecar.is_file():
        manifest, manifest_hash = read_config(manifest_path if manifest_path is not None else sidecar)
        if manifest.get("source_kind") != source_kind or manifest.get("input_sha256") != source["source_sha256"]:
            raise ValueError("Manifest source kind or input SHA-256 does not match")
        source["manifest_sha256"] = manifest_hash

    result = {"raw_rows": [], "sessions": [],
              "summary": {"source": source, "manifest": manifest, "issues": []}}
    summary = result["summary"]
    issues = summary["issues"]

    def issue(code, location, *, session_path=None, response_key=None, value=None):
        issues.append({**source, "code": code, "json_path": location, "session_path": session_path,
                       "response_key": response_key, "raw_value": value})

    def finish():
        summary.update(sessions_read=len(result["sessions"]), responses_read=len(result["raw_rows"]),
                       sessions_with_issues=len({i["session_path"] for i in issues if i["session_path"] is not None}),
                       input_failed=any(i["code"] in {"invalid_json", "ambiguous_format", "invalid_envelope"}
                                        for i in issues),
                       responses_skipped=sum(i["code"] in {"missing_response", "invalid_response"} for i in issues),
                       issue_counts=dict(Counter(i["code"] for i in issues)))
        return result

    try:
        document, duplicates = _read(data)
    except (ValueError, RecursionError) as error:
        issue("invalid_json", "$", value=str(error))
        return finish()

    shape = _format(document) if input_format == "auto" else input_format
    summary["input_format"] = shape
    prefix = ("sessions",) if shape == "root" else ()
    children = document.get("children") if shape == "root" and isinstance(document, dict) else None
    summary["children"] = children
    if not shape:
        issue("ambiguous_format", "$")
    elif not isinstance(document, dict):
        issue("invalid_envelope", "$", value=document)
    if shape and isinstance(document, dict):
        if session_id is not None and shape != "single":
            raise ValueError("--session-id is only for a single-session payload")
        if shape == "single":
            nodes = [(None, document)]
        else:
            container = document.get("sessions", {}) if shape == "root" else document
            if not isinstance(container, dict):
                issue("invalid_envelope", '$["sessions"]', value=container)
                container = {}
            if shape == "root" and "children" in document and not isinstance(children, dict):
                issue("invalid_children", '$["children"]', value=children)
            if shape == "root":
                for field in sorted(document.keys() - {"sessions", "children"}):
                    issue("unknown_root_field", json_path("$", field))
            nodes = list(container.items())
            if not nodes:
                issue("empty_sessions", '$["sessions"]' if prefix else "$")
    else:
        nodes = []

    for key, payload in nodes:
        location = '$["sessions"]' if prefix else "$"
        location = json_path(location, key) if key is not None else location
        metadata = {k: v for k, v in payload.items() if k != "responses"} if isinstance(payload, dict) else {}
        sid = key if key is not None else session_id
        origin = "outer_key" if key is not None else "supplied" if session_id is not None else "missing"
        if sid is None and source_kind == "fixture" and shape == "single" and isinstance(payload, dict):
            sid, origin = f"fixture-{fingerprint(payload)}", "fixture_fingerprint"
        if not isinstance(sid, str) or not sid.strip():
            issue("missing_session_id", location, session_path=location)
        if "session_id" in metadata and metadata["session_id"] != sid:
            issue("session_id_conflict", location, session_path=location, value=metadata["session_id"])
        if not isinstance(payload, dict):
            issue("invalid_session", location, session_path=location, value=payload)
        for name in sorted(metadata.keys() - SESSION_FIELDS):
            issue("unknown_session_field", json_path(location, name), session_path=location)

        responses = payload.get("responses") if isinstance(payload, dict) else None
        response_path = json_path(location, "responses")
        row_start = len(result["raw_rows"])
        offset = None
        if isinstance(responses, list):
            # A short dense array may be missing its final answer, while a
            # one-based Firebase array may be missing any position after null.
            leading_null = bool(responses) and responses[0] is None
            zero_based_sequence = any(isinstance(row, dict) and type(row.get("seq_num")) is int
                                      and row["seq_num"] == i + 1 for i, row in enumerate(responses[1:], 1))
            offset = 0 if leading_null and (len(responses) == 11 or not zero_based_sequence) else 1
            entries = list(enumerate(responses))
            if offset == 0:
                entries = entries[1:]
            response_shape = "array"
        elif isinstance(responses, dict):
            entries = list(responses.items())
            response_shape = "object"
        else:
            entries, response_shape = [], "invalid"
            issue("invalid_responses", response_path, session_path=location, value=responses)

        expected_keys = ({str(seq) for seq in EXPECTED_SEQ} if response_shape == "object"
                         else {seq - offset for seq in EXPECTED_SEQ} if offset is not None else set())
        for missing in sorted(expected_keys - {k for k, _ in entries}):
            issue("missing_response", json_path(response_path, missing), session_path=location,
                  response_key=str(missing))
        for response_key, response in entries:
            row_path = json_path(response_path, response_key)
            if response is None:
                issue("missing_response", row_path, session_path=location, response_key=str(response_key))
                continue
            if not isinstance(response, dict):
                issue("invalid_response", row_path, session_path=location, response_key=str(response_key),
                      value=response)
                continue
            for name in sorted(response.keys() - RESPONSE_FIELDS):
                issue("unknown_response_field", json_path(row_path, name), session_path=location,
                      response_key=str(response_key))
            result["raw_rows"].append({
                **{k: v for k, v in metadata.items() if k in SESSION_FIELDS},
                **{k: v for k, v in response.items() if k in RESPONSE_FIELDS},
                **source, "session_id": sid, "session_path": location, "response_key": str(response_key),
                "json_path": row_path, "session_fields_present": sorted(metadata),
                "response_fields_present": sorted(response), "raw_response": response,
            })
        result["sessions"].append({
            **source, "session_id": sid, "id_origin": origin, "outer_key": key, "json_path": location,
            "metadata": metadata, "payload_sha256": fingerprint(payload),
            "response_shape": response_shape, "array_offset": offset,
            "response_entries": len(entries), "raw_count": len(result["raw_rows"]) - row_start,
        })

    for segments, code, values in duplicates:
        location = "$"
        for segment in segments:
            location = json_path(location, segment)
        tail = segments[len(prefix):] if segments[:len(prefix)] == prefix else ()
        session_path, response_key = None, None
        if shape == "single":
            session_path, response_segments = "$", segments
        elif shape in {"sessions", "root"} and tail:
            session_path = json_path('$["sessions"]' if prefix else "$", tail[0])
            response_segments = tail[1:]
        else:
            response_segments = ()
        if len(response_segments) >= 2 and response_segments[0] == "responses":
            response_key = str(response_segments[1])
        issue(code, location, session_path=session_path, response_key=response_key, value=values)

    return finish()
