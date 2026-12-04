from copy import deepcopy
from dataclasses import replace

import numpy as np
import pytest
from sklearn.model_selection import GroupShuffleSplit
from xgboost import XGBClassifier

from adaptive_ml.data.split import load_splits
from adaptive_ml.models.artifacts import (load_fold_model, model_training_identity, raw_sha256,
                                         training_identity_fields, write_json)
from adaptive_ml.models.config import TrainingConfig, load_training_config
from adaptive_ml.models.inputs import TrainingInputs, project_matrix
from adaptive_ml.models.registry import REGISTRY, package_versions
from adaptive_ml.models.train import _fit_fold, run_training
from conftest import ROOT
from training_support import read_json, read_jsonl, training_inputs


STATIC = ("age_month", "question_difficulty", "n_options", "seq_num", "type_color", "type_shape",
          "type_size", "type_hybrid", "type_knowledge", "type_logic")
OPTIMIZED = (*STATIC, "history_count", "historical_accuracy", "recent_accuracy",
             "historical_mean_response_time", "historical_mean_audio_replays")
MODELS = ("xgboost_static", "xgboost_optimized")


def _config(budget="smoke"):
    return TrainingConfig("engineering", budget, 42, MODELS)


def _model(model_id, budget="smoke"):
    return REGISTRY[model_id].factory(_config(budget).document(), 42)


@pytest.fixture
def rows():
    groups = tuple(f"child-{index}" for index in range(8) for _ in range(16))
    labels = np.tile([0, 1], len(groups) // 2)
    matrix = np.ones((len(groups), 15))
    matrix[:, 0] = 36 + labels * 24
    matrix[:, 8] = 0
    matrix[:, 11:] = np.nan
    matrix[labels == 1, -1] = 0
    return TrainingInputs(matrix, labels, groups, 0)


@pytest.mark.parametrize("model_id,names", zip(MODELS, [STATIC, OPTIMIZED]))
def test_feature_contract(model_id, names, training_inputs, rows):
    spec = REGISTRY[model_id]
    assert spec.implemented and spec.input_contract == "tabular"
    records = load_splits(*training_inputs).get_fold(0).train_records
    record = next(row for row in records if row["seq_num"] == 1)
    matrix = project_matrix((record,), spec.feature_set)
    expected = [record["features"][name] for name in names]
    np.testing.assert_equal(matrix[0], np.array(expected, dtype=float))
    model = _model(model_id)
    assert model.names == list(names)
    assert matrix.shape == (1, len(names))
    if names == OPTIMIZED:
        assert matrix[0, 10] == 0 and np.isnan(matrix[0, 11:]).all()
    diagnostics = model.fit(replace(rows, values=rows.values[:, :len(names)]))
    assert model.estimator.get_booster().num_features() == len(names)
    assert diagnostics["selected_rounds"] == diagnostics["best_iteration"] + 1


def test_native_missing_is_distinct_from_zero(rows):
    matrix = rows.values.copy()
    matrix[:, 0] = 36
    model = _model("xgboost_optimized", "full")
    model.fit(replace(rows, values=matrix, groups=("only-child",) * len(matrix)))
    assert np.isnan(matrix[0, -1]) and matrix[1, -1] == 0
    assert model.predict(matrix[:2])[0] < model.predict(matrix[:2])[1]


def test_inner_validation_labels_reach_validation_and_full_refit_only(rows, monkeypatch):
    children = np.array(sorted(set(rows.groups)))
    _, indices = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
                      .split(children, groups=children))
    validation = np.isin(rows.groups, children[indices])
    changed_labels = rows.targets.copy()
    changed_labels[validation] = 1 - changed_labels[validation]
    real_fit = XGBClassifier.fit
    calls = []

    def capture(self, X, y, **kwargs):
        calls.append((y.copy(), [labels.copy() for _, labels in kwargs.get("eval_set", [])]))
        return real_fit(self, X, y, **kwargs)

    monkeypatch.setattr(XGBClassifier, "fit", capture)
    original = _model("xgboost_optimized").fit(rows)
    changed = _model("xgboost_optimized").fit(replace(rows, targets=changed_labels))
    first_exploration, first_final, changed_exploration, changed_final = calls
    np.testing.assert_array_equal(first_exploration[0], changed_exploration[0])
    np.testing.assert_array_equal(first_exploration[1][0], rows.targets[validation])
    np.testing.assert_array_equal(changed_exploration[1][0], changed_labels[validation])
    np.testing.assert_array_equal(first_final[0], rows.targets)
    np.testing.assert_array_equal(changed_final[0], changed_labels)
    assert first_final[1] == changed_final[1] == []
    assert original["inner_split_fingerprint"] == changed["inner_split_fingerprint"]
    for diagnostics in (original, changed):
        assert diagnostics["selected_rounds"] == diagnostics["best_iteration"] + 1


