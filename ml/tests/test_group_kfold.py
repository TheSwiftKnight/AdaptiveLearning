"""Portable group priority, balanced folds, and saved legacy assignments."""

from collections import Counter

import numpy as np
import pytest

from adaptive_ml.data.group_kfold import ALGORITHM, LEGACY_ALGORITHM, PortableGroupKFold
from adaptive_ml.data.ingest import canonical, fingerprint
from adaptive_ml.data.split import _assemble, build_splits, load_splits
from adaptive_ml.experiments.search import inner_partitions
from adaptive_ml.features.artifacts import load_feature_dataset
from test_split import _pipeline


def assert_legacy_split_identity(split, expected):
    """Retain the original Golden while separately binding the new algorithm ID."""
    report = split.report
    config = {**report["split_configuration"], "algorithm": LEGACY_ALGORITHM}
    provenance = {key: value for key, value in report["input_provenance"].items()
                  if key != "input_artifact_sha256"}
    identity = {"input_provenance": provenance, "split_configuration": config,
                **{key: value for key, value in report["fingerprints"].items() if key != "split_fingerprint"}}
    assert fingerprint(identity) == expected


def assignments(groups, count):
    result = {}
    seen = set()
    for fold, (train, test) in enumerate(PortableGroupKFold(count).split(np.zeros(len(groups)), groups=groups)):
        assert not set(train) & set(test)
        assert set(train) | set(test) == set(range(len(groups)))
        assert not {groups[i] for i in train} & {groups[i] for i in test}
        assert not seen & set(test)
        seen.update(test)
        for index in test:
            assert result.setdefault(groups[index], fold) == fold
    assert seen == set(range(len(groups)))
    return result


@pytest.mark.parametrize("reorder", ["original", "reverse", "shuffle"])
def test_equal_counts_have_explicit_group_and_fold_ties(reorder):
    groups = np.repeat(list("ABCDEFGH"), 10)
    if reorder == "reverse":
        groups = groups[::-1]
    elif reorder == "shuffle":
        groups = np.random.default_rng(42).permutation(groups)
    assert assignments(groups, 3) == {"A": 1, "B": 0, "C": 2, "D": 1,
                                      "E": 0, "F": 2, "G": 1, "H": 0}


def test_unequal_counts_balance_weights_before_group_ids():
    groups = list("AAAAABBBBCCCCDDE")
    expected = {"A": 0, "C": 1, "B": 2, "D": 1, "E": 2}
    assert assignments(groups, 3) == expected
    assert assignments(groups[::-1], 3) == expected
    assert Counter(expected[group] for group in groups) == {0: 5, 1: 6, 2: 5}


@pytest.mark.parametrize("groups,count", [(None, 2), (["A", "A"], 2), (["A", "B"], 1)])
def test_invalid_group_split_is_rejected(groups, count):
    with pytest.raises(ValueError):
        list(PortableGroupKFold(count).split([0, 0], groups=groups))


def test_inner_and_outer_use_identical_portable_policy(tmp_path):
    features = _pipeline(tmp_path, children=8)
    dataset = load_feature_dataset(features)
    outer = build_splits(features, mode="smoke", n_splits=3)
    partitions, binding = inner_partitions(dataset.rows, 3)
    assert outer.report["split_configuration"]["algorithm"] == binding["algorithm"] == ALGORITHM
    assert {row["child_id"]: row["test_fold"] for row in outer.child_folds} == {
        row["child_id"]: row["validation_fold"] for row in binding["child_assignments"]}
    for fold, part in enumerate(partitions):
        assert {dataset.rows[i]["child_id"] for i in part.validation} == outer.get_fold(fold).test_children


def test_saved_legacy_split_keeps_identity_without_repartition(tmp_path, monkeypatch):
    features = _pipeline(tmp_path, children=8)
    dataset = load_feature_dataset(features)
    current = build_splits(features)
    configuration = {**current.report["split_configuration"], "algorithm": LEGACY_ALGORITHM}
    # A saved legacy artifact may contain any validated child-grouped assignment.
    # Use a rotated assignment to ensure the loader does not regenerate the new one.
    children = [{**row, "test_fold": (row["test_fold"] + 1) % 5} for row in current.child_folds]
    responses = [{**row, "test_fold": (row["test_fold"] + 1) % 5} for row in current.response_folds]
    legacy = _assemble(dataset, children, responses, configuration, dataset.raw_sha256)
    saved = tmp_path / "legacy"
    saved.mkdir()
    for name, rows in (("child_folds", legacy.child_folds), ("response_folds", legacy.response_folds)):
        (saved / f"{name}.jsonl").write_bytes(b"".join(canonical(row) + b"\n" for row in rows))
    (saved / "split_report.json").write_bytes(canonical(legacy.report) + b"\n")

    def forbidden(*args, **kwargs):
        pytest.fail("loading saved folds attempted to repartition")

    monkeypatch.setattr(PortableGroupKFold, "split", forbidden)
    restored = load_splits(features, saved)
    assert restored.report == legacy.report
    assert restored.child_folds != current.child_folds
    assert restored.report["fingerprints"]["split_fingerprint"] != current.report["fingerprints"]["split_fingerprint"]


def test_unknown_split_algorithm_is_rejected(tmp_path):
    features = _pipeline(tmp_path, children=8)
    result = build_splits(features)
    from adaptive_ml.data.split import _configuration

    with pytest.raises(ValueError, match="Invalid split algorithm"):
        _configuration("formal", 5, 8, result.report["split_configuration"]["scikit_learn_version"], "unknown")
