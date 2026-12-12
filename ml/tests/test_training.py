from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
from shutil import copyfile, copytree

import numpy as np
import pytest

from adaptive_ml import cli
from adaptive_ml.data import split as split_module
from adaptive_ml.data.split import load_splits
from adaptive_ml.features.schema import feature_names
from adaptive_ml.models.artifacts import raw_sha256
from adaptive_ml.models.config import TrainingConfig
from adaptive_ml.models.inputs import positive_class_probabilities, project_matrix, targets
from adaptive_ml.models.train import run_training, validate_oof
from conftest import HISTORICAL_BANK, HISTORICAL_PLANS
from test_split import _rewrite_valid_derivative, _run
from test_group_kfold import assert_legacy_split_identity
from training_support import (MODEL_IDS, REGISTRY, ProbabilityDouble, pipeline, read_json, read_jsonl,
                              training_inputs)


def config(*models):
    return TrainingConfig("engineering", "smoke", 42, models or MODEL_IDS)


def test_projection_preserves_order_width_and_missing(training_inputs):
    records = load_splits(*training_inputs).get_fold(0).test_records[:1]
    assert records[0]["seq_num"] == 1
    for feature_set, width in (("static", 10), ("optimized", 15)):
        matrix = project_matrix(records, feature_set)
        assert matrix.shape == (1, width) and matrix.dtype == np.float64
        expected = [records[0]["features"][name] for name in feature_names(feature_set)]
        np.testing.assert_array_equal(matrix[0], np.asarray(expected, dtype=np.float64))
        assert project_matrix((), feature_set).shape == (0, width)
    assert np.isnan(project_matrix(records, "optimized")[0, 11:]).all()


@pytest.mark.parametrize("bad", [0, 1, "false", None, 1.0, np.bool_(True)])
def test_strict_boolean_target(bad):
    assert targets([{"target": {"is_correct": True}}, {"target": {"is_correct": False}}]).tolist() == [1, 0]
    with pytest.raises(ValueError, match="boolean"):
        targets([{"target": {"is_correct": bad}}])


def test_positive_probability_mapping():
    np.testing.assert_array_equal(positive_class_probabilities([1, 0], [[1, 0], [0, 1]], 2), [1, 0])
    np.testing.assert_array_equal(positive_class_probabilities([0, 1], [[0.2, 0.8]], 1), [0.8])


@pytest.mark.parametrize("classes,matrix,n,message", [
    ([1, 1], [[0.6, 0.4]], 1, "classes"),
    ([1], [[1]], 1, "classes"),
    ([False, True], [[0.6, 0.4]], 1, "classes"),
    (["0", "1"], [[0.6, 0.4]], 1, "classes"),
    ([0, 1], [0.6, 0.4], 1, "shape"),
    ([0, 1], [[0.6, 0.4]], 2, "row count"),
    *[([0, 1], [[value, 0.4]], 1, "Probability") for value in
      (True, float("nan"), float("inf"), -0.1, 1.1, "0.6")],
])
def test_invalid_classifier_probabilities(classes, matrix, n, message):
    with pytest.raises(ValueError, match=message):
        positive_class_probabilities(classes, matrix, n)


