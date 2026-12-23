"""Check engineering artifacts independently of the production ML package."""

import argparse
import csv
import hashlib
import json
import math
import subprocess
import sys
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from pathlib import Path
from statistics import pstdev, stdev
from xml.etree import ElementTree


DATASET_ID = "f04b8e3562fb5bb457f239c47d97dd06af5fb5921e609a5251a81cf284528bbc"
SPLIT_ID = "afddb680c002846ee7397e5cf80dc3a18c2a948aedfb0b48ef058367b313cd13"
MODELS = {
    "logistic_regression", "per_level_irt", "per_level_mean", "random_forest",
    "xgboost_optimized", "xgboost_static",
}
TABLES = {"sequential_metrics.jsonl", "paired_comparisons.jsonl", "calibration_bins.jsonl",
          "probability_histogram.jsonl", "entity_summaries.jsonl",
          "cold_start_predictions.jsonl", "cold_start_metrics.jsonl", "bootstrap_intervals.jsonl",
          "calibration_intervals.jsonl"}
FILES = TABLES | {"evaluation_config.json", "evaluation_report.json", "manifest.json"}
REPORT_TABLES = {"sequential_metrics", "paired_comparisons", "probability_histogram", "cold_start_metrics",
                 "bootstrap_intervals", "calibration_intervals"}
PREFIXES = (0, 3, 5)
SEQUENCES = tuple(range(6, 11))
STATIC_MODELS = {"per_level_mean", "xgboost_static"}
METRICS = {"accuracy", "brier_score", "log_loss", "roc_auc", "ece", "calibration_intercept", "calibration_slope"}
COLD_START_KEYS = {
    "cold_start_predictions.jsonl": ["scenario", "k", "model_id", "session_id", "seq_num"],
    "cold_start_metrics.jsonl": ["scenario", "k", "scope", "scope_id", "model_id", "metric", "statistic"],
}
BOOTSTRAP_KEYS = {
    "bootstrap_intervals.jsonl": ["scenario", "k", "scope", "scope_id", "model_id", "comparison",
                                  "reference_model_id", "reference_k", "metric"],
    "calibration_intervals.jsonl": ["scenario", "k", "scope", "scope_id", "model_id", "bin_id"],
}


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
    assert identity["implementation_version"] == "t7-both-v2"
    assert identity["dataset"]["feature_dataset_fingerprint"] == features["feature_dataset_fingerprint"]
    assert identity["dataset"]["bank_version"] == features["bank_version"]
    assert identity["split"] == split["fingerprints"]
    assert identity["training"]["training_run_fingerprint"] == training["training_run_fingerprint"]
    assert manifest["evaluation_run_fingerprint"] == fingerprint(identity) == report["evaluation_run_fingerprint"]
    config = document(path / "evaluation_config.json")
    assert config["mode"] == report["mode"] == "both" and config["purpose"] == report["training_purpose"]
    assert config["cold_start_policy"] == {
        "prefix_lengths": list(PREFIXES), "target_sequences": list(SEQUENCES), "sequence_reliability_bins": 5,
    }
    assert config["models"] == report["model_ids"]
    assert config["bootstrap_policy"] == {
        "unit": "child_id", "replacement": True, "rng": "PCG64", "seed": 42,
        "replicates": 1000 if report["evaluation_profile"] == "full" else 50,
        "percentiles": [2.5, 97.5], "percentile_method": "linear", "calibration_bin_boundaries": "fixed_original",
    }
    assert config == identity["evaluation_configuration"]
    assert fingerprint(config) == identity["evaluation_configuration_fingerprint"]
    assert manifest["artifact_raw_sha256"].keys() == FILES - {"manifest.json"} | report_files(path, report["model_ids"])
    assert relative_files(path) == manifest["artifact_raw_sha256"].keys() | {"manifest.json"}
    for name, digest in manifest["artifact_raw_sha256"].items():
        assert sha256(path / name) == digest, name
    assert manifest["tables"].keys() == TABLES
    for name in TABLES:
        items = rows(path / name)
        metadata = manifest["tables"][name]
        expected_keys = COLD_START_KEYS | BOOTSTRAP_KEYS
        if name in expected_keys:
            assert metadata["primary_key"] == expected_keys[name]
        keys = [tuple(item[field] for field in metadata["primary_key"]) for item in items]
        assert keys == sorted(set(keys))
        assert fingerprint(items) == metadata["semantic_fingerprint"] == identity["table_semantic_fingerprints"][name]
        assert len(items) == metadata["row_count"]


