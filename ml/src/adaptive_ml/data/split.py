"""Build and reuse dataset-bound outer folds grouped by child."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from statistics import mean
from typing import NamedTuple

from ..features.artifacts import FeatureDataset, load_feature_dataset, response_key
from ..features.dataset import _digest, _require, read_artifacts
from ..features.schema import QUESTION_TYPES
from .ingest import EXPECTED_SEQ, fingerprint
from .group_kfold import ALGORITHM, LEGACY_ALGORITHM, PortableGroupKFold


FOLD_FILES = ("child_folds.jsonl", "response_folds.jsonl", "split_report.json")
GROUPING_KEY = "child_id"


class FoldPartition(NamedTuple):
    train_records: tuple[dict, ...]
    test_records: tuple[dict, ...]
    train_children: frozenset[str]
    test_children: frozenset[str]


@dataclass(frozen=True)
class SplitResult:
    child_folds: tuple[dict, ...]
    response_folds: tuple[dict, ...]
    report: dict
    _partitions: tuple[FoldPartition, ...]
    feature_raw_sha256: dict[str, str]
    fold_raw_sha256: dict[str, str] | None = None

    def get_fold(self, fold_id: int) -> FoldPartition:
        """Return the records and child IDs for a zero-based outer fold."""
        _require(type(fold_id) is int and 0 <= fold_id < len(self._partitions), "Invalid fold_id")
        return self._partitions[fold_id]


def _configuration(mode, n_splits, child_count, sklearn_version, algorithm=ALGORITHM):
    _require(algorithm in (ALGORITHM, LEGACY_ALGORITHM), "Invalid split algorithm")
    _require(mode in ("formal", "smoke"), "Split mode must be formal or smoke")
    if mode == "formal":
        _require(type(n_splits) is int and n_splits == 5, "Formal mode requires n_splits=5")
        _require(child_count >= 5, "Formal mode requires at least five unique children")
    else:
        _require(type(n_splits) is int and 2 <= n_splits <= 5, "Smoke n_splits must be from 2 to 5")
        _require(child_count >= 2, "Smoke mode requires at least two unique children")
    actual = min(n_splits, child_count)
    return {
        "split_mode": mode, "requested_n_splits": n_splits, "actual_n_splits": actual,
        "adjustment_reason": "requested_n_splits_exceeds_unique_child_count" if actual < n_splits else None,
        "formal_protocol": mode == "formal", "grouping_key": GROUPING_KEY, "algorithm": algorithm,
        "shuffle": False, "random_state": None, "scikit_learn_version": sklearn_version,
        "fold_index_convention": "zero_based",
    }


def _assign(dataset, config):
    rows = dataset.rows
    groups = [row[GROUPING_KEY] for row in rows]
    fold_count = config["actual_n_splits"]
    splitter = PortableGroupKFold(n_splits=fold_count)
    all_indices = set(range(len(rows)))
    assignments = {}
    for fold_id, (train, test) in enumerate(splitter.split(range(len(rows)), groups=groups)):
        train_indices, test_indices = set(train), set(test)
        _require(not train_indices & test_indices and train_indices | test_indices == all_indices,
                 "GroupKFold produced an invalid train/test partition")
        _require(not assignments.keys() & test_indices, "GroupKFold assigned test responses more than once")
        assignments.update((index, fold_id) for index in test_indices)
    _require(assignments.keys() == all_indices, "GroupKFold did not cover every response")
    child_map = {}
    responses = []
    for index, row in enumerate(rows):
        child, fold = groups[index], assignments[index]
        _require(child_map.setdefault(child, fold) == fold, "GroupKFold split a child across test folds")
        responses.append({"session_id": row["session_id"], "seq_num": row["seq_num"],
                          GROUPING_KEY: child, "test_fold": fold})
    children = [{GROUPING_KEY: child, "test_fold": fold} for child, fold in sorted(child_map.items())]
    return children, responses


def _assignment_map(assignments, fields, identity, expected, fold_count):
    result = {}
    for row in assignments:
        _require(row.keys() == fields, "Invalid fold assignment fields")
        fold = row["test_fold"]
        _require(type(fold) is int and fold in range(fold_count), "Invalid assignment test_fold")
        if "seq_num" in row:
            _require(isinstance(row["session_id"], str) and type(row["seq_num"]) is int
                     and row["seq_num"] in EXPECTED_SEQ, "Invalid response assignment key")
        _require(isinstance(row[GROUPING_KEY], str), "Invalid child_id in fold assignment")
        key = identity(row)
        _require(key in expected and key not in result, "Unknown or duplicate fold assignment key")
        result[key] = row
    _require(result.keys() == expected, "Missing fold assignment keys")
    return result


def _partition_summary(records, children, name):
    correct = sum(row["target"]["is_correct"] for row in records)
    incorrect = len(records) - correct
    difficulty = Counter(row["features"]["question_difficulty"] for row in records)
    types = Counter(row["question_type"] for row in records)
    ages = [row["features"]["age_month"] for row in records]
    levels = sorted(set(range(1, 6)) | difficulty.keys())
    warnings = []
    if not correct or not incorrect:
        warnings.append(f"{name}: single-class labels ({'correct' if correct else 'incorrect'})")
    missing = [str(level) for level in range(1, 6) if not difficulty[level]]
    if missing:
        warnings.append(f"{name}: missing difficulty levels {', '.join(missing)}")
    return {
        f"{name}_child_count": len(children),
        f"{name}_session_count": len({row["session_id"] for row in records}),
        f"{name}_response_count": len(records),
        f"{name}_correct_count": correct, f"{name}_incorrect_count": incorrect,
        f"{name}_label_distribution": {"correct": correct, "incorrect": incorrect, "correct_rate": correct / len(records)},
        f"{name}_difficulty_distribution": {str(level): difficulty[level] for level in levels},
        f"{name}_question_type_distribution": {kind: types[kind] for kind in QUESTION_TYPES},
        f"{name}_age_distribution": {"unit": "responses", "counts": dict(Counter(map(str, ages))),
                                     "min": min(ages), "max": max(ages), "mean": mean(ages)},
    }, warnings


def _partitions(rows, children, responses, fold_count):
    partitions, summaries = [], []
    all_keys = responses.keys()
    tested = set()
    for fold in range(fold_count):
        test = tuple(row for row in rows if responses[response_key(row)]["test_fold"] == fold)
        train = tuple(row for row in rows if responses[response_key(row)]["test_fold"] != fold)
        test_children = frozenset(row[GROUPING_KEY] for row in test)
        train_children = frozenset(row[GROUPING_KEY] for row in train)
        test_keys, train_keys = {response_key(row) for row in test}, {response_key(row) for row in train}
        child_overlap = len(train_children & test_children)
        response_overlap = len(train_keys & test_keys)
        _require(bool(train and test), "Empty train or test fold")
        _require(not child_overlap and train_children | test_children == children.keys(), "Invalid child partition")
        _require(not response_overlap and train_keys | test_keys == all_keys, "Invalid response partition")
        _require(not tested & test_keys, "Test folds overlap")
        tested.update(test_keys)
        partitions.append(FoldPartition(train, test, train_children, test_children))
        train_summary, train_warnings = _partition_summary(train, train_children, "train")
        test_summary, test_warnings = _partition_summary(test, test_children, "test")
        summaries.append({"fold_id": fold, **train_summary, **test_summary, "child_overlap_count": child_overlap,
                          "response_overlap_count": response_overlap, "warnings": train_warnings + test_warnings})
    _require(tested == all_keys, "Test folds do not cover all responses")
    return tuple(partitions), summaries


def _assemble(dataset: FeatureDataset, child_rows, response_rows, config, input_hashes,
              fold_hashes=None) -> SplitResult:
    fold_count = config["actual_n_splits"]
    children = _assignment_map(child_rows, {GROUPING_KEY, "test_fold"}, lambda row: row[GROUPING_KEY],
                               {row[GROUPING_KEY] for row in dataset.rows}, fold_count)
    responses = _assignment_map(response_rows, {"session_id", "seq_num", GROUPING_KEY, "test_fold"}, response_key,
                                {response_key(row) for row in dataset.rows}, fold_count)
    for row in dataset.rows:
        response = responses[response_key(row)]
        child = row[GROUPING_KEY]
        _require(response[GROUPING_KEY] == child and response["test_fold"] == children[child]["test_fold"],
                 "Inconsistent child and response fold assignments")
    child_folds = tuple(children[child] for child in sorted(children))
    response_folds = tuple(responses[response_key(row)] for row in dataset.rows)
    partitions, summaries = _partitions(dataset.rows, children, responses, fold_count)
    assignment_hashes = {"child_assignment_fingerprint": fingerprint(child_folds),
                         "response_assignment_fingerprint": fingerprint(response_folds)}
    split_hash = fingerprint({"input_provenance": dataset.provenance, "split_configuration": config, **assignment_hashes})
    report = {
        "split_configuration": config,
        "input_provenance": {**dataset.provenance, "input_artifact_sha256": input_hashes},
        "dataset_summary": {**dataset.summary, "child_assignment_count": len(children),
                            "response_assignment_count": len(responses)},
        "folds": summaries,
        "integrity_checks": {"every_child_assigned_exactly_once": True, "every_response_assigned_exactly_once": True,
                             "child_response_assignment_consistency": True, "no_train_test_child_overlap": True,
                             "no_train_test_response_overlap": True, "complete_train_test_partition": True,
                             "complete_out_of_fold_coverage": True},
        "fingerprints": {**assignment_hashes, "split_fingerprint": split_hash},
    }
    return SplitResult(child_folds, response_folds, report, partitions, dataset.raw_sha256, fold_hashes)


def build_splits(
    input_dir: str | Path, *, mode: str = "formal", n_splits: int = 5,
    current_metadata: tuple[Path, Path] | None = None,
) -> SplitResult:
    """Verify T4 input and build one set of outer folds in memory."""
    try:
        from sklearn import __version__ as sklearn_version
    except ImportError as error:
        raise ValueError("scikit-learn is required; reinstall adaptive-ml to install its runtime dependencies") from error
    dataset = load_feature_dataset(input_dir, current_metadata=current_metadata)
    config = _configuration(mode, n_splits, dataset.summary["child_count"], sklearn_version)
    children, responses = _assign(dataset, config)
    return _assemble(dataset, children, responses, config, dataset.raw_sha256)


def load_splits(
    input_dir: str | Path, folds_dir: str | Path, *, current_metadata: tuple[Path, Path] | None = None,
) -> SplitResult:
    """Verify saved assignments and return fold membership without rerunning GroupKFold."""
    dataset = load_feature_dataset(input_dir, current_metadata=current_metadata)
    artifacts, fold_hashes = read_artifacts(Path(folds_dir), FOLD_FILES)
    children, responses, report = (artifacts[name] for name in FOLD_FILES)
    config, provenance = report.get("split_configuration"), report.get("input_provenance")
    _require(isinstance(config, dict) and isinstance(provenance, dict), "Invalid split report structure")
    _require(all(provenance.get(key) == value for key, value in dataset.provenance.items()),
             "Fold assignments do not match the T4 dataset identity")
    version = config.get("scikit_learn_version")
    _require(isinstance(version, str) and version.strip(), "Missing scikit-learn version in split report")
    expected = _configuration(config.get("split_mode"), config.get("requested_n_splits"),
                              dataset.summary["child_count"], version, config.get("algorithm"))
    _require(fingerprint(config) == fingerprint(expected), "Invalid split configuration")
    # Preserve build-time byte hashes. Semantic identity also accepts reordered JSONL and CRLF.
    input_hashes = provenance.get("input_artifact_sha256")
    _require(isinstance(input_hashes, dict) and input_hashes.keys() == dataset.raw_sha256.keys()
             and all(_digest(digest) for digest in input_hashes.values()), "Invalid split input artifact hashes")
    result = _assemble(dataset, children, responses, expected, input_hashes, fold_hashes)
    _require(result.report["fingerprints"] == report.get("fingerprints"), "Fold assignment or split fingerprint mismatch")
    _require(fingerprint(result.report) == fingerprint(report), "Split report disagrees with validated assignments")
    return result
