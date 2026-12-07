"""Validate complete sessions against their versioned question banks."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from math import isfinite
import re

from .ingest import B_FIELDS, EXPECTED_SEQ, fingerprint, json_path, read_config


CHILD_ID = re.compile(r"[A-Z2-9]{6}")
NONBLOCKING_INGEST = {"unknown_session_field", "unknown_response_field",
                      "unknown_root_field", "invalid_children", "empty_sessions"}
RESPONSE_REQUIRED = (
    "seq_num", "question_id", "question_difficulty", "question_type", "n_options",
    "selected_option", "selected_option_id", "is_correct", "response_time",
    "audio_replays", "presented_at",
)
SESSION_REQUIRED = (
    "child_id", "age_month", "round", "condition", "started_at", "ended_at",
    "bank_version", "app_version", "device",
)
FORMAL_TYPES_V1 = frozenset({"color", "shape", "size", "hybrid"})
FORMAL_TYPES_V2 = FORMAL_TYPES_V1 | {"knowledge", "logic"}


@dataclass(frozen=True)
class ValidationPolicy:
    version: str = "m1-v2"
    long_rt_seconds: float = 60.0

    def __post_init__(self):
        if self.version not in ("m1-v1", "m1-v2"):
            raise ValueError(f"Unknown validation policy {self.version!r}")
        if not _finite(self.long_rt_seconds) or self.long_rt_seconds <= 0:
            raise ValueError("long_rt_seconds must be finite and positive")

    @property
    def formal_types(self):
        return FORMAL_TYPES_V1 if self.version == "m1-v1" else FORMAL_TYPES_V2


def _finite(value):
    if type(value) is int:
        # Check that JSON integers can also be represented in a numeric feature.
        return -(10**308) < value < 10**308
    return type(value) is float and isfinite(value)


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _epoch(value):
    return type(value) is int and 0 <= value <= 2**53 - 1


def index_bank(bank, policy=None):
    """Index one snapshot and fail on ambiguous item or option identifiers."""
    policy = policy or ValidationPolicy()
    if not _text(bank.get("bank_version")) or not isinstance(bank.get("items"), list) or not bank["items"]:
        raise ValueError("Question bank requires a bank_version and nonempty items array")
    items = {}
    for item in bank["items"]:
        if not isinstance(item, dict):
            raise ValueError("Invalid question bank item")
        key = item.get("item_id")
        if not _text(key) or key in items:
            raise ValueError(f"Invalid or duplicate bank item ID {key!r}")
        options = item.get("options")
        if not isinstance(options, list) or not options or not all(
            isinstance(option, dict) and _text(option.get("option_id")) for option in options
        ):
            raise ValueError(f"Invalid options for {key}")
        ids = {option["option_id"] for option in options}
        if (len(ids) != len(options) or type(item.get("n_options")) is not int
                or len(options) != item["n_options"] or not _text(item.get("correct_option_id"))
                or item["correct_option_id"] not in ids):
            raise ValueError(f"Ambiguous option or answer key for {key}")
        level = item.get("level")
        qtype = item.get("question_type")
        practice = level == 0 and qtype == "practice" and len(options) == 1
        formal = (_text(qtype) and qtype in policy.formal_types
                  and level in range(1, 7) and len(options) in (3, 6, 9))
        if type(level) is not int or not (practice or formal) or type(item.get("is_anchor")) is not bool:
            raise ValueError(f"Invalid metadata for bank item {key}")
        items[key] = item
    return items


def index_plans(plans, items):
    sequences = plans.get("round1")
    if not isinstance(sequences, list) or not sequences:
        raise ValueError("Round 1 plans must contain a nonempty round1 list")
    for sequence in sequences:
        if (not isinstance(sequence, list) or len(sequence) != 10
                or not all(_text(key) and key in items for key in sequence)
                or len(set(sequence)) != 10
                or {items[key]["level"] for key in sequence} != {1, 2, 3, 4, 5}):
            raise ValueError("Invalid Round 1 plan for the supplied bank")
    return {tuple(sequence) for sequence in sequences}


def load_banks(paths):
    banks = {}
    for path in paths:
        bank, _ = read_config(path)
        version = bank.get("bank_version")
        if not _text(version) or version in banks:
            raise ValueError(f"Missing or duplicate bank version in {path}")
        banks[version] = bank
    return banks


def validate(raw, banks, policy=None, *, plans=()):
    """Use one ingestion result or an iterable of same-source-kind results."""
    policy = policy or ValidationPolicy()
    batches = [raw] if isinstance(raw, dict) else list(raw)
    if len({batch["summary"]["source"]["source_kind"] for batch in batches}) > 1:
        raise ValueError("Validate fixture, synthetic, and real inputs separately")
    bank_items = {}
    for version, bank in banks.items():
        if version != bank.get("bank_version"):
            raise ValueError(f"Bank registry key differs from snapshot version {version}")
        bank_items[version] = index_bank(bank, policy)
    plans_by_version = {}
    plan_fingerprints = {}
    for plan in plans:
        version = plan.get("bank_version")
        if not _text(version) or version not in bank_items or version in plans_by_version:
            raise ValueError("Plans require a unique matching bank version")
        plans_by_version[version] = index_plans(plan, bank_items[version])
        plan_fingerprints[version] = fingerprint(plan)

    issues, cases = [], []
    by_id, by_child = defaultdict(list), defaultdict(list)

    def emit(provenance, code, severity, *, case=None, row=None, field=None,
             value=None, location=None, disposition=None):
        issue = {
            **{key: provenance.get(key) for key in ("source_kind", "source_file", "source_sha256", "session_id")},
            "session_path": case["session"]["json_path"] if case else provenance.get("session_path"),
            "response_key": row["response_key"] if row else provenance.get("response_key"),
            "json_path": location or provenance.get("json_path", "$"),
            "field": field, "code": code, "severity": severity,
            "disposition": disposition or {"error": "quarantine", "pending": "review",
                                           "warning": "retain", "structural": "keep_missing"}[severity],
            "raw_value": value, "policy_version": policy.version,
        }
        issues.append(issue)
        if case is not None:
            case["issues"].append(issue)
            if severity == "error" and issue["response_key"] is not None:
                case["direct_errors"].add(issue["response_key"])

    for batch in batches:
        summary = batch["summary"]
        rows_by_path = defaultdict(list)
        for row in batch["raw_rows"]:
            rows_by_path[row["session_path"]].append(row)
        local = {}
        for session in batch["sessions"]:
            path = session["json_path"]
            case = {"session": session, "rows": rows_by_path[path], "issues": [],
                    "direct_errors": set(), "enriched": {}, "alias": False}
            local[path] = case
            cases.append(case)
            if _text(session["session_id"]):
                by_id[session["session_id"]].append(case)

        for diagnostic in summary["issues"]:
            location = diagnostic["json_path"]
            code = diagnostic["code"]
            severity = "warning" if code in NONBLOCKING_INGEST else "error"
            case = local.get(diagnostic["session_path"])
            if case is not None:
                emit({**diagnostic, "session_id": case["session"]["session_id"]}, code, severity,
                     case=case, value=diagnostic["raw_value"])
            else:
                # Ambiguous participant records never affect response order or identity.
                children_duplicate = (summary.get("input_format") == "root"
                                      and code == "duplicate_json_key" and location.startswith('$["children"]'))
                emit(diagnostic, code, "warning" if children_duplicate else severity,
                     value=diagnostic["raw_value"])
                if code == "duplicate_json_key" and not children_duplicate:
                    for affected in local.values():
                        emit(affected["session"], code, "error", case=affected, location=location)

        children = summary.get("children")
        children_usable = isinstance(children, dict) and not any(
            issue["code"] == "duplicate_json_key" and issue["json_path"].startswith('$["children"]')
            for issue in summary["issues"]
        )
        if not children_usable:
            emit(summary["source"], "children_check_unavailable", "warning")
        else:
            for child_key, child in children.items():
                if not CHILD_ID.fullmatch(child_key) or not isinstance(child, dict) or not _epoch(child.get("created_at")):
                    emit(summary["source"], "invalid_child_node", "warning",
                         location=json_path('$["children"]', child_key), value=child)

        for case in local.values():
            session = case["session"]
            child_id = session["metadata"].get("child_id")
            if _text(child_id) and CHILD_ID.fullmatch(child_id):
                version = session["metadata"].get("bank_version")
                if policy.version == "m1-v1" or (_text(version) and version in bank_items):
                    by_child[child_id].append(case)
                if children_usable and child_id not in children:
                    emit(session, "missing_child_node", "warning", case=case)

    for duplicates in by_id.values():
        if len(duplicates) < 2:
            continue
        payloads = {case["session"]["payload_sha256"] for case in duplicates}
        ambiguous = any(i["code"] in {"duplicate_json_key", "session_id_conflict"}
                        for case in duplicates for i in case["issues"])
        if len(payloads) > 1 or ambiguous:
            for case in duplicates:
                emit(case["session"], "conflicting_session_id", "error", case=case)
        else:
            for case in duplicates[1:]:
                case["alias"] = True
                emit(case["session"], "duplicate_session", "warning", case=case,
                     disposition="deduplicated", value={
                         key: duplicates[0]["session"][key]
                         for key in ("source_file", "source_sha256", "json_path")
                     })

    for case in cases:
        if not case["alias"]:
            _check_session(case, emit, bank_items, plans_by_version, policy)

    for child_cases in by_child.values():
        active = [case for case in child_cases if not case["alias"]]
        ages = {case["session"]["metadata"]["age_month"] for case in active
                if type(case["session"]["metadata"].get("age_month")) is int}
        r1 = [case for case in active if _is_r1(case["session"]["metadata"])]
        if len(ages) > 1:
            for case in active:
                emit(case["session"], "child_age_conflict", "pending", case=case)
        if len(r1) > 1:
            for case in r1:
                emit(case["session"], "multiple_round1_sessions", "pending", case=case)

    return _results(cases, issues, batches, banks, plan_fingerprints, policy)


def _is_r1(session):
    return type(session.get("round")) is int and session["round"] == 1 and session.get("condition") == "R1"


def _check_session(case, emit, banks, plans, policy):
    session = case["session"]
    meta = session["metadata"]
    rows = case["rows"]

    def record(code, severity="error", field=None, row=None):
        value = (row["raw_response"] if row else meta).get(field)
        emit(row or session, code, severity, case=case, row=row, field=field, value=value)

    checks = {
        "child_id": lambda x: _text(x) and CHILD_ID.fullmatch(x),
        "age_month": lambda x: type(x) is int and 24 <= x <= 96,
        "round": lambda x: type(x) is int and x in (1, 2),
        "condition": lambda x: x in ("R1", "A", "B"),
        "started_at": _epoch, "ended_at": _epoch, "bank_version": _text,
        "app_version": _text, "device": _text,
    }
    for field in SESSION_REQUIRED:
        if not checks[field](meta.get(field)):
            record("missing_session_field" if meta.get(field) is None else "invalid_session_field", field=field)
    round_number, condition = meta.get("round"), meta.get("condition")
    if (round_number, condition) not in ((1, "R1"), (2, "A"), (2, "B")):
        record("round_condition_mismatch")
    age = meta.get("age_month")
    if type(age) is int and 24 <= age <= 96 and not 36 <= age <= 71:
        record("age_outside_ui_range", "warning", "age_month")
    _check_optional(meta, "order_in_round2", round_number == 2,
                    lambda x: type(x) is int and x in (1, 2), record)
    _check_optional(meta, "model_version", condition == "B", _text, record)
    uploaded = meta.get("uploaded_at")
    if uploaded is None:
        fixture_draft = session["source_kind"] == "fixture" and session["outer_key"] is None
        record("fixture_upload_missing" if fixture_draft else "missing_uploaded_at",
               "structural" if fixture_draft else "warning", "uploaded_at")
    elif not _epoch(uploaded):
        record("invalid_uploaded_at", field="uploaded_at")
    started, ended = meta.get("started_at"), meta.get("ended_at")
    if _epoch(started) and _epoch(ended) and ended < started:
        record("session_time_reversed", "pending", "ended_at")

    version = meta.get("bank_version")
    items = banks.get(version) if _text(version) else None
    if items is None and _text(version):
        record("unknown_bank_version", field="bank_version")
    seq_counts = Counter(row.get("seq_num") for row in rows if type(row.get("seq_num")) is int)
    if set(seq_counts) != EXPECTED_SEQ or len(rows) != len(EXPECTED_SEQ):
        record("incomplete_session")
    if any(count > 1 for count in seq_counts.values()):
        record("duplicate_seq_num")
    for row in rows:
        seq = row.get("seq_num")
        if type(seq) is int and seq_counts[seq] > 1:
            record("duplicate_seq_num", field="seq_num", row=row)
        case["enriched"][row["response_key"]] = _check_response(row, session, items, record, policy)

    ordered = sorted((row for row in rows if type(row.get("seq_num")) is int),
                     key=lambda row: row["seq_num"])
    previous = None
    for row in ordered:
        presented = row.get("presented_at")
        if _epoch(presented):
            if (_epoch(started) and _epoch(ended) and not started <= presented <= ended
                    or previous is not None and presented <= previous):
                record("presented_at_out_of_order", "pending", "presented_at", row)
            previous = presented
    ids = [row.get("question_id") for row in ordered if _text(row.get("question_id"))]
    if len(ids) != len(set(ids)):
        record("duplicate_question_id", "pending")
    if len(rows) == 10 and all(row.get("is_correct") is False for row in rows):
        record("all_incorrect", "warning")
    if _is_r1(meta) and len(case["enriched"]) == 10 and all(case["enriched"].values()):
        if _text(version) and version in plans and tuple(ids) not in plans[version]:
            record("round1_plan_mismatch", "warning")
        levels = {item["level"] for item in case["enriched"].values()}
        if not {1, 2, 3, 4, 5} <= levels:
            record("round1_level_coverage", "warning")


def _check_optional(values, field, required, predicate, record, row=None):
    value = values.get(field)
    if value is None:
        record("missing_required_field" if required else "structural_missing",
               "error" if required else "structural", field, row)
    elif not required:
        record("unexpected_conditional_field", "error", field, row)
    elif not predicate(value):
        record("invalid_conditional_field", "error", field, row)


def _check_response(row, session, items, record, policy):
    response = row["raw_response"]
    response_types = policy.formal_types | {"practice"}
    checks = {
        "seq_num": lambda x: type(x) is int and x in EXPECTED_SEQ,
        "question_id": _text,
        "question_difficulty": lambda x: type(x) is int and x in range(7),
        "question_type": lambda x: _text(x) and x in response_types,
        "n_options": lambda x: type(x) is int and x in (1, 3, 6, 9),
        "selected_option": lambda x: type(x) is int and x >= 0,
        "selected_option_id": _text, "is_correct": lambda x: type(x) is bool,
        "response_time": lambda x: _finite(x) and x >= 0,
        "audio_replays": lambda x: type(x) is int and x >= 0,
        "presented_at": _epoch,
    }
    for field in RESPONSE_REQUIRED:
        if not checks[field](response.get(field)):
            code = "missing_response_field" if response.get(field) is None else "invalid_response_field"
            if field == "response_time" and response.get(field) is not None:
                code = "invalid_response_time"
            record(code, field=field, row=row)

    b_limits = {
        "theta_before": lambda x: -8 <= x <= 8,
        "theta_after": lambda x: -8 <= x <= 8,
        "se_before": lambda x: x >= 0,
        "se_after": lambda x: x >= 0,
        "p_predicted": lambda x: 0 <= x <= 1,
    }
    for field in B_FIELDS:
        _check_optional(response, field, session["metadata"].get("condition") == "B",
                        lambda x: _finite(x) and b_limits[field](x), record, row)

    seq = response.get("seq_num")
    if checks["seq_num"](seq):
        offset = session["array_offset"]
        expected_key = str(seq if offset is None else seq - offset)
        if row["response_key"] != expected_key:
            record("response_key_mismatch", field="seq_num", row=row)
    rt = response.get("response_time")
    if _finite(rt) and rt > policy.long_rt_seconds:
        record("long_response_time", "warning", "response_time", row)

    question = response.get("question_id")
    if items is None or not _text(question):
        return None
    item = items.get(question)
    if item is None:
        record("unknown_question_id", field="question_id", row=row)
        return None
    if item["level"] == 0:
        record("practice_response", field="question_id", row=row)
    predicted = response.get("p_predicted")
    if (session["metadata"].get("condition") == "B" and _finite(predicted)
            and 0 <= predicted < 1 / item["n_options"]):
        record("prediction_below_guessing_floor", field="p_predicted", row=row)
    for name, bank_name in (("question_difficulty", "level"), ("question_type", "question_type"),
                            ("n_options", "n_options")):
        if checks[name](response.get(name)) and response[name] != item[bank_name]:
            record("question_metadata_mismatch", field=name, row=row)
    selected = response.get("selected_option")
    if type(selected) is int:
        if not 0 <= selected < item["n_options"]:
            record("selected_option_out_of_range", field="selected_option", row=row)
        else:
            option_id = item["options"][selected]["option_id"]
            if response.get("selected_option_id") != option_id:
                record("selected_option_id_mismatch", field="selected_option_id", row=row)
            if type(response.get("is_correct")) is bool and response["is_correct"] != (option_id == item["correct_option_id"]):
                record("correctness_mismatch", field="is_correct", row=row)
    return {key: item[key] for key in ("item_id", "level", "question_type", "n_options", "is_anchor")}


def _results(cases, issues, batches, banks, plan_fingerprints, policy):
    session_index, cleaned, rejects = [], [], []
    session_counts, response_counts = Counter(), Counter()
    children = defaultdict(set)
    breakdowns = {name: defaultdict(Counter) for name in (
        "bank_version", "question_difficulty", "seq_num", "question_id",
        "question_type", "is_anchor", "round_condition", "age_month",
    )}
    for case in cases:
        session = case["session"]
        codes = sorted({issue["code"] for issue in case["issues"] if issue["severity"] in {"error", "pending"}})
        severities = {i["severity"] for i in case["issues"]}
        status = ("deduplicated" if case["alias"] else "rejected" if "error" in severities else
                  "pending" if "pending" in severities else "valid")
        session_counts[status] += 1
        child = session["metadata"].get("child_id")
        if _text(child) and CHILD_ID.fullmatch(child):
            children[status].add(child)
            children["read"].add(child)
        r1 = _is_r1(session["metadata"])
        eligible = status == "valid" and r1
        session_index.append({**session, "status": status, "eligible_round1": eligible,
                              "eligible_formal_round1": eligible and session["source_kind"] == "real",
                              "reason_codes": codes, "policy_version": policy.version})
        ordered = sorted(case["rows"], key=lambda row: (
            row["seq_num"] if type(row.get("seq_num")) is int else 11, row["response_key"]
        ))
        for row in ordered:
            key = row["response_key"]
            item = case["enriched"].get(key)
            row_status = status
            if status == "rejected" and key not in case["direct_errors"]:
                row_status = "quarantined_with_session"
            response_counts[row_status] += 1
            classified = {
                **row, "policy_version": policy.version, "status": row_status,
                "eligible_round1": eligible,
                "eligible_formal_round1": eligible and session["source_kind"] == "real",
                "bank_metadata": item, "reason_codes": codes,
            }
            if status == "valid":
                classified["time_stamp"] = row["started_at"]
                for field in ("order_in_round2", "model_version", "uploaded_at", *B_FIELDS):
                    classified.setdefault(field, None)
                cleaned.append(classified)
            else:
                rejects.append(classified)
            dimensions = {
                **{name: row.get(name) for name in ("bank_version", "question_difficulty", "seq_num",
                                                   "question_id", "question_type", "age_month")},
                "is_anchor": item.get("is_anchor") if item else None,
                "round_condition": f"{row['round']}/{row['condition']}"
                if type(row.get("round")) is int and _text(row.get("condition")) else None,
            }
            for name, value in dimensions.items():
                # Only bounded structural groupings are used for invalid typed values.
                group = str(value) if type(value) in (str, int, bool) else "<missing_or_invalid>"
                counts = breakdowns[name][group]
                counts["read"] += 1
                counts[row_status] += 1
                if status == "valid":
                    counts["correct" if row["is_correct"] else "incorrect"] += 1
                for field in (*RESPONSE_REQUIRED, *SESSION_REQUIRED,
                              "order_in_round2", "model_version", "uploaded_at", *B_FIELDS):
                    if row.get(field) is None:
                        counts[f"missing_{field}"] += 1
    warnings = [i for i in issues if i["severity"] in {"warning", "pending"}]
    structural = [i for i in issues if i["severity"] == "structural"]
    report = {
        "policy_version": policy.version, "long_rt_seconds": policy.long_rt_seconds,
        "source_kinds": sorted({b["summary"]["source"]["source_kind"] for b in batches}),
        "bank_fingerprints": {version: fingerprint(bank) for version, bank in banks.items()},
        "plan_versions": sorted(plan_fingerprints),
        "plan_fingerprints": plan_fingerprints,
        "input_sources": [b["summary"]["source"] for b in batches],
        "inputs": {"read": len(batches), "failed": sum(b["summary"]["input_failed"] for b in batches)},
        "sessions": {"read": len(cases), **{key: session_counts[key] for key in
                                           ("valid", "rejected", "pending", "deduplicated")}},
        "children": {key: len(children[key]) for key in ("read", "valid", "rejected", "pending", "deduplicated")},
        "responses": {
            "read": len(cleaned) + len(rejects),
            **{key: response_counts[key] for key in
               ("valid", "rejected", "quarantined_with_session", "pending", "deduplicated")},
            "missing": sum(i["code"] == "missing_response" for i in issues),
            "unreadable": sum(i["code"] == "invalid_response" for i in issues),
            "correct": sum(row["is_correct"] for row in cleaned),
            "incorrect": sum(not row["is_correct"] for row in cleaned),
        },
        "round1_eligible_sessions": sum(s["eligible_round1"] for s in session_index),
        "formal_round1_eligible_sessions": sum(s["eligible_formal_round1"] for s in session_index),
        "issue_counts": dict(Counter(i["code"] for i in issues)),
        "warning_records": len(warnings),
        "structural_missing": dict(Counter(i["field"] for i in structural)),
        "breakdowns": {
            name: {group: {**counts, "missing_rates": {
                field.removeprefix("missing_"): count / counts["read"]
                for field, count in counts.items() if field.startswith("missing_")
            }} for group, counts in groups.items()} for name, groups in breakdowns.items()
        },
    }
    return {"cleaned": cleaned, "rejects": rejects, "warnings": warnings, "issues": issues,
            "structural_missing": structural, "sessions": session_index, "quality_report": report}
