"""Validate published T4 artifacts without rebuilding their features."""

from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from ..data.ingest import fingerprint
from ..data.metadata import metadata_paths
from ..data.validate import CHILD_ID
from .build import CandidateQuestion, ChildProfile, PriorResponse, SessionContext
from .dataset import (SOURCE_KINDS, _digest, _require, feature_dataset_fingerprint,
                      read_artifacts, verify_current_metadata)
from .schema import FEATURE_GROUPS, QUESTION_TYPES, SCHEMA_VERSION, schema_document


FEATURE_FILES = ("features.jsonl", "feature_schema.json", "feature_report.json")
FEATURE_FIELDS = tuple(field for group in FEATURE_GROUPS.values() for field in group)


@dataclass(frozen=True)
class FeatureDataset:
    rows: tuple[dict, ...]
    provenance: dict
    raw_sha256: dict[str, str]
    summary: dict[str, int]


def response_key(row):
    return row["session_id"], row["seq_num"]


def _valid_feature(field, value):
    if value is None:
        return field.nullable
    if field.type == "int":
        return type(value) is int
    return type(value) is float and isfinite(value)


def _validate_row(row, identity):
    _require(row.get("source_kind") == identity["source_kind"], "T4 source kind mismatch or mixed sources")
    _require(row.get("bank_version") == identity["bank_version"], "T4 bank version mismatch or mixed versions")
    child = row.get("child_id")
    _require(isinstance(child, str) and CHILD_ID.fullmatch(child), "Invalid or missing T4 child_id")
    context = SessionContext(row.get("session_id"), child, row["bank_version"], 1, "R1")
    features = row.get("features")
    _require(isinstance(features, dict) and features.keys() == {field.name for field in FEATURE_FIELDS}
             and all(_valid_feature(field, features[field.name]) for field in FEATURE_FIELDS),
             "T4 feature record does not match feature schema")
    ChildProfile(context, features["age_month"])
    question = CandidateQuestion(context, row.get("question_id"), features["question_difficulty"],
                                 row.get("question_type"), features["n_options"], row.get("seq_num"))
    _require(features["seq_num"] == question.seq_num and type(row.get("is_anchor")) is bool
             and all(features[f"type_{name}"] == int(name == question.question_type) for name in QUESTION_TYPES),
             "T4 feature record identity or question metadata disagree")
    target, observation = row.get("target"), row.get("observation")
    _require(isinstance(target, dict) and target.keys() == {"is_correct"}
             and isinstance(observation, dict) and observation.keys() == {"response_time", "audio_replays"},
             "Invalid T4 target or observation structure")
    PriorResponse(question, target["is_correct"], observation["response_time"], observation["audio_replays"])


def _identity(report):
    identity = {key: report.get(key) for key in (
        "bank_version", "bank_fingerprint", "plans_fingerprint", "validation_policy_version",
        "metadata_mode", "source_kind",
    )}
    for key in ("bank_version", "validation_policy_version"):
        _require(isinstance(identity[key], str) and identity[key].strip(), f"Invalid T4 {key}")
    _require(identity["source_kind"] in SOURCE_KINDS, "Unknown T4 source kind")
    _require(identity["metadata_mode"] in ("current", "override"), "Invalid T4 metadata mode")
    _require(_digest(identity["bank_fingerprint"]), "Invalid T4 bank fingerprint")
    _require("plans_fingerprint" in report and (_digest(identity["plans_fingerprint"])
             or (identity["metadata_mode"] == "override" and identity["plans_fingerprint"] is None)),
             "Invalid or missing T4 plans fingerprint")
    return identity


def _check_count(report, key, expected):
    _require(type(report.get(key)) is int and report[key] == expected, f"T4 count mismatch for {key}")


def load_feature_dataset(
    input_dir: str | Path, *, current_metadata: tuple[Path, Path] | None = None,
) -> FeatureDataset:
    """Load validated T4 records in child, session and numeric sequence order."""
    artifacts, hashes = read_artifacts(Path(input_dir), FEATURE_FILES)
    rows, schema, report = (artifacts[name] for name in FEATURE_FILES)
    _require(bool(rows), "Empty T4 feature dataset")
    schema_hash = fingerprint(schema)
    _require(report.get("schema_version") == SCHEMA_VERSION and schema_hash == fingerprint(schema_document()),
             "Unrecognized or mismatched T4 feature schema")
    _require(report.get("schema_fingerprint") == schema_hash, "T4 feature schema fingerprint mismatch")
    identity = _identity(report)
    seen, sessions = set(), {}
    for row in rows:
        _validate_row(row, identity)
        key = response_key(row)
        _require(key not in seen, "Duplicate T4 response key")
        seen.add(key)
        context = (row["child_id"], row["features"]["age_month"])
        _require(sessions.setdefault(key[0], context) == context, "Inconsistent T4 session context")

    correct = sum(row["target"]["is_correct"] for row in rows)
    summary = {"child_count": len({child for child, _ in sessions.values()}), "session_count": len(sessions),
               "response_count": len(rows), "correct_count": correct, "incorrect_count": len(rows) - correct}
    formal_sessions = len(sessions) if identity["source_kind"] == "real" else 0
    for key, expected in (("session_count", len(sessions)), ("included_session_count", len(sessions)),
                          ("child_count", summary["child_count"]), ("response_count", len(rows)),
                          ("feature_row_count", len(rows)), ("formal_round1_eligible_sessions", formal_sessions)):
        _check_count(report, key, expected)
    labels = report.get("label_counts")
    _require(isinstance(labels, dict), "Invalid T4 label_counts")
    _check_count(labels, "correct", correct)
    _check_count(labels, "incorrect", summary["incorrect_count"])

    dataset_hash = feature_dataset_fingerprint(identity, schema, rows)
    _require(report.get("feature_dataset_fingerprint") == dataset_hash, "T4 feature dataset fingerprint mismatch")
    if identity["source_kind"] == "real":
        if current_metadata is None:
            try:
                current_metadata = metadata_paths()
            except (ValueError, OSError) as error:
                raise ValueError("Cannot establish trusted current bank and plans for real features") from error
        verify_current_metadata(identity["bank_version"], identity["bank_fingerprint"], identity["plans_fingerprint"],
                                identity["metadata_mode"], identity["validation_policy_version"], current_metadata)

    provenance = {**identity, "feature_schema_version": SCHEMA_VERSION, "feature_schema_fingerprint": schema_hash,
                  "feature_dataset_fingerprint": dataset_hash, "formal_round1_eligible_sessions": formal_sessions,
                  "formal_research_eligible": formal_sessions > 0}
    ordered = tuple(sorted(rows, key=lambda row: (row["child_id"], *response_key(row))))
    return FeatureDataset(ordered, provenance, hashes, summary)