@pytest.mark.parametrize("bad", ["width", "infinity", "static_null", "count_null", "text", "labels", "groups"])
def test_invalid_input_is_rejected(rows, bad):
    matrix = rows.values.copy()
    if bad == "width":
        rows = replace(rows, values=matrix[:, :-1])
    elif bad in {"infinity", "static_null", "count_null"}:
        column, value = {"infinity": (14, np.inf), "static_null": (0, np.nan), "count_null": (10, np.nan)}[bad]
        matrix[0, column] = value
        rows = replace(rows, values=matrix)
    elif bad == "text":
        rows = replace(rows, values=matrix.astype(str))
    elif bad == "labels":
        rows = replace(rows, targets=rows.targets.astype(bool))
    else:
        rows = replace(rows, groups=rows.groups[:-1])
    with pytest.raises(ValueError, match="features|matrix|labels|child IDs"):
        _model("xgboost_optimized").fit(rows)


def test_grouped_fit_boundaries_and_budget_exhaustion(rows, monkeypatch, tmp_path):
    children = sorted(set(rows.groups))
    expected_split = GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
    inner, validation = next(expected_split.split(children, groups=children))
    masks = [np.isin(rows.groups, np.array(children)[indices]) for indices in (inner, validation)]
    assert np.all(masks[0] ^ masks[1])
    real_fit = XGBClassifier.fit
    calls = []

    def spy(self, X, y, **kwargs):
        calls.append((self, X.copy(), y.copy(), kwargs))
        return real_fit(self, X, y, **kwargs)

    monkeypatch.setattr(XGBClassifier, "fit", spy)
    model = _model("xgboost_optimized")
    diagnostics = model.fit(rows)
    exploration, final = calls
    assert exploration[0] is not final[0] and final[0] is model.estimator
    assert exploration[0].get_params()["eval_metric"] == "logloss"
    assert exploration[0].early_stopping_rounds == 4 and exploration[0].n_estimators == 20
    assert exploration[0].random_state == final[0].random_state == 42
    assert exploration[0].device == final[0].device == "cpu"
    assert exploration[0].n_jobs == final[0].n_jobs == 1
    np.testing.assert_array_equal(exploration[1], rows.values[masks[0]])
    np.testing.assert_array_equal(exploration[2], rows.targets[masks[0]])
    [(validation_values, validation_labels)] = exploration[3]["eval_set"]
    np.testing.assert_array_equal(validation_values, rows.values[masks[1]])
    np.testing.assert_array_equal(validation_labels, rows.targets[masks[1]])
    assert final[3] == {"verbose": False} and final[0].early_stopping_rounds is None
    np.testing.assert_array_equal(final[1], rows.values)
    np.testing.assert_array_equal(final[2], rows.targets)
    assert diagnostics["exploration_rounds_executed"] == 20
    assert diagnostics["early_stopped"] is False and diagnostics["fallback_used"] is False
    assert diagnostics["best_iteration"] == exploration[0].best_iteration
    assert diagnostics["selected_rounds"] == final[0].n_estimators == diagnostics["best_iteration"] + 1
    assert diagnostics["best_validation_logloss"] == exploration[0].best_score
    native = tmp_path / "model.json"
    spec = REGISTRY["xgboost_optimized"]
    spec.codec.save(model, native)
    reloaded = spec.codec.load(native)
    spec.codec.validate_loaded(reloaded, {"fold_id": 0, "training_diagnostics": diagnostics})
    assert read_json(native)["learner"]["feature_names"] == list(OPTIMIZED)
    np.testing.assert_allclose(model.predict(rows.values), reloaded.predict(rows.values), atol=1e-7, rtol=0)


