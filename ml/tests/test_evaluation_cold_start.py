import json
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import pytest

from adaptive_ml import cli
from adaptive_ml.data.ingest import fingerprint
from adaptive_ml.evaluation import cold_start, runner
from adaptive_ml.evaluation.config import EvaluationConfig
from adaptive_ml.evaluation.inputs import load_evaluation_inputs
from adaptive_ml.evaluation.report import COLD_START_TABLE_KEYS, TABLE_KEYS
from adaptive_ml.models.artifacts import raw_sha256
from adaptive_ml.models.irt import MODEL_ID as IRT, PerLevelIRT
from adaptive_ml.models.mean import PerLevelMean
from adaptive_ml.models.registry import REGISTRY
from adaptive_ml.models.sklearn_models import SklearnFoldModel
from adaptive_ml.models.xgboost_models import XGBoostFoldModel
from test_evaluation_inputs import make_run
from test_evaluation_runner import _arguments, _snapshot
from training_support import read_json, read_jsonl


CONFIG = EvaluationConfig("full", "engineering", mode="cold-start")
KS = (0, 3, 5)


@pytest.fixture(scope="module")
def six_model_run(tmp_path_factory):
    return make_run(tmp_path_factory.mktemp("cold-start-inputs"), children=7, models=tuple(REGISTRY))


def test_modes_reload_only_matching_folds_and_reproduce_artifacts(six_model_run, tmp_path, monkeypatch, capsys):
    calls = []
    original = cold_start.load_fold_model

    def tracked_load(path, model, fold, **bindings):
        assert path == six_model_run[2]
        calls.append((model, fold))
        return original(path, model, fold, **bindings)

    def no_fit(*args, **kwargs):
        pytest.fail("Cold-start must never refit estimators")

    monkeypatch.setattr(cold_start, "load_fold_model", tracked_load)
    for cls in (PerLevelIRT, PerLevelMean, SklearnFoldModel, XGBoostFoldModel):
        monkeypatch.setattr(cls, "fit", no_fit)
    before = _snapshot(six_model_run)
    paths = {mode: tmp_path / mode for mode in ("both", "cold-start", "sequential")}
    for mode, path in paths.items():
        calls.clear()
        assert cli.main(_arguments(six_model_run, path, "--mode", mode)) == 0
        result = json.loads(capsys.readouterr().out)
        assert result["mode"] == mode and not result["formal_evaluation_eligible"]
        expected = sorted((model, fold) for model in REGISTRY for fold in range(5))
        assert sorted(calls) == (expected if mode != "sequential" else [])
        assert result["evaluated_oof_count"] == (0 if mode == "cold-start" else 7 * 10 * 6)

    repeat = tmp_path / "repeat"
    runner.run_evaluation(*six_model_run, replace(CONFIG, mode="both", models=tuple(reversed(REGISTRY))), repeat)
    assert _snapshot(six_model_run) == before
    manifest = read_json(repeat / "manifest.json")
    assert set(manifest["tables"]) == (TABLE_KEYS.keys() | COLD_START_TABLE_KEYS.keys())
    assert fingerprint(manifest["semantic_identity"]) == manifest["evaluation_run_fingerprint"]
    fingerprints = {read_json(path / "manifest.json")["evaluation_run_fingerprint"] for path in paths.values()}
    assert len(fingerprints) == 3
    for file in repeat.iterdir():
        assert file.read_bytes() == (paths["both"] / file.name).read_bytes()
        if file.name != "manifest.json":
            assert raw_sha256(file) == manifest["artifact_raw_sha256"][file.name]
    for name, meta in manifest["tables"].items():
        rows = read_jsonl(repeat / name)
        keys = [tuple(row[field] for field in meta["primary_key"]) for row in rows]
        assert keys == sorted(set(keys))
        assert len(rows) == meta["row_count"]
        assert fingerprint(rows) == meta["semantic_fingerprint"]
        mode = "cold-start" if name in COLD_START_TABLE_KEYS else "sequential"
        assert (paths[mode] / name).read_bytes() == (repeat / name).read_bytes()

    responses = load_evaluation_inputs(*six_model_run, CONFIG).responses
    expected = {(r.session_id, r.seq_num): (r.fold_id, r.child_id, r.level, r.label)
                for r in responses if r.seq_num in range(6, 11)}
    predictions = read_jsonl(repeat / "cold_start_predictions.jsonl")
    metrics = read_jsonl(repeat / "cold_start_metrics.jsonl")
    for model in REGISTRY:
        grouped = {}
        for k in KS:
            rows = [r for r in predictions if (r["model_id"], r["k"]) == (model, k)]
            actual = {(r["session_id"], r["seq_num"]): (r["fold_id"], r["child_id"], r["level"], r["y_true"])
                      for r in rows}
            assert len(rows) == len(expected) and actual == expected
            grouped[k] = [r["p_predicted"] for r in rows]
            brier, = [r for r in metrics if (r["model_id"], r["k"], r["scope"], r["metric"]) ==
                      (model, k, "pooled", "brier_score")]
            assert brier["value"] == pytest.approx(sum((r["p_predicted"] - r["y_true"]) ** 2 for r in rows) / len(rows))
            assert (brier["row_count"], brier["child_count"], brier["session_count"]) == (35, 7, 7)
            by_seq = [r for r in metrics if (r["model_id"], r["k"], r["scope"], r["metric"]) ==
                      (model, k, "seq", "brier_score")]
            assert [(r["scope_id"], r["row_count"]) for r in by_seq] == [(seq, 7) for seq in range(6, 11)]
        if model in ("per_level_mean", "xgboost_static"):
            assert grouped[0] == grouped[3] == grouped[5]
    for row in predictions:
        if row["model_id"] == IRT and row["k"] == 0:
            assert (row["theta_before"], row["se_before"]) == (0.0, 1.0)


