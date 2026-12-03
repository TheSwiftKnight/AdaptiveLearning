from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import shutil
import tomllib

import pytest
import sklearn
from sklearn.model_selection import GroupKFold

from adaptive_ml import cli
from adaptive_ml.data.ingest import canonical, fingerprint
from adaptive_ml.data.split import build_splits, load_splits
from adaptive_ml.features.artifacts import FEATURE_FILES, load_feature_dataset, response_key
from conftest import CURRENT_BANK, CURRENT_PLANS, ROOT


def _run(command, path, **options):
    argv = [command, "--out", str(path)]
    for key, value in options.items():
        argv.extend((f"--{key.replace('_', '-')}", str(value)))
    assert cli.main(argv) == 0
    return path


def _write_json(path, value):
    path.write_bytes(canonical(value) + b"\n")


def _read_jsonl(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def _write_jsonl(path, rows, newline=b"\n"):
    path.write_bytes(b"".join(canonical(row) + newline for row in rows))


def _pipeline(tmp, children=7, source_kind="synthetic", *, all_correct=False):
    generated = _run("generate", tmp / "generated", children=children, seed=42) / "round1.json"
    if source_kind != "synthetic":
        # The generated sidecar identifies its source as synthetic. Use a separate mock export.
        generated = shutil.copyfile(generated, tmp / "mock-export.json")
    extras = {}
    if all_correct:
        # Exercise a historical override without plan matching or level coverage.
        bank = json.loads(CURRENT_BANK.read_bytes())
        bank["bank_version"] = "split-test-bank"
        for question in bank["items"]:
            if question["level"]:
                question["level"] = 1
        extras["bank"] = tmp / "bank.json"
        _write_json(extras["bank"], bank)
        document = json.loads(generated.read_bytes())
        items = {question["item_id"]: question for question in bank["items"]}
        for session in document["sessions"].values():
            session["bank_version"] = bank["bank_version"]
            for row in session["responses"].values():
                question = items[row["question_id"]]
                correct_id = question["correct_option_id"]
                row["selected_option"] = next(index for index, option in enumerate(question["options"])
                                              if option["option_id"] == correct_id)
                row.update(is_correct=True, selected_option_id=correct_id, question_difficulty=1)
        generated = tmp / "all-correct.json"
        _write_json(generated, document)
    raw = _run("ingest", tmp / "raw", input=generated, source_kind=source_kind)
    if all_correct:
        clean = tmp / "clean"
        assert cli.main(["validate", "--input", str(raw), "--out", str(clean), "--bank", str(extras["bank"]),
                         "--no-plans"]) == 0
    else:
        clean = _run("validate", tmp / "clean", input=raw)
    return _run("features", tmp / "features", input=clean, source_kind=source_kind)


@pytest.fixture(scope="module")
def originals(tmp_path_factory):
    return _pipeline(tmp_path_factory.mktemp("t4"))


@pytest.fixture
def features(originals, tmp_path):
    return shutil.copytree(originals, tmp_path / "features")


@pytest.fixture(scope="module")
def real_features(tmp_path_factory):
    # Synthetic content exercises the formal-source guard without research data.
    return _pipeline(tmp_path_factory.mktemp("mock-real"), source_kind="real")


def _rewrite_valid_derivative(features, rows):
    """Write a changed, valid T4-shaped dataset and its independently computed identity."""
    report_path = features / "feature_report.json"
    report = json.loads(report_path.read_bytes())
    schema = json.loads((features / "feature_schema.json").read_bytes())
    identity = {key: report[key] for key in ("bank_version", "bank_fingerprint", "plans_fingerprint",
                                            "validation_policy_version", "metadata_mode", "source_kind")}
    sessions = len({row["session_id"] for row in rows})
    labels = Counter(row["target"]["is_correct"] for row in rows)
    report.update(session_count=sessions, included_session_count=sessions, response_count=len(rows),
                  child_count=len({row["child_id"] for row in rows}), feature_row_count=len(rows),
                  label_counts={"correct": labels[True], "incorrect": labels[False]},
                  feature_dataset_fingerprint=fingerprint({"identity": identity, "schema": schema,
                                                            "rows": sorted(rows, key=response_key)}))
    _write_jsonl(features / "features.jsonl", rows)
    _write_json(report_path, report)


def test_formal_unequal_groups_and_multiple_sessions(features):
    # T3 currently holds out repeat R1 sessions. Exercise a valid multi-session
    # T4 contract at the artifact boundary without changing T3 policy.
    rows = _read_jsonl(features / "features.jsonl")
    original_session = rows[0]["session_id"]
    child = rows[0]["child_id"]
    rows += [dict(row, session_id="another-session") for row in rows if row["session_id"] == original_session]
    _rewrite_valid_derivative(features, rows)
    result = build_splits(features)
    assert result.report["split_configuration"]["actual_n_splits"] == 5
    assert result.report["split_configuration"]["formal_protocol"] is True
    assert result.report["input_provenance"]["source_kind"] == "synthetic"
    assert result.report["input_provenance"]["formal_research_eligible"] is False
    assert len(result.child_folds) == 7 and len(result.response_folds) == 80
    assert len({row["child_id"] for row in result.child_folds}) == 7
    assert {row["test_fold"] for row in result.child_folds} == set(range(5))
    assert len({row["test_fold"] for row in result.response_folds if row["child_id"] == child}) == 1
    assert {row["session_id"] for row in result.response_folds if row["child_id"] == child} == {
        original_session, "another-session",
    }
    child_map = {row["child_id"]: row["test_fold"] for row in result.child_folds}
    assert all(row["test_fold"] == child_map[row["child_id"]] for row in result.response_folds)
    expected = {response_key(row) for row in rows}
    seen = set()
    for fold in range(5):
        partition = result.get_fold(fold)
        train, test = ({response_key(row) for row in part} for part in partition[:2])
        assert not (train & test or seen & test or partition.train_children & partition.test_children)
        assert train | test == expected
        seen.update(test)
    assert seen == expected and all(result.report["integrity_checks"].values())
    for invalid in (-1, 5, True):
        with pytest.raises(ValueError, match="Invalid fold_id"):
            result.get_fold(invalid)


@pytest.mark.parametrize("children", [2, 3, 4])
def test_smoke_adjustment(tmp_path, children):
    features = _pipeline(tmp_path, children)
    with pytest.raises(ValueError, match="at least five unique children"):
        build_splits(features)
    config = build_splits(features, mode="smoke").report["split_configuration"]
    assert config["requested_n_splits"] == 5 and config["actual_n_splits"] == children
    assert config["adjustment_reason"] == "requested_n_splits_exceeds_unique_child_count"
    assert (config["split_mode"], config["formal_protocol"]) == ("smoke", False)
    config = build_splits(features, mode="smoke", n_splits=2).report["split_configuration"]
    assert config["actual_n_splits"] == 2 and config["adjustment_reason"] is None


def test_smoke_requires_two_groups(tmp_path):
    features = _pipeline(tmp_path, 1)
    with pytest.raises(ValueError, match="at least two unique children"):
        build_splits(features, mode="smoke")


@pytest.mark.parametrize("mode,n_splits,message", [
    ("formal", 4, "requires n_splits=5"), ("smoke", 0, "from 2 to 5"), ("smoke", 1, "from 2 to 5"),
    ("smoke", -1, "from 2 to 5"), ("smoke", 6, "from 2 to 5"), ("smoke", True, "from 2 to 5"),
    ("other", 5, "Split mode"),
])
def test_invalid_split_configuration(features, mode, n_splits, message):
    with pytest.raises(ValueError, match=message):
        build_splits(features, mode=mode, n_splits=n_splits)


@pytest.mark.parametrize("name", FEATURE_FILES)
def test_missing_input_artifact(features, name):
    (features / name).unlink()
    with pytest.raises(FileNotFoundError, match=name):
        load_feature_dataset(features)


@pytest.mark.parametrize("name,data", [
    ("features.jsonl", b'{"child_id": "EXAMPLE"\n'), ("feature_schema.json", b"{"),
    ("feature_report.json", b'{"bank_version":"x","bank_version":"y"}'),
])
def test_invalid_json(features, name, data):
    (features / name).write_bytes(data)
    with pytest.raises(ValueError, match=name):
        build_splits(features)


@pytest.mark.parametrize("change,message", [
    ("duplicate", "Duplicate T4 response key"), ("missing_child", "child_id"), ("invalid_child", "child_id"),
    ("invalid_seq", "seq_num"), ("invalid_session", "Session context"), ("missing_feature", "feature schema"),
    ("child_count", "child_count"), ("session_count", "session_count"), ("response_count", "response_count"),
    ("feature_row_count", "feature_row_count"), ("label_counts", "count mismatch for correct"),
    ("schema", "feature schema"), ("schema_fingerprint", "schema fingerprint mismatch"),
    ("feature_dataset_fingerprint", "dataset fingerprint mismatch"), ("changed_observation", "dataset fingerprint mismatch"),
    ("source_kind", "source kind mismatch"), ("bank_version", "bank version mismatch"), ("empty", "Empty T4"),
    ("formal_round1_eligible_sessions", "formal_round1_eligible_sessions"),
])
def test_corrupt_input_artifact(features, change, message):
    path = features / "features.jsonl"
    rows = _read_jsonl(path)
    row = rows[0]
    report_path = features / "feature_report.json"
    report = json.loads(report_path.read_bytes())
    if change == "duplicate":
        rows.append(row)
    elif change == "empty":
        rows.clear()
    elif change == "missing_child":
        del row["child_id"]
    elif change == "invalid_child":
        row["child_id"] = "abc"
    elif change == "invalid_seq":
        row["seq_num"] = True
    elif change == "invalid_session":
        row["session_id"] = " "
    elif change == "missing_feature":
        del row["features"]["age_month"]
    elif change == "schema":
        schema_path = features / "feature_schema.json"
        schema = json.loads(schema_path.read_bytes())
        schema["static_feature_count"] = 11
        _write_json(schema_path, schema)
    elif change in ("schema_fingerprint", "feature_dataset_fingerprint"):
        report[change] = "0" * 64
    elif change == "label_counts":
        report[change]["correct"] += 1
    elif change == "changed_observation":
        row["observation"]["audio_replays"] += 1
    elif change in ("source_kind", "bank_version"):
        row[change] = "fixture" if change == "source_kind" else "another-bank"
    else:
        report[change] += 1
    _write_jsonl(path, rows)
    _write_json(report_path, report)
    with pytest.raises(ValueError, match=message):
        build_splits(features)


@pytest.mark.parametrize("change,message", [
    ("version", "bank or plans version differs"), ("bank", "bank fingerprint differs"),
    ("plans", "plans fingerprint differs"), ("missing", "Cannot establish trusted current"),
])
def test_real_current_metadata_guard(real_features, tmp_path, monkeypatch, change, message):
    paths = [CURRENT_BANK, CURRENT_PLANS]
    if change == "missing":
        def missing_metadata():
            raise ValueError("metadata unavailable")
        monkeypatch.setattr("adaptive_ml.features.artifacts.metadata_paths", missing_metadata)
        paths = None
    else:
        index = int(change == "plans")
        document = json.loads(paths[index].read_bytes())
        key = "bank_version" if change == "version" else "test_changed_content"
        document[key] = "changed"
        paths[index] = tmp_path / "changed.json"
        _write_json(paths[index], document)
    with pytest.raises(ValueError, match=message):
        build_splits(real_features, current_metadata=paths)


def test_real_source_eligibility_and_loading(real_features, tmp_path):
    out = _run("split", tmp_path / "folds", input=real_features, mode="smoke")
    result = load_splits(real_features, out)
    assert result.report["input_provenance"]["formal_round1_eligible_sessions"] == 7
    assert result.report["input_provenance"]["formal_research_eligible"] is True
    assert result.report["split_configuration"]["formal_protocol"] is False


def test_fixture_source_separation(tmp_path):
    dataset = _pipeline(tmp_path, source_kind="fixture")
    provenance = build_splits(dataset).report["input_provenance"]
    assert provenance["source_kind"] == "fixture" and not provenance["formal_research_eligible"]


def test_fold_diagnostics(tmp_path):
    features = _pipeline(tmp_path, all_correct=True)
    result = build_splits(features)
    for summary in result.report["folds"]:
        partition = result.get_fold(summary["fold_id"])
        assert summary["child_overlap_count"] == summary["response_overlap_count"] == 0
        for prefix, rows in (("train", partition.train_records), ("test", partition.test_records)):
            assert summary[f"{prefix}_correct_count"] == len(rows) and summary[f"{prefix}_incorrect_count"] == 0
            assert summary[f"{prefix}_label_distribution"]["correct_rate"] == 1.0
            assert summary[f"{prefix}_difficulty_distribution"] == dict(zip("12345", [len(rows), 0, 0, 0, 0]))
            types = summary[f"{prefix}_question_type_distribution"]
            assert types["hybrid"] == 0 and sum(types.values()) == len(rows)
            ages = [row["features"]["age_month"] for row in rows]
            distribution = summary[f"{prefix}_age_distribution"]
            assert distribution == {"unit": "responses", "counts": dict(Counter(map(str, ages))),
                                    "min": min(ages), "max": max(ages), "mean": sum(ages) / len(ages)}
            assert f"{prefix}: single-class labels (correct)" in summary["warnings"]
            assert f"{prefix}: missing difficulty levels 2, 3, 4, 5" in summary["warnings"]


def test_reproducibility_and_canonical_serialization(features, tmp_path):
    base = _run("split", tmp_path / "folds-a", input=features)
    result = load_splits(features, base)
    for name, rows in (("child_folds", result.child_folds), ("response_folds", result.response_folds)):
        data = (base / f"{name}.jsonl").read_bytes()
        assert data == b"".join(canonical(row) + b"\n" for row in rows)
        assert result.report["fingerprints"][f"{name.split('_')[0]}_assignment_fingerprint"] == sha256(canonical(rows)).hexdigest()
    assert (base / "split_report.json").read_bytes() == canonical(result.report) + b"\n"
    assert [(row["child_id"], *response_key(row)) for row in result.response_folds] == sorted(
        (row["child_id"], *response_key(row)) for row in result.response_folds)
    same = _run("split", tmp_path / "folds-b", input=features)
    assert all((base / path.name).read_bytes() == path.read_bytes() for path in same.iterdir())
    path = features / "features.jsonl"
    _write_jsonl(path, reversed(_read_jsonl(path)), b"\r\n")
    reordered = build_splits(features)
    assert result.child_folds == reordered.child_folds and result.response_folds == reordered.response_folds
    assert result.report["fingerprints"] == reordered.report["fingerprints"]
    assert result.report["input_provenance"]["input_artifact_sha256"] != reordered.report["input_provenance"]["input_artifact_sha256"]
    assert load_splits(features, base).report == result.report


def test_changed_dataset_identity_rejects_old_fold_assignments(features, tmp_path):
    out = _run("split", tmp_path / "folds", input=features)
    base = load_splits(features, out)
    rows = _read_jsonl(features / "features.jsonl")
    assert rows[-1]["seq_num"] == 10
    rows[-1]["target"]["is_correct"] = not rows[-1]["target"]["is_correct"]
    _rewrite_valid_derivative(features, rows)
    new = build_splits(features)
    assert base.child_folds == new.child_folds and base.response_folds == new.response_folds
    assert base.report["fingerprints"]["split_fingerprint"] != new.report["fingerprints"]["split_fingerprint"]
    with pytest.raises(ValueError, match="dataset identity"):
        load_splits(features, out)


@pytest.mark.parametrize("change,message", [
    ("wrong_fold", "Inconsistent child and response"), ("wrong_child", "Inconsistent child and response"),
    ("duplicate", "Unknown or duplicate"), ("missing", "Missing fold assignment"),
    ("unknown", "Unknown or duplicate"), ("invalid_fold", "Invalid assignment test_fold"),
    ("fingerprint", "fingerprint mismatch"),
])
def test_loader_rejects_tampered_assignments(features, tmp_path, change, message):
    out = _run("split", tmp_path / "folds", input=features)
    path = out / "response_folds.jsonl"
    rows = _read_jsonl(path)
    if change == "wrong_fold":
        rows[0]["test_fold"] = (rows[0]["test_fold"] + 1) % 5
    elif change == "wrong_child":
        rows[0]["child_id"] = rows[-1]["child_id"]
    elif change == "duplicate":
        rows.append(deepcopy(rows[0]))
    elif change == "missing":
        rows.pop()
    elif change == "unknown":
        rows[0]["session_id"] = "unknown"
    elif change == "invalid_fold":
        rows[0]["test_fold"] = 5
    elif change == "fingerprint":
        report_path = out / "split_report.json"
        report = json.loads(report_path.read_bytes())
        report["fingerprints"]["split_fingerprint"] = "0" * 64
        _write_json(report_path, report)
    _write_jsonl(path, rows)
    with pytest.raises(ValueError, match=message):
        load_splits(features, out)


def test_dependency_and_reload_without_groupkfold(features, tmp_path, monkeypatch):
    package = tomllib.loads((ROOT / "ml/pyproject.toml").read_text())["project"]
    assert f"scikit-learn=={sklearn.__version__}" in package["dependencies"]
    assert GroupKFold.__module__.startswith("sklearn.model_selection.")
    out = _run("split", tmp_path / "folds", input=features)

    def forbidden(*args, **kwargs):
        pytest.fail("loading assignments called GroupKFold")

    monkeypatch.setattr(GroupKFold, "split", forbidden)
    assert load_splits(features, out).get_fold(0).test_records


@pytest.mark.parametrize("mode,n_splits", [("formal", 5), ("smoke", 3)])
def test_cli_output_and_input_preservation(features, tmp_path, capsys, mode, n_splits):
    original = {path.name: path.read_bytes() for path in features.iterdir()}
    out = _run("split", tmp_path / "folds", input=features, mode=mode, n_splits=n_splits)
    assert {path.name for path in out.iterdir()} == {"child_folds.jsonl", "response_folds.jsonl", "split_report.json"}
    report = load_splits(features, out).report
    assert report["split_configuration"]["actual_n_splits"] == n_splits
    report_text = (out / "split_report.json").read_text()
    assert all(row["child_id"] not in report_text and row["session_id"] not in report_text
               for row in _read_jsonl(features / "features.jsonl"))
    before = (out / "split_report.json").read_bytes()
    with pytest.raises(SystemExit, match="2"):
        cli.main(["split", "--input", str(features), "--out", str(out)])
    assert "already exists" in capsys.readouterr().err
    assert (out / "split_report.json").read_bytes() == before
    assert original == {path.name: path.read_bytes() for path in features.iterdir()}


def test_cli_help(capsys):
    with pytest.raises(SystemExit, match="0"):
        cli.main(["split", "--help"])
    help_text = capsys.readouterr().out
    assert all(flag in help_text for flag in ("--input", "--out", "--mode {formal,smoke}", "--n-splits"))
    assert "--source-kind" not in help_text


@pytest.mark.parametrize("flags,message", [
    ([], "required"), (["--input", "MISSING"], "features.jsonl"),
    (["--input", "FEATURES", "--mode", "bad"], "invalid choice"),
    (["--input", "FEATURES", "--n-splits", "0"], "requires n_splits=5"),
    (["--input", "FEATURES", "--n-splits", "bogus"], "invalid int value"),
])
def test_cli_errors_publish_no_artifacts(features, tmp_path, capsys, flags, message):
    out = tmp_path / "out"
    values = {"FEATURES": str(features), "MISSING": str(tmp_path / "missing")}
    with pytest.raises(SystemExit, match="2"):
        cli.main(["split", "--out", str(out), *(values.get(value, value) for value in flags)])
    assert message in capsys.readouterr().err and not out.exists()


def test_cli_partial_write_failure_is_cleaned(features, tmp_path, monkeypatch, capsys):
    out = tmp_path / "out"
    before = set(tmp_path.iterdir())
    original = cli._jsonl

    def write_then_fail(path, rows):
        original(path, rows)
        if path.name == "response_folds.jsonl":
            raise OSError("simulated write failure")

    monkeypatch.setattr(cli, "_jsonl", write_then_fail)
    with pytest.raises(SystemExit, match="2"):
        cli.main(["split", "--input", str(features), "--out", str(out)])
    assert "simulated write failure" in capsys.readouterr().err
    assert set(tmp_path.iterdir()) == before and not out.exists()