@pytest.mark.parametrize("case,budget,expected_rounds", [
    ("insufficient_inner_children", "full", 100), ("insufficient_inner_children", "smoke", 10),
    ("single_class_inner_train", "smoke", 10), ("single_class_inner_validation", "smoke", 10),
])
def test_fallback_only_for_ineligible_inner_split(rows, monkeypatch, case, budget, expected_rounds):
    def unexpected(*args):
        pytest.fail("Exploration should be skipped")

    monkeypatch.setattr("adaptive_ml.models.xgboost_models._early_stop", unexpected)
    if case == "insufficient_inner_children":
        rows = replace(rows, groups=tuple(group for group in rows.groups if group < "child-2"),
                       values=rows.values[:32], targets=rows.targets[:32])
    else:
        children = sorted(set(rows.groups))
        inner, validation = next(GroupShuffleSplit(n_splits=1, test_size=0.2, random_state=42)
                                 .split(children, groups=children))
        group_indices = inner if case.endswith("_train") else validation
        labels = rows.targets.copy()
        labels[np.isin(rows.groups, np.array(children)[group_indices])] = 0
        rows = replace(rows, targets=labels)
    results = {
        model_id: _model(model_id, budget).fit(replace(rows, values=rows.values[:, :len(names)]))
        for model_id, names in zip(MODELS, (STATIC, OPTIMIZED))
    }
    assert results[MODELS[0]] == results[MODELS[1]]
    diagnostics = results[MODELS[0]]
    assert diagnostics["fallback_used"] and diagnostics["fallback_reason"] == case
    assert diagnostics["exploration_fit_skipped"] and diagnostics["exploration_rounds_executed"] == 0
    assert diagnostics["best_iteration"] is diagnostics["best_validation_logloss"] is None
    assert diagnostics["selected_rounds"] == diagnostics["final_boosted_rounds"] == expected_rounds
    assert diagnostics["final_training_response_count"] == len(rows.targets)


@pytest.mark.parametrize("best", [None, -1, 20, True])
def test_missing_or_invalid_best_iteration_is_fatal(rows, monkeypatch, best):
    monkeypatch.setattr(XGBClassifier, "best_iteration", property(lambda self: best))
    with pytest.raises(ValueError, match="invalid XGBoost best_iteration"):
        _model("xgboost_optimized").fit(rows)


def test_non_finite_best_score_is_fatal(rows, monkeypatch):
    monkeypatch.setattr(XGBClassifier, "best_score", property(lambda self: np.nan))
    with pytest.raises(ValueError, match="non-finite"):
        _model("xgboost_optimized").fit(rows)


def test_single_class_outer_training_and_fit_errors_are_fatal(rows, monkeypatch):
    def fail(*args, **kwargs):
        raise RuntimeError("injected estimator failure")

    monkeypatch.setattr(XGBClassifier, "fit", fail)
    model = _model("xgboost_optimized")
    with pytest.raises(ValueError, match="Single-class outer training"):
        model.fit(replace(rows, targets=np.zeros_like(rows.targets)))
    with pytest.raises(RuntimeError, match="injected estimator failure"):
        model.fit(rows)


def _identity(spec, split, fold_id):
    config = _config()
    return training_identity_fields(
        spec, fold_id, split.report["input_provenance"]["feature_dataset_fingerprint"],
        split.report["fingerprints"]["split_fingerprint"], config.document(),
        config.fold_seed(fold_id), package_versions(spec),
    )


@pytest.mark.parametrize("model_id", MODELS)
def test_fixed_outer_test_mutation_isolated_from_both_fits(
    model_id, tmp_path, training_inputs, monkeypatch,
):
    split = load_splits(*training_inputs)
    spec = REGISTRY[model_id]
    partition = split.get_fold(0)
    identity = _identity(spec, split, 0)
    calls = []
    real_fit = XGBClassifier.fit

    def capture(self, X, y, **kwargs):
        # Byte comparisons preserve NaN locations alongside exact feature and label values.
        eval_data = tuple((data.tobytes(), labels.tobytes()) for data, labels in kwargs.get("eval_set", []))
        calls.append((X.tobytes(), y.tobytes(), eval_data))
        return real_fit(self, X, y, **kwargs)

    monkeypatch.setattr(XGBClassifier, "fit", capture)

    def fit(name, records):
        stage = tmp_path / name
        calls.clear()
        oof, manifest, _, _ = _fit_fold(stage, spec, partition._replace(test_records=records), identity)
        trees = spec.codec.load(stage / manifest["artifact_path"]).estimator.get_booster().get_dump(dump_format="json")
        return oof, manifest["training_diagnostics"], list(calls), trees

    original = fit("original", partition.test_records)
    features = deepcopy(partition.test_records)
    for row in features:
        row["features"]["age_month"] += 6
    labels = deepcopy(partition.test_records)
    for row in labels:
        row["target"]["is_correct"] = not row["target"]["is_correct"]
    altered_features = fit("features", features)
    altered_labels = fit("labels", labels)
    assert len(original[2]) == 2 and original[2][0][2] and not original[2][1][2]
    assert original[1:] == altered_features[1:] == altered_labels[1:]
    assert [row["p_predicted"] for row in original[0]] == [row["p_predicted"] for row in altered_labels[0]]
    assert [row["y_true"] for row in original[0]] != [row["y_true"] for row in altered_labels[0]]