@pytest.mark.parametrize("k", KS)
def test_omitted_observations_cannot_change_retained_predictions(six_model_run, k):
    inputs = load_evaluation_inputs(*six_model_run, CONFIG)
    partition = inputs.split.get_fold(0)
    original = list(cold_start._predict_fold(inputs, six_model_run[2], 0))
    records = deepcopy(partition.test_records)
    for row in records:
        if row["seq_num"] > k:
            row["target"]["is_correct"] = not row["target"]["is_correct"]
            row["observation"] = {"response_time": 1000, "audio_replays": 100}
            row["features"].update(history_count=99, historical_accuracy=0.99)
    changed_split = SimpleNamespace(get_fold=lambda _: partition._replace(test_records=records))
    changed = list(cold_start._predict_fold(replace(inputs, split=changed_split), six_model_run[2], 0))
    retained = ("model_id", "session_id", "seq_num", "p_predicted", "theta_before", "se_before")
    assert [tuple(r[field] for field in retained) for r in original if r["k"] == k] == [
        tuple(r[field] for field in retained) for r in changed if r["k"] == k
    ]
    _, vectors, _ = cold_start._frozen_inputs(records, k, True)
    assert {row["features"]["history_count"] for row in vectors} == {k}
    if k == 0:
        assert all(row["features"]["historical_accuracy"] is None for row in vectors)


def test_frozen_prefix_resets_between_sessions_of_same_child(six_model_run):
    inputs = load_evaluation_inputs(*six_model_run, CONFIG)
    records = inputs.split.get_fold(0).test_records
    first = deepcopy([row for row in records if row["session_id"] == records[0]["session_id"]])
    second = deepcopy(first)
    for row in first:
        row["target"]["is_correct"] = True
    for row in second:
        row["session_id"] = "second"
        row["target"]["is_correct"] = False
    interleaved = [row for pair in zip(first, second, strict=True) for row in pair]
    targets, features, irt_inputs = cold_start._frozen_inputs(interleaved, 3, True)
    for target, vector, (candidate, history) in zip(targets, features, irt_inputs, strict=True):
        expected = target["session_id"] == first[0]["session_id"]
        assert vector["features"]["historical_accuracy"] == float(expected)
        assert tuple(item.correct for item in history) == (expected,) * 3
        assert all(item.candidate.context == candidate.context for item in history)


@pytest.mark.parametrize(("defect", "message"), [
    ("missing", "Incomplete"), ("duplicate", "duplicate"), ("fold_id", "held-out"),
    ("y_true", "held-out"), ("p_predicted", "finite"), ("static", "changed across prefixes"),
])
def test_invalid_prediction_artifacts_are_rejected(defect, message):
    response = SimpleNamespace(session_id="s", seq_num=6, fold_id=0, child_id="c", level=1, label=1)
    model = "per_level_mean"
    rows = [dict(scenario="cold-start", k=k, model_id=model, session_id="s", seq_num=6, fold_id=0,
                 child_id="c", level=1, y_true=1, p_predicted=0.5, theta_before=None, se_before=None) for k in KS]
    if defect == "missing":
        rows.pop()
    elif defect == "duplicate":
        rows.append(rows[0])
    elif defect == "static":
        rows[1]["p_predicted"] = 0.4
    else:
        rows[0][defect] = {"fold_id": 1, "y_true": 0, "p_predicted": float("nan")}[defect]
    with pytest.raises(ValueError, match=message):
        cold_start._validate_predictions(rows, (response,), (model,))