def relative_files(path):
    return {file.relative_to(path).as_posix() for file in path.rglob("*") if file.is_file()}


def report_files(path, models):
    figures = {"calibration-pooled", "sequential-brier", "cold-start-brier"}
    figures.update(f"calibration-level-{level}" for level in range(1, 6))
    figures.update(f"{kind}-{model}" for model in models for kind in ("calibration", "distribution"))
    if rows(path / "paired_comparisons.jsonl"):
        figures.add("paired-brier")
    return ({"report/index.html"} | {f"report/tables/{name}.csv" for name in REPORT_TABLES | {"data_summary"}}
            | {f"report/figures/{name}.svg" for name in figures})


def check_interval(row, replicates):
    count = row["valid_replicates"]
    assert type(count) is int and 0 <= count <= replicates
    assert row["replicate_count"] == replicates and row["undefined_replicates"] == replicates - count
    low, high = row["ci_lower"], row["ci_upper"]
    if count:
        assert math.isfinite(low) and math.isfinite(high) and low <= high and row["ci_reason"] is None
    else:
        assert low is None and high is None and row["ci_reason"] == "no_defined_replicates"


def check_bootstrap(path, report, models):
    config = document(path / "evaluation_config.json")["bootstrap_policy"]
    replicates = config["replicates"]
    points = {(r["k"], r["model_id"], r["metric"]): r
              for name in ("sequential_metrics.jsonl", "cold_start_metrics.jsonl")
              for r in rows(path / name) if r["scope"] == "pooled"}
    pairs = {(r["left_model_id"], r["right_model_id"], r["metric"]): r
             for r in rows(path / "paired_comparisons.jsonl") if r["scope"] == "pooled"}
    intervals = rows(path / "bootstrap_intervals.jsonl")
    calibration = rows(path / "calibration_intervals.jsonl")
    assert report["bootstrap"] == {**config, "interval_row_count": len(intervals),
                                  "calibration_interval_row_count": len(calibration)}
    expected = {(k, model, metric, "model_metric", None, None) for k, model, metric in points}
    expected.update((k, model, metric, "model_pair", ref, k)
                    for model, ref, metric in pairs for k in (None, *PREFIXES))
    expected.update((k, model, metric, "prefix_pair", model, ref)
                    for ref in PREFIXES for k in PREFIXES if k > ref for model in models for metric in METRICS)
    actual = set()
    support = ("row_count", "child_count", "session_count", "positive_count", "negative_count")
    for row in intervals:
        check_interval(row, replicates)
        k, model, metric = (row[key] for key in ("k", "model_id", "metric"))
        kind, ref, ref_k = (row[key] for key in ("comparison", "reference_model_id", "reference_k"))
        actual.add((k, model, metric, kind, ref, ref_k))
        point = points[k, model, metric]
        assert row["scope"] == "pooled" and row["scope_id"] is None and row["scenario"] == point["scenario"]
        assert all(row[field] == point[field] for field in support)
        assert row["left_value"] == point["value"]
        if kind == "model_metric":
            assert row["point_estimate"] == point["value"] and row["reason"] == point["reason"]
            assert row["right_value"] is None
        else:
            right = points[ref_k, ref, metric]
            assert row["right_value"] == right["value"]
            reasons = [f"{side}:{item['reason']}" for side, item in (("left", point), ("right", right)) if item["reason"]]
            assert row["reason"] == (",".join(reasons) or None)
            assert row["point_estimate"] == (None if reasons else point["value"] - right["value"])
        if kind == "prefix_pair" and model in STATIC_MODELS and row["valid_replicates"]:
            assert (row["ci_lower"], row["ci_upper"]) == (0, 0)
    assert actual == expected and len(intervals) == len(expected)
    for original, interval in zip(rows(path / "calibration_bins.jsonl"), calibration, strict=True):
        check_interval(interval, replicates)
        assert all(interval[key] == value for key, value in original.items())
        if interval["ci_lower"] is not None:
            assert 0 <= interval["ci_lower"] <= interval["ci_upper"] <= 1


