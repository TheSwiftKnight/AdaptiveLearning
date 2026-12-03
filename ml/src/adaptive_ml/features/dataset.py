"""Build a sequential feature dataset from reconciled T3 artifacts."""

from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
import re

from ..data.ingest import EXPECTED_SEQ, _read, fingerprint, read_config
from ..data.validate import ValidationPolicy, index_bank, index_plans
from .build import CandidateQuestion, ChildProfile, PriorResponse, SessionContext, build_one
from .schema import QUESTION_TYPES, SCHEMA_VERSION, dataset_feature_names, schema_document


SOURCE_KINDS = ("fixture", "synthetic", "real")
SESSION_STATUSES = ("valid", "rejected", "pending", "deduplicated")
CONTEXT_FIELDS = ("child_id", "bank_version", "round", "condition")
SHA256 = re.compile(r"[0-9a-f]{64}")


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _object(data, name):
    try:
        value, issues = _read(data)
    except (ValueError, RecursionError) as error:
        raise ValueError(f"Invalid JSON in {name}") from error
    _require(isinstance(value, dict) and not issues, f"Expected a JSON object with unique keys in {name}")
    return value


def read_artifacts(directory, names):
    """Read JSON objects or JSONL object rows and hash the original bytes."""
    artifacts, hashes = {}, {}
    for name in names:
        data = (directory / name).read_bytes()
        hashes[name] = sha256(data).hexdigest()
        if name.endswith(".jsonl"):
            artifacts[name] = [_object(line, f"{name}:{number}")
                               for number, line in enumerate(data.splitlines(), start=1)]
        else:
            artifacts[name] = _object(data, name)
    return artifacts, hashes


def _digest(value):
    return isinstance(value, str) and SHA256.fullmatch(value) is not None


def _source(record):
    source_file, digest = record["source_file"], record["source_sha256"]
    manifest = record.get("manifest_sha256")
    _require(isinstance(source_file, str) and bool(source_file) and _digest(digest)
             and (manifest is None or _digest(manifest)), "Invalid T3 input source provenance")
    return source_file, digest, manifest


def _count(record, key, expected):
    value = record.get(key)
    _require(type(value) is int and value == expected, f"T3 count mismatch for {key}")


def _check_artifact_record(record, source_kind, policy_version, sources):
    _require(record.get("source_kind") == source_kind, "T3 source kind mismatch or mixed sources")
    _require(record.get("policy_version") == policy_version, "T3 validation policy version mismatch")
    _require(_source(record) in sources, "T3 record source provenance is absent from quality_report.json")


def _check_eligibility(record, r1, formal):
    _require(record.get("eligible_round1") is r1 and record.get("eligible_formal_round1") is formal,
             "T3 Round 1 eligibility flags are inconsistent")


def _canonical_sessions(sessions, report, source_kind, sources):
    grouped = defaultdict(list)
    statuses, raw_counts = Counter(), Counter()
    canonical = {}
    eligible = set()
    exclusions = Counter()
    for session in sessions:
        _check_artifact_record(session, source_kind, report["policy_version"], sources)
        status = session["status"]
        _require(status in SESSION_STATUSES, "Unknown T3 session status")
        statuses[status] += 1
        raw_count = session["raw_count"]
        _require(type(raw_count) is int and raw_count >= 0, "Invalid T3 session raw_count")
        raw_counts[status] += raw_count
        metadata = session["metadata"]
        r1 = status == "valid" and type(metadata.get("round")) is int and (
            metadata["round"], metadata.get("condition")) == (1, "R1")
        _check_eligibility(session, r1, r1 and source_kind == "real")
        sid = session["session_id"]
        if isinstance(sid, str) and sid.strip():
            grouped[sid].append(session)
        else:
            _require(status == "rejected", "Non-rejected T3 session requires a session ID")
        if status == "valid" and r1:
            eligible.add(sid)
        else:
            exclusions["non_r1" if status == "valid" else status] += 1

    for sid, group in grouped.items():
        originals = [item for item in group if item["status"] != "deduplicated"]
        aliases = [item for item in group if item["status"] == "deduplicated"]
        if aliases:
            _require(len(originals) == 1 and _digest(originals[0].get("payload_sha256"))
                     and all(alias.get("payload_sha256") == originals[0]["payload_sha256"] for alias in aliases),
                     "T3 deduplicated alias does not match a unique canonical session")
        valid = [item for item in originals if item["status"] == "valid"]
        if valid:
            _require(len(originals) == 1, "Duplicate canonical T3 session ID")
            canonical[sid] = valid[0]

    _count(report["sessions"], "read", len(sessions))
    for status in SESSION_STATUSES:
        _count(report["sessions"], status, statuses[status])
    _count(report, "round1_eligible_sessions", len(eligible))
    _count(report, "formal_round1_eligible_sessions", len(eligible) if source_kind == "real" else 0)
    for status in ("valid", "pending", "deduplicated"):
        _count(report["responses"], status, raw_counts[status])
    _count(report["responses"], "read", sum(raw_counts.values()))
    rejected_counts = [report["responses"][name] for name in ("rejected", "quarantined_with_session")]
    _require(all(type(count) is int and count >= 0 for count in rejected_counts)
             and sum(rejected_counts) == raw_counts["rejected"], "T3 rejected response count mismatch")
    return canonical, eligible, exclusions