def test_fold_isolation_and_shared_loading(tmp_path, training_inputs, monkeypatch):
    features, folds = training_inputs
    split = load_splits(features, folds)
    loads, fits, states = [], [], []
    before = {path: path.read_bytes() for directory in training_inputs for path in directory.iterdir()}

    def load(*paths):
        loads.append(paths)
        return load_splits(*paths)

    def forbid_repartition(*args, **kwargs):
        pytest.fail("Training must use saved T5 folds")

    monkeypatch.setattr("adaptive_ml.models.train.load_splits", load)
    monkeypatch.setattr(split_module, "_assign", forbid_repartition)

    def factory(feature_set):
        class Spy(ProbabilityDouble):
            def fit(self, inputs):
                partition = split.get_fold(self.seed - 42)
                assert set(inputs.groups) == partition.train_children
                assert not set(inputs.groups) & partition.test_children
                np.testing.assert_array_equal(inputs.targets, targets(partition.train_records))
                np.testing.assert_array_equal(inputs.values, project_matrix(partition.train_records, feature_set))
                fits.append((self.seed, feature_set))
                return super().fit(inputs)

            def predict(self, values):
                expected = project_matrix(split.get_fold(self.seed - 42).test_records, feature_set)
                np.testing.assert_array_equal(values, expected)
                return super().predict(values)

        def make(_config, seed):
            states.append(Spy(seed))
            return states[-1]

        return make

    registry = {key: replace(spec, factory=factory(spec.feature_set)) for key, spec in REGISTRY.items()}
    out = tmp_path / "output"
    result = run_training(features, folds, config(*reversed(MODEL_IDS)), out, _test_registry=registry)
    assert loads == [training_inputs]
    assert len({id(state) for state in states}) == len(states) == 10
    assert fits == [(seed, feature_set) for seed in range(42, 47) for feature_set in ("optimized", "static")]
    assert result["test_only"] and not result["comparison_complete"]
    assert all(path.read_bytes() == original for path, original in before.items())
    report = read_json(out / "training_report.json")
    for path, content in before.items():
        group = "features" if path.parent == features else "folds"
        assert report["inputs"]["input_artifact_raw_sha256"][group][path.name] == sha256(content).hexdigest()
    assert all(report["integrity"].values())


def test_fold_fit_unchanged_after_held_out_mutation(tmp_path, training_inputs):
    original = load_splits(*training_inputs)
    held_out = original.get_fold(0).test_records[-1]
    features = copytree(training_inputs[0], tmp_path / "changed_features")
    rows = read_jsonl(features / "features.jsonl")
    row = next(row for row in rows if (row["session_id"], row["seq_num"]) ==
               (held_out["session_id"], held_out["seq_num"]))
    row["target"]["is_correct"] = not row["target"]["is_correct"]
    row["features"]["historical_accuracy"] = 0.123
    _rewrite_valid_derivative(features, rows)
    folds = _run("split", tmp_path / "changed_folds", input=features)
    assert original.response_folds == load_splits(features, folds).response_folds
    first, second = tmp_path / "first", tmp_path / "second"
    one_model = config("test_optimized")
    run_training(*training_inputs, one_model, first, _test_registry=REGISTRY)
    run_training(features, folds, one_model, second, _test_registry=REGISTRY)
    assert raw_sha256(first / "test_optimized/fold_0/test_model.json") == raw_sha256(
        second / "test_optimized/fold_0/test_model.json")
    assert raw_sha256(first / "test_optimized/fold_1/test_model.json") != raw_sha256(
        second / "test_optimized/fold_1/test_model.json")
    assert read_json(first / "training_report.json")["run"]["completed_models"] == ["test_optimized"]


@pytest.fixture
def oof(training_inputs):
    split = load_splits(*training_inputs)
    rows = [
        {**{key: row[key] for key in ("session_id", "seq_num", "child_id")},
         "model_id": "test_static", "fold_id": fold, "p_predicted": 0.0,
         "y_true": int(row["target"]["is_correct"])}
        for fold in range(5) for row in split.get_fold(fold).test_records
    ]
    return split, rows


