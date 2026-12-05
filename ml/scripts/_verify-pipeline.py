"""Check synthetic engineering artifacts independently of the production ML package."""

import argparse
import hashlib
import json
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import stdev


DATASET_ID = "f04b8e3562fb5bb457f239c47d97dd06af5fb5921e609a5251a81cf284528bbc"
SPLIT_ID = "499bc82c052460cd578286c3c3b0c6bc3e4f897b5dfd62c5a63a3c52e33be567"
MODELS = {
    "logistic_regression", "per_level_irt", "per_level_mean", "random_forest",
    "xgboost_optimized", "xgboost_static",
}
TABLES = {"sequential_metrics.jsonl", "paired_comparisons.jsonl", "calibration_bins.jsonl",
          "probability_histogram.jsonl", "entity_summaries.jsonl"}
FILES = TABLES | {"evaluation_config.json", "evaluation_report.json", "manifest.json"}


def document(path):
    return json.loads(path.read_bytes())


def rows(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


def fingerprint(value):
    data = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def close(actual, expected):
    assert math.isclose(actual, expected, rel_tol=0, abs_tol=1e-12), (actual, expected)


def sha256(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def response_key(row):
    return row["session_id"], row["seq_num"]


def verify_dataset(root, children, seed):
    generated = root / "generated/round1.json"
    manifest = document(root / "generated/round1.manifest.json")
    bank = manifest["bank_version"]
    assert manifest["n_children"] == children and manifest["seed"] == seed
    assert manifest["source_kind"] == "synthetic" and manifest["metadata_mode"] == "current"
    assert manifest["input_sha256"] == sha256(generated)
    repo = Path(__file__).resolve().parents[2]
    for field, path in (("bank_sha256", "content/question_bank.json"),
                        ("plans_sha256", "web/src/setup/question-plans.json")):
        assert manifest[field] == sha256(repo / path), field
    source = document(generated)
    assert len(source["children"]) == len(source["sessions"]) == children
    assert {item["child_id"] for item in source["sessions"].values()} == source["children"].keys()
    assert all(set(item["responses"]) == {str(i) for i in range(1, 11)} for item in source["sessions"].values())
    expected = {(sid, int(seq)): (item["child_id"], row["is_correct"])
                for sid, item in source["sessions"].items() for seq, row in item["responses"].items()}
    responses = 10 * children
    correct = sum(label for _, label in expected.values())

    ingest, = document(root / "raw/ingestion_summary.json")
    assert ingest["sessions_read"] == children and ingest["responses_read"] == responses
    assert not ingest["responses_skipped"] and not ingest["input_failed"]
    quality = document(root / "clean/quality_report.json")
    assert quality["bank_fingerprints"].keys() == {bank} and quality["plan_versions"] == [bank]
    assert quality["children"]["valid"] == children
    assert quality["sessions"] == dict(read=children, valid=children, rejected=0, pending=0, deduplicated=0)
    assert quality["responses"]["valid"] == responses and quality["responses"]["read"] == responses
    assert quality["responses"]["correct"] == correct and quality["responses"]["incorrect"] == responses - correct
    assert quality["round1_eligible_sessions"] == children and quality["formal_round1_eligible_sessions"] == 0
    cleaned = rows(root / "clean/cleaned.jsonl")
    assert len(cleaned) == responses
    assert {response_key(row): (row["child_id"], row["is_correct"]) for row in cleaned} == expected
    structural = rows(root / "clean/structural_missing.jsonl")
    expected_structural = {"model_version": children, "order_in_round2": children}
    expected_structural.update(dict.fromkeys(
        ("p_predicted", "theta_before", "theta_after", "se_before", "se_after"), responses
    ))
    assert Counter(row["field"] for row in structural) == quality["structural_missing"] == expected_structural

    features = document(root / "features/feature_report.json")
    schema = document(root / "features/feature_schema.json")
    assert schema["schema_version"] == features["schema_version"] == "m2-v1"
    assert schema["historical_feature_count"] == 5
    assert features["feature_set_dimensions"] == {"static": 10, "optimized": 15}
    assert features["schema_fingerprint"] == fingerprint(schema)
    assert features["label_counts"] == {"correct": correct, "incorrect": responses - correct}
    assert features["feature_row_count"] == responses
    assert features["child_count"] == features["session_count"] == children
    items = rows(root / "features/features.jsonl")
    assert len(items) == responses
    assert {response_key(row): (row["child_id"], row["target"]["is_correct"]) for row in items} == expected
    for row in items:
        values = row["features"]
        assert values.keys() == set(schema["ordered_feature_names"])
        assert values["history_count"] == row["seq_num"] - 1
        nulls = {key for key, value in values.items() if value is None}
        assert nulls == (set(schema["nullable_fields"]) if row["seq_num"] == 1 else set())
    assert features["history_count_distribution"] == {str(i): children for i in range(10)}

    split = document(root / "folds/split_report.json")
    assert split["split_configuration"]["actual_n_splits"] == 5
    assert split["input_provenance"]["feature_dataset_fingerprint"] == features["feature_dataset_fingerprint"]
    children_rows = rows(root / "folds/child_folds.jsonl")
    response_rows = rows(root / "folds/response_folds.jsonl")
    child_folds = {row["child_id"]: row["test_fold"] for row in children_rows}
    assert len(children_rows) == len(child_folds) == children and child_folds.keys() == source["children"].keys()
    assert set(child_folds.values()) == set(range(5))
    assert len(response_rows) == responses and {response_key(row) for row in response_rows} == expected.keys()
    for row in response_rows:
        assert row["child_id"] == expected[response_key(row)][0]
        assert row["test_fold"] == child_folds[row["child_id"]]
    assert split["integrity_checks"] and all(split["integrity_checks"].values())
    for fold in split["folds"]:
        test_count = sum(value == fold["fold_id"] for value in child_folds.values())
        assert fold["test_child_count"] == test_count and fold["train_child_count"] == children - test_count
        assert fold["test_response_count"] == test_count * 10
        assert fold["train_response_count"] == (children - test_count) * 10
        assert fold["child_overlap_count"] == fold["response_overlap_count"] == 0

    if (bank, children, seed) == ("prototype-0.5.0", 140, 42):
        assert (correct, responses - correct) == (787, 613)
        assert all(row["features"]["n_options"] == 9 and row["features"]["type_hybrid"] == 0 for row in items)
        assert features["feature_dataset_fingerprint"] == DATASET_ID
        assert split["fingerprints"]["split_fingerprint"] == SPLIT_ID
        print("Standard dataset counts and golden feature/split fingerprints matched.")
    else:
        print("Dataset integrity verified with actual counts and fold assignments (nonstandard dataset).")


def check_manifest(path, report, training, features, split):
    manifest = document(path / "manifest.json")
    identity = manifest["semantic_identity"]
    assert {file.name for file in path.iterdir()} == FILES
    assert identity["dataset"]["feature_dataset_fingerprint"] == features["feature_dataset_fingerprint"]
    assert identity["dataset"]["bank_version"] == features["bank_version"]
    assert identity["split"] == split["fingerprints"]
    assert identity["training"]["training_run_fingerprint"] == training["training_run_fingerprint"]
    assert manifest["evaluation_run_fingerprint"] == fingerprint(identity) == report["evaluation_run_fingerprint"]
    assert manifest["artifact_raw_sha256"].keys() == FILES - {"manifest.json"}
    for name, digest in manifest["artifact_raw_sha256"].items():
        assert sha256(path / name) == digest, name
    assert manifest["tables"].keys() == TABLES
    for name in TABLES:
        items = rows(path / name)
        metadata = manifest["tables"][name]
        keys = [tuple(item[field] for field in metadata["primary_key"]) for item in items]
        assert keys == sorted(set(keys))
        assert fingerprint(items) == metadata["semantic_fingerprint"] == identity["table_semantic_fingerprints"][name]
        assert len(items) == metadata["row_count"]


def check_calibration(path, point):
    reliability, histogram = defaultdict(list), defaultdict(list)
    for name, groups in (("calibration_bins.jsonl", reliability), ("probability_histogram.jsonl", histogram)):
        for row in rows(path / name):
            groups[row["model_id"], row["scope"], row["scope_id"]].append(row)
    for (model, scope, scope_id, metric), row in point.items():
        assert (row["value"] is None) == bool(row["reason"])
        if metric != "ece":
            continue
        key = model, scope, scope_id
        bins, hist = reliability[key], histogram[key]
        n = row["row_count"]
        assert sum(entry["count"] for entry in bins) == sum(entry["count"] for entry in hist) == n
        assert len(hist) == 10 and all(entry["actual_bin_count"] == len(bins) for entry in bins)
        close(row["value"], math.fsum(
            entry["count"] * abs(entry["mean_predicted_probability"] - entry["observed_positive_rate"])
            for entry in bins
        ) / n)


def check_pairing(path, point, pair_count, scope_count, metric_count):
    comparisons = rows(path / "paired_comparisons.jsonl")
    assert len(comparisons) == pair_count * scope_count * metric_count
    assert len({(row["left_model_id"], row["right_model_id"]) for row in comparisons}) == pair_count
    for row in comparisons:
        key = (row["scope"], row["scope_id"], row["metric"])
        left, right = (point[row[f"{side}_model_id"], *key]["value"] for side in ("left", "right"))
        assert (left, right) == (row["left_value"], row["right_value"])
        if left is None or right is None:
            assert row["delta"] is None and row["reason"]
        else:
            close(row["delta"], left - right)


def check_model(train, model, point, summaries, metric_names, fold_count, expected):
    predictions = rows(train / model / "oof_predictions.jsonl")
    assert len(predictions) == len(expected)
    assert {response_key(row) for row in predictions} == expected.keys()
    scoped_predictions = defaultdict(list)
    for row in predictions:
        child, label, fold, level = expected[response_key(row)]
        assert (row["model_id"], row["child_id"], row["y_true"], row["fold_id"]) == (model, child, label, fold)
        probability = row["p_predicted"]
        assert math.isfinite(probability) and 0 <= probability <= 1
        for scope in (("pooled", None), ("fold", fold), ("level", level)):
            scoped_predictions[scope].append((label, probability))
    for (scope, scope_id), pairs in scoped_predictions.items():
        brier = math.fsum((label - probability) ** 2 for label, probability in pairs) / len(pairs)
        log_loss = -math.fsum(math.log(max(1e-6, min(1 - 1e-6, probability if label else 1 - probability)))
                              for label, probability in pairs) / len(pairs)
        close(point[model, scope, scope_id, "brier_score"]["value"], brier)
        close(point[model, scope, scope_id, "log_loss"]["value"], log_loss)
    for metric in metric_names:
        values = [point[model, "fold", fold, metric]["value"] for fold in range(fold_count)]
        valid = [value for value in values if value is not None]
        mean, sd = (summaries[model, metric, statistic] for statistic in ("mean", "sample_sd"))
        assert mean["valid_fold_count"] == sd["valid_fold_count"] == len(valid)
        assert mean["undefined_fold_count"] == sd["undefined_fold_count"] == fold_count - len(valid)
        if valid:
            close(mean["value"], math.fsum(valid) / len(valid))
        else:
            assert mean["value"] is None
        if len(valid) >= 2:
            close(sd["value"], stdev(valid))
        else:
            assert sd["value"] is None


def verify_evaluation(root, budget, path, *, subset=False):
    train = root / f"models-{budget}"
    training = document(train / "manifest.json")
    training_report = document(train / "training_report.json")
    features = document(root / "features/feature_report.json")
    split = document(root / "folds/split_report.json")
    report = document(path / "evaluation_report.json")
    check_manifest(path, report, training, features, split)
    assert training["feature_dataset_fingerprint"] == features["feature_dataset_fingerprint"]
    assert training["split_fingerprint"] == split["fingerprints"]["split_fingerprint"]
    for name, digest in training["artifact_raw_sha256"].items():
        assert sha256(train / name) == digest, name
    assert report["training_budget"] == report["evaluation_profile"] == budget
    assert report["status"] == "completed" and report["requested_scope_complete"]
    assert not report["formal_evaluation_eligible"] and not report["training_test_only"]
    assert not report["source_formal_research_eligible"]
    assert "research_protocol_pending_team_decisions" in report["eligibility_reasons"]
    fold_count = split["split_configuration"]["actual_n_splits"]
    count = features["response_count"]
    assert report["outer_fold_count"] == fold_count and report["verified_fold_model_count"] == len(MODELS) * fold_count
    assert report["verified_training_oof_count"] == len(MODELS) * count
    assert report["support"] == {key: split["dataset_summary"][key] for key in report["support"]}
    assert set(report["training_model_ids"]) == set(training_report["models"]) == MODELS
    assert document(train / "training_config.json")["schema_version"] == "t6-config-v5"
    assert training_report["integrity"] and all(training_report["integrity"].values())
    for model, folds in training_report["folds"].items():
        assert {fold["fold_id"] for fold in folds} == set(range(fold_count)) and len(folds) == fold_count, model
        assert all(fold["reload_verified"] and fold["reload_max_abs_probability_difference"] <=
                   fold["reload_absolute_tolerance"] for fold in folds), model

    models = report["model_ids"]
    if subset:
        assert models == ["per_level_mean"] and not report["six_model_coverage"]
        assert len(report["unrequested_comparisons"]) == 10
        full = document(root / f"evaluation-{budget}/evaluation_report.json")
        assert report["evaluation_run_fingerprint"] != full["evaluation_run_fingerprint"]
        assert document(path / "manifest.json")["semantic_identity"]["evaluation_configuration"]["models"] == models
    else:
        assert set(models) == MODELS and len(models) == len(MODELS) and report["six_model_coverage"]
        assert not report["unrequested_comparisons"]
    assert report["xgboost_shared_policy_verified"]
    assert report["evaluated_oof_count"] == len(models) * count
    assert report["oof_count_by_model"] == dict.fromkeys(models, count)
    fold_by_key = {response_key(row): row["test_fold"] for row in rows(root / "folds/response_folds.jsonl")}
    expected = {response_key(row): (row["child_id"], row["target"]["is_correct"], fold_by_key[response_key(row)],
                                    row["features"]["question_difficulty"])
                for row in rows(root / "features/features.jsonl")}

    point, summaries = {}, {}
    for row in rows(path / "sequential_metrics.jsonl"):
        if row["statistic"] == "point":
            point[row["model_id"], row["scope"], row["scope_id"], row["metric"]] = row
        else:
            summaries[row["model_id"], row["metric"], row["statistic"]] = row
    metrics = report["metric_definitions"]
    scope_count = 1 + fold_count + 5
    assert len(point) == len(models) * scope_count * len(metrics)
    assert len(summaries) == len(models) * len(metrics) * 2
    check_calibration(path, point)
    check_pairing(path, point, 0 if subset else 10, scope_count, len(metrics))
    assert len(rows(path / "entity_summaries.jsonl")) == len(models) * (features["child_count"] + features["session_count"])
    for model in models:
        check_model(train, model, point, summaries, metrics, fold_count, expected)
    identity = ", ".join(models) if subset else "all six requested models"
    print(f"Verified {identity}: bound artifacts, OOF alignment, calibration counts, and independent metrics.")


def verify_repeat(original, repeated):
    assert {path.name for path in repeated.iterdir()} == FILES
    for name in FILES:
        assert (original / name).read_bytes() == (repeated / name).read_bytes(), name


def main():
    if sys.flags.optimize:
        raise SystemExit("Run the artifact verifier without Python optimization to enable integrity checks.")
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    dataset = commands.add_parser("dataset")
    dataset.add_argument("root", type=Path)
    dataset.add_argument("children", type=int)
    dataset.add_argument("seed", type=int)
    for name in ("evaluation", "subset"):
        evaluation = commands.add_parser(name)
        evaluation.add_argument("root", type=Path)
        evaluation.add_argument("budget", choices=("full", "smoke"))
        evaluation.add_argument("path", type=Path)
    repeat = commands.add_parser("repeat")
    repeat.add_argument("original", type=Path)
    repeat.add_argument("repeated", type=Path)
    args = parser.parse_args()
    if args.command == "dataset":
        verify_dataset(args.root, args.children, args.seed)
    elif args.command == "repeat":
        verify_repeat(args.original, args.repeated)
    else:
        verify_evaluation(args.root, args.budget, args.path, subset=args.command == "subset")


if __name__ == "__main__":
    main()