def _prepare_responses(cleaned, sessions, eligible, report, source_kind, sources):
    responses = defaultdict(dict)
    counts = Counter()
    bank_counts = defaultdict(Counter)
    round_counts = defaultdict(Counter)
    for row in cleaned:
        _check_artifact_record(row, source_kind, report["policy_version"], sources)
        sid = row["session_id"]
        session = sessions.get(sid)
        _require(session is not None and row.get("status") == "valid", "Cleaned row has no valid canonical session")
        metadata = session["metadata"]
        _require(row.get("session_path") == session["json_path"] and _source(row) == _source(session),
                 "Cleaned row provenance differs from its canonical session")
        _require(all(type(row[field]) is type(metadata[field]) and row[field] == metadata[field]
                     for field in (*CONTEXT_FIELDS, "age_month")), "Cleaned row context differs from its canonical session")
        _require(row["bank_version"] in report["bank_fingerprints"], "Cleaned row bank version is absent from the T3 report")
        _check_eligibility(row, sid in eligible, sid in eligible and source_kind == "real")
        seq = row["seq_num"]
        _require(type(seq) is int and seq in EXPECTED_SEQ, "Invalid cleaned response seq_num")
        _require(seq not in responses[sid], "Duplicate cleaned response key")
        responses[sid][seq] = row
        _require(type(row.get("is_correct")) is bool, "Cleaned is_correct must be boolean")
        label = "correct" if row["is_correct"] else "incorrect"
        counts[label] += 1
        bank_counts[row["bank_version"]][label] += 1
        round_counts[f"{row['round']}/{row['condition']}"][label] += 1

    for sid, session in sessions.items():
        _require(session["raw_count"] == len(EXPECTED_SEQ) and responses[sid].keys() == EXPECTED_SEQ,
                 "Incomplete canonical session: expected exactly ten responses with seq_num 1–10")
    _count(report["responses"], "valid", len(cleaned))
    for label in ("correct", "incorrect"):
        _count(report["responses"], label, counts[label])
    for dimension, actual in (("bank_version", bank_counts), ("round_condition", round_counts)):
        reported = report["breakdowns"][dimension]
        for group in reported.keys() | actual.keys():
            reported_group = reported.get(group, {})
            for label in ("correct", "incorrect"):
                _count({label: reported_group.get(label, 0)}, label, actual[group][label])
            _count({"valid": reported_group.get("valid", 0)}, "valid", sum(actual[group].values()))
    return responses


def _metadata_identity(report, versions, source_kind, current_metadata):
    _require(len(versions) == 1, "Eligible sessions must contain a single bank version")
    version = next(iter(versions))
    banks, plans = report["bank_fingerprints"], report["plan_fingerprints"]
    _require(isinstance(version, str) and version.strip() and version in banks
             and all(_digest(value) for value in banks.values()),
             "Missing or invalid T3 bank fingerprint for the eligible version")
    _require(report["plan_versions"] == sorted(plans) and plans.keys() <= banks.keys()
             and all(_digest(value) for value in plans.values()), "Inconsistent T3 plans fingerprints")
    mode = report.get("metadata_mode")
    _require(mode in ("current", "override"), "T3 metadata_mode must be current or override")
    if mode == "current":
        _require(banks.keys() == plans.keys() == {version}, "Current T3 metadata requires one matching bank and plans")
    if source_kind == "real":
        bank, plans_document = verify_current_metadata(
            version, banks[version], plans.get(version), mode, report["policy_version"], current_metadata
        )
        index_plans(plans_document, index_bank(bank))
    return {"bank_version": version, "bank_fingerprint": banks[version], "plans_fingerprint": plans.get(version),
            "validation_policy_version": report["policy_version"], "metadata_mode": mode, "source_kind": source_kind}


def verify_current_metadata(version, bank_hash, plans_hash, mode, policy_version, current_metadata):
    """Verify a real dataset against trusted current bank and plan documents."""
    _require(mode == "current" and policy_version == ValidationPolicy().version,
             "Formal real features require the current T3 metadata mode and validation policy")
    _require(current_metadata is not None, "Cannot establish trusted current bank and plans for real features")
    bank, plans = (read_config(path)[0] for path in current_metadata)
    _require(bank.get("bank_version") == plans.get("bank_version") == version,
             "Stale real artifact: bank or plans version differs from current metadata")
    _require(fingerprint(bank) == bank_hash, "Stale real artifact: bank fingerprint differs")
    _require(fingerprint(plans) == plans_hash, "Stale real artifact: plans fingerprint differs")
    return bank, plans


def feature_dataset_fingerprint(identity, schema, rows):
    """Hash rows in T4's canonical session and numeric sequence order."""
    ordered = sorted(rows, key=lambda row: (row["session_id"], row["seq_num"]))
    return fingerprint({"identity": identity, "schema": schema, "rows": ordered})