@pytest.mark.parametrize("mutation,message", [
    (lambda rows: rows.__setitem__(-1, rows[0]), "duplicate"),
    (lambda rows: rows.pop(), "missing"),
    (lambda rows: rows[0].update(session_id="unknown"), "unknown"),
    (lambda rows: rows[0].update(fold_id=1), "incorrect OOF fold"),
    (lambda rows: rows[0].update(fold_id=False), "incorrect OOF fold"),
    (lambda rows: rows[0].update(child_id="ABC123"), "incorrect OOF child"),
    (lambda rows: rows[0].update(y_true=1 - rows[0]["y_true"]), "incorrect OOF label"),
    (lambda rows: rows[0].update(y_true=True), "incorrect OOF label"),
    (lambda rows: rows[0].update(p_predicted=float("nan")), "Probability"),
    (lambda rows: rows[0].update(p_predicted=False), "Probability"),
    (lambda rows: rows[0].update(model_id="test_optimized"), "incorrect OOF model"),
    (lambda rows: rows[0].update(seq_num=[]), "unknown"),
    (lambda rows: rows[0].update(age_month=60), "invalid OOF record"),
])
def test_invalid_oof_with_aligned_second_model(oof, mutation, message):
    split, rows = oof
    other = [dict(row, model_id="test_optimized", p_predicted=1) for row in rows]
    validate_oof({"test_static": rows, "test_optimized": other}, split)
    mutated = deepcopy(rows)
    mutation(mutated)
    with pytest.raises(ValueError, match=message):
        validate_oof({"test_static": mutated, "test_optimized": other}, split)


def test_acceptance_140_children(tmp_path, monkeypatch):
    # Recreate the old default lookup to retain the original metadata_mode in the fingerprints.
    snapshot = tmp_path / "historical-repo"
    for source, relative in ((HISTORICAL_BANK, "content/question_bank.json"),
                             (HISTORICAL_PLANS, "web/src/setup/question-plans.json")):
        destination = snapshot / relative
        destination.parent.mkdir(parents=True)
        copyfile(source, destination)
    monkeypatch.setattr(cli, "_repository_root", lambda: snapshot)
    features, folds = pipeline(tmp_path, children=140)
    split = load_splits(features, folds)
    for field in ("child_count", "session_count"):
        assert split.report["dataset_summary"][field] == 140
    assert split.report["dataset_summary"]["response_count"] == 1400
    assert split.report["dataset_summary"]["correct_count"] == 791
    assert split.report["dataset_summary"]["incorrect_count"] == 609
    out = tmp_path / "accepted"
    full = replace(config(), budget="full", schema_version="t6-config-v4")
    run_training(features, folds, full, out, _test_registry=REGISTRY)
    report = read_json(out / "training_report.json")
    assert report["inputs"]["bank_version"] == "prototype-0.4.2"
    assert report["inputs"]["bank_fingerprint"] == "187acfb44350d83c6223682233595328f54fb23d8cec9bdcf579db3fb22d114f"
    assert report["inputs"]["plans_fingerprint"] == "6e890e4c819349b299118362b2ad3a97e8f259233cc38c5279e03a4bab0b4e69"
    assert report["inputs"]["feature_dataset_fingerprint"] == "67949c3f5917fe7a0f2bea25f3bbad23280c04b5ac97ec8b65d88b676a442616"
    assert report["inputs"]["split_fingerprint"] == "2ce3082ffc608710d111e1eba115c554abfa3bab9752b906733be93e93b7ec44"
    assert_legacy_split_identity(split, "3a6942dece4d2e880e37ecacc294a1747781bf23bab9d8f193f324023349bb14")
    assert report["inputs"]["formal_round1_eligible_sessions"] == 0
    assert report["inputs"]["formal_research_eligible"] is False
    assert report["run"]["actual_fold_count"] == 5 and report["run"]["test_only"] is True
    expected = {(row["session_id"], row["seq_num"], row["child_id"], row["test_fold"])
                for row in split.response_folds}
    for model_id in MODEL_IDS:
        rows = read_jsonl(out / model_id / "oof_predictions.jsonl")
        assert report["models"][model_id]["oof_count"] == len(rows) == 1400
        assert {(row["session_id"], row["seq_num"], row["child_id"], row["fold_id"]) for row in rows} == expected
        assert len(report["folds"][model_id]) == 5
        for fold in report["folds"][model_id]:
            assert (fold["train_child_count"], fold["test_child_count"]) == (112, 28)
            assert (fold["train_response_count"], fold["test_response_count"]) == (1120, 280)
    assert all(report["integrity"].values())