def test_profiles_and_model_specific_reload_tolerance(tmp_path):
    for budget, expected in (("smoke", (20, 4, 10)), ("full", (500, 30, 100))):
        config = load_training_config(ROOT / f"ml/configs/training_{budget}.json", purpose="engineering")
        doc = config.document()
        static, optimized = (doc["model_settings"][model_id] for model_id in MODELS)
        assert static == optimized and static["inner_validation_ratio"] == 0.2
        assert tuple(static[key] for key in ("max_rounds", "early_stopping_patience", "fallback_rounds")) == expected
        assert doc["reload_atol"] == {"default": 1e-12, **dict.fromkeys(MODELS, 1e-7)}
    profile = read_json(ROOT / "ml/configs/training_full.json")
    for key, value in (("inner_validation_ratio", 0.25), ("max_rounds", 20), ("fallback_rounds", 50),
                       ("early_stopping_patience", 4), ("feature_set", "optimized")):
        invalid = deepcopy(profile)
        invalid["model_settings"]["xgboost_static"][key] = value
        path = tmp_path / "invalid.json"
        write_json(path, invalid)
        with pytest.raises(ValueError, match="match the approved settings"):
            load_training_config(path, purpose="engineering")


@pytest.fixture(scope="module")
def published(tmp_path_factory, training_inputs):
    root = tmp_path_factory.mktemp("xgboost-run")
    run_training(*training_inputs, _config(), root / "run")
    return root / "run"


def _reload(run, model_id, fold_id, **overrides):
    manifest = read_json(run / "manifest.json")
    binding = {"expected_dataset": manifest["feature_dataset_fingerprint"],
               "expected_split": manifest["split_fingerprint"]}
    return load_fold_model(run, model_id, fold_id, **{**binding, **overrides})


def test_reverse_execution_order_and_independent_reload(published, training_inputs, tmp_path, monkeypatch):
    from adaptive_ml.models.xgboost_models import XGBoostFoldModel

    execution = []
    original_fit = XGBoostFoldModel.fit

    def fit(self, inputs):
        execution.append((inputs.fold_id, self.model_id))
        return original_fit(self, inputs)

    monkeypatch.setattr(XGBoostFoldModel, "fit", fit)
    reversed_run = tmp_path / "reverse"
    order = MODELS[::-1]
    run_training(*training_inputs, replace(_config(), models=order), reversed_run)
    assert execution == [(fold_id, model_id) for fold_id in range(5) for model_id in order]
    first, second = (read_json(path / "manifest.json") for path in (published, reversed_run))
    assert first["training_run_fingerprint"] == second["training_run_fingerprint"]
    assert first["model_training_identities"] == second["model_training_identities"]
    assert first["model_training_identities"][MODELS[0]] != first["model_training_identities"][MODELS[1]]
    reports = read_json(published / "training_report.json")
    assert all(reports["integrity"].values()) and len(reports["integrity"]) == 9
    fold_reports = reports["folds"]
    split = load_splits(*training_inputs)
    for static, optimized in zip(*(fold_reports[model] for model in MODELS)):
        static_diag, optimized_diag = (fold["training_diagnostics"] for fold in (static, optimized))
        assert static_diag["inner_split_fingerprint"] == optimized_diag["inner_split_fingerprint"]
        assert static_diag["fallback_reason"] == optimized_diag["fallback_reason"]
        assert static_diag["inner_split_integrity"] and optimized_diag["inner_split_integrity"]
    for model_id in MODELS:
        rows = read_jsonl(published / model_id / "oof_predictions.jsonl")
        reordered = read_jsonl(reversed_run / model_id / "oof_predictions.jsonl")
        assert rows == reordered
        assert fold_reports[model_id] != []
        for fold in fold_reports[model_id]:
            fold_id = fold["fold_id"]
            restored = _reload(published, model_id, fold_id)
            partition = split.get_fold(fold_id)
            assert not set(partition.train_children) & set(partition.test_children)
            matrix = project_matrix(partition.test_records, REGISTRY[model_id].feature_set)
            expected = [row["p_predicted"] for row in rows if row["fold_id"] == fold_id]
            np.testing.assert_allclose(restored.predict(matrix), expected, atol=1e-7, rtol=0)
            assert fold["reload_verified"] and fold["reload_max_abs_probability_difference"] <= 1e-7
            fit = fold["training_diagnostics"]
            assert fit["final_training_response_count"] == len(partition.train_records)