def _records(sessions, responses, eligible, source_kind):
    question_metadata = {}
    for sid in sorted(eligible):
        metadata = sessions[sid]["metadata"]
        context = SessionContext(sid, **{field: metadata[field] for field in CONTEXT_FIELDS})
        profile = ChildProfile(context, metadata["age_month"])
        history = []
        for seq, row in sorted(responses[sid].items()):
            bank = row.get("bank_metadata")
            values = (row["question_id"], row["question_difficulty"], row["question_type"], row["n_options"])
            anchor = row.get("is_anchor")
            if bank is not None:
                verified = tuple(bank[key] for key in ("item_id", "level", "question_type", "n_options"))
                _require(all(type(left) is type(right) and left == right for left, right in zip(values, verified)),
                         "Cleaned question metadata disagrees with validated bank_metadata")
                values, anchor = verified, bank["is_anchor"]
                _require("is_anchor" not in row or row["is_anchor"] is anchor, "Conflicting is_anchor metadata")
            candidate = CandidateQuestion(context, *values, seq)
            _require(type(anchor) is bool, "Validated question metadata must include boolean is_anchor")
            item_signature = (*values[1:], anchor)
            _require(question_metadata.setdefault(candidate.question_id, item_signature) == item_signature,
                     "Inconsistent metadata for the same question in the validated bank")
            features = build_one(profile, history, candidate)
            response = PriorResponse(candidate, row["is_correct"], row["response_time"], row["audio_replays"])
            yield {
                "session_id": sid, "seq_num": seq, "child_id": context.child_id,
                "question_id": candidate.question_id, "source_kind": source_kind, "bank_version": context.bank_version,
                "question_type": candidate.question_type, "is_anchor": anchor, "features": features,
                "target": {"is_correct": response.is_correct},
                "observation": {"response_time": response.response_time, "audio_replays": response.audio_replays},
            }
            history.append(response)


def build_dataset(
    input_dir: str | Path,
    source_kind: str,
    *,
    current_metadata: tuple[Path, Path] | None = None,
) -> dict:
    """Return feature rows, schema, and aggregate report. Real runs require trusted bank/plans paths."""
    _require(source_kind in SOURCE_KINDS, "source_kind must be fixture, synthetic, or real")
    artifacts, hashes = read_artifacts(Path(input_dir), ("cleaned.jsonl", "sessions.jsonl", "quality_report.json"))
    cleaned, all_sessions, report = (artifacts[name] for name in hashes)
    _require(report.get("source_kinds") == [source_kind], "T3 source kind mismatch or mixed sources")
    ValidationPolicy(report["policy_version"], report["long_rt_seconds"])
    input_sources = report["input_sources"]
    _count(report["inputs"], "read", len(input_sources))
    _require(all(source.get("source_kind") == source_kind for source in input_sources),
             "T3 input source kind mismatch or mixed sources")
    sources = {_source(source) for source in input_sources}
    sessions, eligible, exclusions = _canonical_sessions(all_sessions, report, source_kind, sources)
    responses = _prepare_responses(cleaned, sessions, eligible, report, source_kind, sources)
    _require(bool(eligible), "No eligible Round 1 sessions in T3 artifacts")
    versions = {sessions[sid]["metadata"]["bank_version"] for sid in eligible}
    identity = _metadata_identity(report, versions, source_kind, current_metadata)
    rows = list(_records(sessions, responses, eligible, source_kind))
    schema = schema_document()
    label_counts = Counter(row["target"]["is_correct"] for row in rows)
    feature_report = {
        **identity, "schema_version": SCHEMA_VERSION,
        "input_artifacts": list(hashes), "input_artifact_sha256": hashes,
        "t3_input_sources": [{key: source[key] for key in ("source_kind", "source_sha256", "manifest_sha256")
                              if key in source} for source in input_sources],
        "schema_fingerprint": fingerprint(schema),
        "feature_dataset_fingerprint": feature_dataset_fingerprint(identity, schema, rows),
        "session_count": len(eligible), "child_count": len({row["child_id"] for row in rows}),
        "response_count": len(rows), "feature_row_count": len(rows),
        "included_session_count": len(eligible), "excluded_session_count": sum(exclusions.values()),
        "exclusion_reasons": dict(exclusions),
        "formal_round1_eligible_sessions": len(eligible) if source_kind == "real" else 0,
        "label_counts": {"correct": label_counts[True], "incorrect": label_counts[False]},
        "missing_feature_counts": {name: sum(row["features"][name] is None for row in rows)
                                   for name in dataset_feature_names()},
        "history_count_distribution": dict(Counter(str(row["features"]["history_count"]) for row in rows)),
        "question_difficulty_distribution": dict(Counter(str(row["features"]["question_difficulty"]) for row in rows)),
        "question_type_distribution": {name: sum(row["question_type"] == name for row in rows)
                                       for name in QUESTION_TYPES},
        "feature_sets": schema["feature_sets"],
        "feature_set_dimensions": {name: definition["feature_count"] for name, definition in schema["feature_sets"].items()},
    }
    return {"features": rows, "feature_schema": schema, "feature_report": feature_report}