def check_presentation(path, report):
    assert report["presentation"] == {"version": "t7-report-v1", "entrypoint": "report/index.html"}
    directory = path / "report"
    page = (directory / "index.html").read_text(encoding="utf-8")
    assert "https://" not in page and "<script" not in page
    for name in REPORT_TABLES:
        relative = f"tables/{name}.csv"
        assert f'href="{relative}"' in page
        with (directory / relative).open(encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            assert not {"child_id", "session_id"}.intersection(reader.fieldnames)
            expected = [{field: "" if row[field] is None else str(row[field]) for field in reader.fieldnames}
                        for row in rows(path / f"{name}.jsonl")]
            assert list(reader) == expected
    with (directory / "tables/data_summary.csv").open(encoding="utf-8", newline="") as stream:
        summary = {row["field"]: row["value"] for row in csv.DictReader(stream)}
        assert summary["Evaluation fingerprint"] == report["evaluation_run_fingerprint"]
        assert summary["Child count"] == str(report["support"]["child_count"])
    for figure in (directory / "figures").glob("*.svg"):
        assert f'src="figures/{figure.name}"' in page
        assert ElementTree.parse(figure).getroot().tag == "{http://www.w3.org/2000/svg}svg"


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
        if n:
            close(row["value"], math.fsum(
                entry["count"] * abs(entry["mean_predicted_probability"] - entry["observed_positive_rate"])
                for entry in bins
            ) / n)
        else:
            assert row["value"] is None and row["reason"] == "empty_subset"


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


def check_losses(metrics, pairs):
    probabilities, labels = zip(*pairs, strict=True)
    clipped = [max(1e-6, min(1 - 1e-6, p)) for p in probabilities]
    close(metrics["brier_score"]["value"], math.fsum((p - y) ** 2 for p, y in pairs) / len(pairs))
    close(metrics["log_loss"]["value"], -math.fsum(
        math.log(p) if y else math.log1p(-p) for p, y in zip(clipped, labels, strict=True)
    ) / len(pairs))
    return clipped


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
            scoped_predictions[scope].append((probability, label))
    for (scope, scope_id), pairs in scoped_predictions.items():
        check_losses({metric: point[model, scope, scope_id, metric] for metric in ("brier_score", "log_loss")}, pairs)
    check_fold_summaries(model, point, summaries, metric_names, fold_count)


def check_fold_summaries(model, point, summaries, metric_names, fold_count):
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


def support(records):
    positive = sum(row["y_true"] for row in records)
    return {"row_count": len(records), "child_count": len({row["child_id"] for row in records}),
            "session_count": len({row["session_id"] for row in records}), "positive_count": positive,
            "negative_count": len(records) - positive}


def check_cold_metrics(metrics, records, bins):
    counts = support(records)
    for row in metrics.values():
        assert all(row[key] == value for key, value in counts.items())
        assert row["valid_fold_count"] is None and row["undefined_fold_count"] is None
        assert (row["value"] is None) == bool(row["reason"])
    n = len(records)
    if not n:
        assert all(row["reason"] == "empty_subset" for row in metrics.values())
        return

    pairs = sorted((row["p_predicted"], row["y_true"]) for row in records)
    probabilities, labels = zip(*pairs, strict=True)
    clipped = check_losses(metrics, pairs)
    close(metrics["accuracy"]["value"], sum((p >= .5) == y for p, y in pairs) / n)

    cuts = {probabilities[(i * n + bins - 1) // bins - 1] for i in range(1, bins)}
    bounds = [0, *(bisect_right(probabilities, cut) for cut in sorted(cuts - {probabilities[-1]})), n]
    close(metrics["ece"]["value"], math.fsum(
        abs(math.fsum(probabilities[start:end]) - sum(labels[start:end]))
        for start, end in zip(bounds, bounds[1:])
    ) / n)

    positive = [p for p, y in pairs if y]
    negative = [p for p, y in pairs if not y]
    auc = metrics["roc_auc"]
    if positive and negative:
        mann_whitney = sum(bisect_left(negative, p) + bisect_right(negative, p) for p in positive)
        close(auc["value"], mann_whitney / (2 * len(positive) * len(negative)))
    else:
        assert auc["reason"] == "single_class"

    intercept, slope = (metrics[f"calibration_{term}"] for term in ("intercept", "slope"))
    assert intercept["reason"] == slope["reason"]
    if not positive or not negative:
        assert intercept["reason"] == "single_class"
        return
    logits = [math.log(p) - math.log1p(-p) for p in clipped]
    if logits[0] == logits[-1]:
        assert intercept["reason"] == "constant_logit"
        return
    zeros = [x for x, y in zip(logits, labels, strict=True) if not y]
    ones = [x for x, y in zip(logits, labels, strict=True) if y]
    gap = max(min(ones) - max(zeros), min(zeros) - max(ones))
    if gap >= 0:
        assert intercept["reason"] == ("complete_separation" if gap > 0 else "quasi_complete_separation")
        return
    if intercept["value"] is None:
        assert intercept["reason"] in {"rank_deficient", "optimizer_failure", "non_finite_estimates"}
        return
    alpha, beta = intercept["value"], slope["value"]
    assert math.isfinite(alpha) and math.isfinite(beta)
    center, scale = math.fsum(logits) / n, pstdev(logits)
    residuals = []
    for x, y in zip(logits, labels, strict=True):
        z = alpha + beta * x
        exp = math.exp(-abs(z))
        fitted = 1 / (1 + exp) if z >= 0 else exp / (1 + exp)
        residuals.append(fitted - y)
    assert abs(math.fsum(residuals) / n) <= 1.01e-10
    assert abs(math.fsum(r * (x - center) / scale for r, x in zip(residuals, logits, strict=True)) / n) <= 1.01e-10


def check_cold_start(path, report, models, fold_count, expected):
    targets = {key: value for key, value in expected.items() if key[1] in SEQUENCES}
    assert len(targets) == len({session for session, _ in expected}) * len(SEQUENCES)
    groups = {(k, model): {} for k in PREFIXES for model in models}
    for row in rows(path / "cold_start_predictions.jsonl"):
        key = response_key(row)
        group = groups[row["k"], row["model_id"]]
        assert row["scenario"] == "cold-start" and key not in group
        child, label, fold, level = targets[key]
        assert (row["child_id"], row["y_true"], row["fold_id"], row["level"]) == (child, label, fold, level)
        p = row["p_predicted"]
        assert type(p) in (int, float) and math.isfinite(p) and 0 <= p <= 1
        theta, se = row["theta_before"], row["se_before"]
        if row["model_id"] == "per_level_irt":
            assert math.isfinite(theta) and math.isfinite(se) and se >= 0
            if row["k"] == 0:
                assert (theta, se) == (0, 1)
        else:
            assert (theta, se) == (None, None)
        group[key] = row
    assert all(group.keys() == targets.keys() for group in groups.values())
    for model in STATIC_MODELS.intersection(models):
        for k in PREFIXES[1:]:
            assert all(groups[0, model][key]["p_predicted"] == groups[k, model][key]["p_predicted"]
                       for key in targets), (model, k)

    assert report["cold_start"] == {
        "prefix_lengths": list(PREFIXES), "target_sequences": list(SEQUENCES),
        "prediction_count": len(targets) * len(groups), "common_coverage_verified": True,
        "static_models_verified": sorted(STATIC_MODELS.intersection(models)),
        "support_by_k": [{"k": k, **support(groups[k, models[0]].values())} for k in PREFIXES],
    }
    points, summaries = defaultdict(dict), defaultdict(dict)
    for row in rows(path / "cold_start_metrics.jsonl"):
        assert row["scenario"] == "cold-start"
        if row["statistic"] == "point":
            points[row["k"], row["model_id"]][row["scope"], row["scope_id"], row["metric"]] = row
        else:
            assert row["scope"] == "fold_summary" and row["scope_id"] is None
            summaries[row["k"], row["model_id"]][row["metric"], row["statistic"]] = row
    assert points.keys() == summaries.keys() == groups.keys()
    scope_bins = {("pooled", None): 10, **{("fold", fold): 10 for fold in range(fold_count)},
                  **{("level", level): 5 for level in range(1, 6)}, **{("seq", seq): 5 for seq in SEQUENCES}}
    for group, indexed in groups.items():
        point, summary = points[group], summaries[group]
        assert point.keys() == {(*scope, metric) for scope in scope_bins for metric in METRICS}
        assert summary.keys() == {(metric, stat) for metric in METRICS for stat in ("mean", "sample_sd")}
        records = defaultdict(list)
        for row in indexed.values():
            for scope in (("pooled", None), ("fold", row["fold_id"]), ("level", row["level"]), ("seq", row["seq_num"])):
                records[scope].append(row)
        for scope, bins in scope_bins.items():
            check_cold_metrics({metric: point[*scope, metric] for metric in METRICS}, records[scope], bins)
        for row in summary.values():
            assert all(row[key] == value for key, value in support(indexed.values()).items())
            assert (row["value"] is None) == bool(row["reason"])
        model = group[1]
        check_fold_summaries(model, {(model, *key): row for key, row in point.items()},
                             {(model, *key): row for key, row in summary.items()}, METRICS, fold_count)
    return report["cold_start"]["prediction_count"]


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
    research = report["training_purpose"] == "research"
    assert report["formal_evaluation_eligible"] is research and not report["training_test_only"]
    assert report["source_formal_research_eligible"] is split["input_provenance"]["formal_research_eligible"]
    assert ("engineering_purpose" in report["eligibility_reasons"]) is (not research)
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
    assert len(expected) == count and expected.keys() == fold_by_key.keys()

    point, summaries = {}, {}
    for row in rows(path / "sequential_metrics.jsonl"):
        if row["statistic"] == "point":
            point[row["model_id"], row["scope"], row["scope_id"], row["metric"]] = row
        else:
            summaries[row["model_id"], row["metric"], row["statistic"]] = row
    metrics = report["metric_definitions"]
    assert metrics.keys() == METRICS
    scope_count = 1 + fold_count + 5
    assert len(point) == len(models) * scope_count * len(metrics)
    assert len(summaries) == len(models) * len(metrics) * 2
    check_calibration(path, point)
    check_pairing(path, point, 0 if subset else 10, scope_count, len(metrics))
    assert len(rows(path / "entity_summaries.jsonl")) == len(models) * (features["child_count"] + features["session_count"])
    for model in models:
        check_model(train, model, point, summaries, metrics, fold_count, expected)
    cold_count = check_cold_start(path, report, models, fold_count, expected)
    check_bootstrap(path, report, models)
    check_presentation(path, report)
    identity = ", ".join(models) if subset else "all six requested models"
    print(f"Verified {identity}: bound artifacts, Sequential OOF and calibration, {cold_count:,} Cold-start "
          "predictions with common coverage, static invariance, paired bootstrap and offline reporting.")


def verify_repeat(original, repeated):
    files = FILES | report_files(original, document(original / "evaluation_report.json")["model_ids"])
    for directory in (original, repeated):
        assert relative_files(directory) == files
    for name in files:
        assert (original / name).read_bytes() == (repeated / name).read_bytes(), name
    print("Sequential, Cold-start, bootstrap and offline report artifacts are byte-identical.")


def verify_bundle(root, budget):
    path = root / f"engineering-bundle-{budget}"
    logs = root / "logs"
    manifest = document(path / "manifest.json")
    version = manifest["model_version"]
    assert set(manifest["models"]) == MODELS
    assert manifest["status"] == "complete" and manifest["purpose"] == "engineering"
    assert manifest["formal_research_eligible"] is False
    assert manifest["input_provenance"]["source_kind"] == "synthetic"
    hashes = manifest["artifact_raw_sha256"]
    assert relative_files(path) == hashes.keys() | {"manifest.json"}
    assert all(sha256(path / name) == digest for name, digest in hashes.items())
    for name, digest in manifest["input_raw_sha256"].items():
        assert sha256(root / "features" / name) == digest
    config = document(path / "refit_config.json")
    assert config["training_configuration"]["budget"] == budget
    assert config["xgboost_rounds"] == {"xgboost_static": 2, "xgboost_optimized": 3}
    summary = document(path / "training_summary.json")
    features = document(root / "features/feature_report.json")
    for key in ("child_count", "session_count", "response_count"):
        assert summary[key] == features[key], key
    refit = json.loads((logs / f"Refit-{budget}.log").read_text(encoding="utf-8-sig"))
    assert refit["prediction_parity"] == "passed"
    assert refit["model_version"] == version and set(refit["models"]) == MODELS
    for stage in ("Validate-Bundle", "Reload-Bundle"):
        receipt = json.loads((logs / f"{stage}-{budget}.log").read_text(encoding="utf-8-sig"))
        assert receipt["status"] == "passed" and receipt["model_version"] == version
        assert set(receipt["models"]) == MODELS
    print(f"Verified six-model {budget} Engineering Bundle: T4 binding, hashes, reload and prediction parity.")


def verify_bundle_repeat(original, repeated):
    files = relative_files(original)
    assert relative_files(repeated) == files
    for name in files:
        assert (original / name).read_bytes() == (repeated / name).read_bytes(), name
    print("Engineering Bundle manifest and all artifacts are byte-identical after an independent refit.")


def predict_cli(bundle, version, request, *, trusted=True, error=None):
    command = [sys.executable, "-m", "adaptive_ml.cli", "predict", "--input", str(bundle),
               "--expected-model-version", version, "--request", "-"]
    if trusted:
        command.append("--trusted-local")
    result = subprocess.run(command, input=json.dumps(request), capture_output=True, text=True, encoding="utf-8")
    if error:
        assert result.returncode == 2 and not result.stdout and error in result.stderr, result
        return
    assert result.returncode == 0 and not result.stderr, result
    return json.loads(result.stdout)


def verify_inference_result(actual, expected, request, version, purpose="engineering"):
    assert actual.keys() == expected.keys()
    assert actual["model_version"] == expected["model_version"] == version
    assert actual["model_id"] == expected["model_id"] == request["model_id"]
    assert actual["seq_num"] == expected["seq_num"] == request["seq_num"]
    assert actual["schema_version"] == expected["schema_version"] == "t9-inference-v1"
    assert actual["purpose"] == expected["purpose"] == purpose
    assert actual["formal_research_eligible"] is expected["formal_research_eligible"] is (purpose == "research")
    candidates = request["candidate_question_ids"]
    assert [row["question_id"] for row in actual["predictions"]] == candidates
    assert [row["question_id"] for row in expected["predictions"]] == candidates
    atol = 1e-7 if request["model_id"].startswith("xgboost_") else 1e-12
    for result, reference in zip(actual["predictions"], expected["predictions"], strict=True):
        assert 0 <= result["p_correct"] <= 1 and 0 <= reference["p_correct"] <= 1
        assert math.isclose(result["p_correct"], reference["p_correct"], rel_tol=0, abs_tol=atol)
    if request["model_id"] == "per_level_irt":
        assert actual["irt"].keys() == expected["irt"].keys() == {"theta_before", "se_before"}
        for metric in actual["irt"]:
            close(actual["irt"][metric], expected["irt"][metric])
        if not request["response_history"]:
            assert actual["irt"] == {"theta_before": 0.0, "se_before": 1.0}
    else:
        assert actual["irt"] is expected["irt"] is None


def verify_inference(root, budget, *, repeat=False, guards=False, retained=False):
    bundle = root / f"engineering-bundle-{budget}"
    primary = root / f"inference-vectors-{budget}.json"
    logs = root / "logs"
    manifest = document(bundle / "manifest.json")
    hashes = manifest["artifact_raw_sha256"]
    assert relative_files(bundle) == hashes.keys() | {"manifest.json"}
    assert all(sha256(bundle / name) == digest for name, digest in hashes.items())
    receipt = document(logs / f"Refit-{budget}.log")
    version = receipt["model_version"]
    assert version == manifest["model_version"] and receipt["prediction_parity"] == "passed"
    assert document(bundle / "refit_config.json")["training_configuration"]["budget"] == budget
    vectors = document(primary)
    assert vectors["source"] == "fabricated" and vectors["schema_version"] == "t9-cross-language-v1"
    assert vectors["inference_schema_version"] == "t9-inference-v1"
    assert vectors["bundle"]["model_version"] == version
    for key in ("bank_version", "bank_fingerprint", "feature_schema_version", "feature_schema_fingerprint"):
        assert vectors["bundle"][key] == manifest["input_provenance"][key]
    assert vectors["bundle"]["purpose"] == "engineering" and vectors["bundle"]["formal_research_eligible"] is False
    assert vectors["models"].keys() == manifest["models"].keys() == MODELS
    if repeat:
        assert primary.read_bytes() == (root / f"inference-repeat-{budget}/vectors.json").read_bytes()
        print("Vector regeneration is byte-identical.")

    cases = vectors["cases"]
    coverage = {"empty_history": (1, 0, "sequential"), "three_response_prefix": (4, 3, "sequential"),
                "frozen_prefix": (8, 3, "frozen_prefix")}
    assert cases.keys() == coverage.keys()
    if retained:
        for name in ("features", "folds", f"models-{budget}", f"inference-repeat-{budget}"):
            assert not (root / name).exists(), name
        assert (root / "report.txt").is_file()
        evidence = (root / "evidence/inference.txt").read_text(encoding="utf-8-sig").splitlines()
        for artifact in (primary, bundle / "manifest.json"):
            assert f"SHA256 {sha256(artifact)} | {artifact.relative_to(root).as_posix()}" in evidence
        proof = (logs / f"Verify-Inference-{budget}.log").read_text(encoding="utf-8-sig")
        assert f"Vector SHA256 {sha256(primary)}" in proof
        coverage = {"three_response_prefix": coverage["three_response_prefix"]}
    width = len(vectors["features"]["ordered_feature_names"])
    assert width == 15
    for case_id, (seq_num, count, mode) in coverage.items():
        case = cases[case_id]
        request = case["request"]
        assert (request["seq_num"], len(request["response_history"]), request["mode"]) == (seq_num, count, mode)
        candidates = request["candidate_question_ids"]
        assert len(set(candidates)) == len(candidates) >= 2
        assert [row["question_id"] for row in case["features"]] == candidates
        for row in case["features"]:
            assert len(row["values"]) == width and row["values"][10] == count
            assert (row["values"][11:] == [None] * 4) if not count else all(v is not None for v in row["values"])
        assert case["expected_by_model"].keys() == MODELS
        model_ids = ("per_level_irt",) if retained else sorted(MODELS)
        for model_id in model_ids:
            payload = {**request, "model_id": model_id}
            output = predict_cli(bundle, version, payload)
            verify_inference_result(output, case["expected_by_model"][model_id], payload, version)

    if guards:
        later = {**cases["three_response_prefix"]["request"], "model_id": "per_level_irt"}
        history = later["response_history"]
        mixed = [{**history[0], "context": {**history[0]["context"], "session_id": "other-session"}}, *history[1:]]
        predict_cli(bundle, version, {**later, "response_history": mixed}, error="same session context")
        predict_cli(bundle, version, {**later, "seq_num": 3}, error="future responses")
        predict_cli(bundle, version, {**later, "candidate_question_ids": "invalid"}, error="must be JSON arrays")
        predict_cli(bundle, version, later, trusted=False, error="trusted_local=True")
        predict_cli(bundle, "t8-eng-" + "0" * 64, later, error="model_version mismatch")
        print("Five prediction rejection cases passed (exit 2 with no JSON response).")
    print(f"Vector SHA256 {sha256(primary)}")
    print(f"{budget}: " + ("IRT replay passed after cleanup." if retained else "18 six-model replay requests passed."))


def engineering_approval_fixture(features, final, request_path, out):
    from adaptive_ml.experiments.approval import approval_request
    from adaptive_ml.features.artifacts import load_feature_dataset

    dataset = load_feature_dataset(features)
    receipt = document(request_path)
    if (dataset.provenance["source_kind"] != "synthetic" or dataset.provenance["formal_research_eligible"]
            or dataset.raw_sha256 != receipt["binding"]["feature_raw_sha256"]):
        raise ValueError("Engineering approval fixture requires bound synthetic data")
    expected = approval_request(final, expected_final_fingerprint=receipt["binding"]["final_tuning_fingerprint"])
    if receipt != expected:
        raise ValueError("Engineering approval fixture does not match the approval request")
    approval = {**expected, "decision": "approved", "reviewer": "synthetic-engineering-fixture",
                "review_reference": "synthetic-acceptance-only"}
    with out.open("x", encoding="utf-8", newline="\n") as stream:
        stream.write(json.dumps(approval, sort_keys=True, allow_nan=False) + "\n")
    print(json.dumps({"approval_fingerprint": fingerprint(approval), "purpose": "engineering_fixture"}))


def verify_experiment(root, config_receipt):
    configuration = document(config_receipt)
    training = document(root / "tuned/run_report.json")
    comparison = document(root / "comparison/manifest.json")
    assert training["cost"]["completed_fits"] == configuration["planned_nested_fits"]
    purpose = configuration["resolved_config"]["purpose"]
    assert comparison["purpose"] == purpose
    research = purpose == "research"
    if research:
        assert training["inputs"]["source_kind"] == "real" and training["inputs"]["formal_research_eligible"]
    for arm in ("baseline", "tuned"):
        report = document(root / "comparison" / arm / "evaluation_report.json")
        assert report["formal_evaluation_eligible"] is research
    assert comparison["experiment"] == configuration["configuration_fingerprint"]
    assert set(comparison["models"]) == MODELS and comparison["tuned"] == training["run_fingerprint"]
    for name, expected in comparison["files"].items():
        assert sha256(root / "comparison" / name) == expected, name
    paired = rows(root / "comparison/paired_bootstrap_intervals.jsonl")
    assert {(row["model_id"], row["k"], row["metric"]) for row in paired} == {
        (model, prefix, metric) for model in MODELS for prefix in (None, *PREFIXES) for metric in METRICS
    }
    assert len(paired) == len(MODELS) * (1 + len(PREFIXES)) * len(METRICS)
    assert all(row["comparison"] == "tuned_minus_baseline" for row in paired)
    print(f"T10: six-model comparison, {len(paired)} paired intervals, {training['cost']['completed_fits']} nested fits.")


def verify_approved_inference(bundle, vector_path, receipt_path, retained):
    receipt = document(receipt_path)
    vectors = document(vector_path)
    manifest = document(bundle / "manifest.json")
    version = receipt["model_version"]
    assert vectors["schema_version"] == "t9-cross-language-v2"
    assert manifest["schema_version"] == "t8-engineering-bundle-v2"
    purpose = receipt["purpose"]
    assert purpose == vectors["bundle"]["purpose"] == manifest["purpose"]
    assert purpose in ("engineering", "research")
    assert manifest["formal_research_eligible"] is vectors["bundle"]["formal_research_eligible"] is (purpose == "research")
    assert version == manifest["model_version"] == vectors["bundle"]["model_version"]
    models = sorted(manifest["models"])
    assert set(models) == set(receipt["models"]) == vectors["models"].keys()
    cases = vectors["cases"]
    assert set(cases) == {"empty_history", "three_response_prefix", "frozen_prefix"}
    count = 0
    for case_name, case in cases.items():
        for model in models:
            columns = manifest["models"][model]["ordered_feature_names"]
            if columns is not None:
                names = vectors["features"]["ordered_feature_names"]
                expected = [{"question_id": row["question_id"], "values": [row["values"][names.index(name)]
                                                                             for name in columns]}
                            for row in case["features"]]
                assert case["inputs_by_model"][model] == expected
            if retained and (model != models[0] or case_name != "three_response_prefix"):
                continue
            payload = {**case["request"], "model_id": model}
            output = predict_cli(bundle, version, payload)
            verify_inference_result(output, case["expected_by_model"][model], payload, version, purpose)
            count += 1
    print(f"Approved v2 Bundle: {count} CLI replay requests passed. Vector SHA256 {sha256(vector_path)}")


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
    bundle = commands.add_parser("bundle")
    bundle.add_argument("root", type=Path)
    bundle.add_argument("budget", choices=("full", "smoke"))
    bundle_repeat = commands.add_parser("bundle-repeat")
    bundle_repeat.add_argument("original", type=Path)
    bundle_repeat.add_argument("repeated", type=Path)
    inference = commands.add_parser("inference")
    inference.add_argument("root", type=Path)
    inference.add_argument("budget", choices=("full", "smoke"))
    inference.add_argument("--repeat", action="store_true")
    inference.add_argument("--guards", action="store_true")
    inference.add_argument("--retained", action="store_true")
    fixture = commands.add_parser("approval-fixture")
    for name in ("features", "final", "request", "out"):
        fixture.add_argument(name, type=Path)
    experiment = commands.add_parser("experiment")
    experiment.add_argument("root", type=Path)
    experiment.add_argument("config_receipt", type=Path)
    approved = commands.add_parser("approved-inference")
    for name in ("bundle", "vectors", "receipt"):
        approved.add_argument(name, type=Path)
    approved.add_argument("--retained", action="store_true")
    args = parser.parse_args()
    if args.command == "dataset":
        verify_dataset(args.root, args.children, args.seed)
    elif args.command == "repeat":
        verify_repeat(args.original, args.repeated)
    elif args.command == "bundle":
        verify_bundle(args.root, args.budget)
    elif args.command == "bundle-repeat":
        verify_bundle_repeat(args.original, args.repeated)
    elif args.command == "inference":
        verify_inference(args.root, args.budget, repeat=args.repeat, guards=args.guards, retained=args.retained)
    elif args.command == "approval-fixture":
        engineering_approval_fixture(args.features, args.final, args.request, args.out)
    elif args.command == "experiment":
        verify_experiment(args.root, args.config_receipt)
    elif args.command == "approved-inference":
        verify_approved_inference(args.bundle, args.vectors, args.receipt, args.retained)
    else:
        verify_evaluation(args.root, args.budget, args.path, subset=args.command == "subset")


if __name__ == "__main__":
    main()