@pytest.mark.parametrize("binding", ["expected_dataset", "expected_split"])
def test_reject_bad_dataset_or_split_binding(published, binding):
    with pytest.raises(ValueError, match="fingerprint mismatch"):
        _reload(published, MODELS[0], 0, **{binding: "incorrect"})


@pytest.mark.parametrize("mutation,error", [
    ("bytes", "raw SHA-256"), ("corrupt_json", "JSON"), ("model_id", "model or fold ID"),
    ("fold_id", "model or fold ID"), ("feature_order", "dimension or ordering"),
    ("feature_dimension", "training identity"), ("rounds", "boosted rounds"),
    ("package", "package versions"), ("implementation", "training identity"),
])
def test_reload_rejects_invalid_fold_artifacts(published, tmp_path, training_inputs, mutation, error):
    from shutil import copytree

    run = copytree(published, tmp_path / "damaged")
    model_id = MODELS[0]
    spec = REGISTRY[model_id]
    manifest_path = run / "manifest.json"
    root = read_json(manifest_path)
    fold_relative = f"{model_id}/fold_0/fold_manifest.json"
    fold_path = run / fold_relative
    fold = read_json(fold_path)
    native = run / fold["artifact_path"]
    if mutation == "bytes":
        native.write_bytes(native.read_bytes() + b" ")
    elif mutation in {"corrupt_json", "model_id", "fold_id", "feature_order"}:
        if mutation == "corrupt_json":
            native.write_bytes(b"{invalid}")
        else:
            document = read_json(native)
            learner = document["learner"]
            if mutation in {"model_id", "fold_id"}:
                learner["attributes"][f"adaptive_ml_{mutation}"] = "wrong"
            else:
                learner["feature_names"].reverse()
            write_json(native, document)
        fold["artifact_raw_sha256"] = root["artifact_raw_sha256"][fold["artifact_path"]] = raw_sha256(native)
    elif mutation == "rounds":
        diagnostics = fold["training_diagnostics"]
        diagnostics["selected_rounds"] += 1
        diagnostics["final_boosted_rounds"] += 1
        identity = _identity(spec, load_splits(*training_inputs), 0)
        fold["model_training_identity"] = model_training_identity(spec, identity, diagnostics)
    elif mutation == "package":
        fold["required_package_versions"]["xgboost"] = "0.0"
    elif mutation == "feature_dimension":
        fold["feature_dimension"] += 1
    else:
        fold["implementation_version"] = "old-implementation"
    write_json(fold_path, fold)
    root["artifact_raw_sha256"][fold_relative] = raw_sha256(fold_path)
    write_json(manifest_path, root)
    with pytest.raises(ValueError, match=error):
        _reload(run, model_id, 0)


def test_xgboost_failure_aborts_publication(tmp_path, training_inputs, monkeypatch):
    real_fit = XGBClassifier.fit

    def fit(self, X, y, **kwargs):
        if self.random_state == 43 and X.shape[1] == 15:
            raise RuntimeError("injected XGBoost fit failure")
        return real_fit(self, X, y, **kwargs)

    monkeypatch.setattr(XGBClassifier, "fit", fit)
    with pytest.raises(ValueError, match="xgboost_optimized fold 1: injected XGBoost fit failure"):
        run_training(*training_inputs, _config(), tmp_path / "unpublished")
    assert not list(tmp_path.iterdir())
