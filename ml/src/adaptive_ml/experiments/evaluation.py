"""Compare matched Baseline and Tuned predictions with the T7 evaluation engine."""

import csv
import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from ..data.ingest import fingerprint
from ..evaluation.bootstrap import bootstrap_tables
from ..evaluation.cold_start import cold_start_tables
from ..evaluation.comparison import PAIRS, xgboost_diagnostics
from ..evaluation.config import validate_evaluation_config
from ..evaluation.inputs import _load_training, align_oof
from ..evaluation.report import write_evaluation
from ..evaluation.sequential import sequential_tables
from ..data.split import load_splits
from ..models.artifacts import oof_fingerprint, publish_directory, raw_sha256, write_json, write_jsonl
from ..models.registry import REGISTRY
from .artifacts import ARTIFACT_VERSION, _document, _read_checked, load_tuned_fold_model, run_fingerprint


COMPARISON_VERSION = "t10-comparison-v1"


def _write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def _tuned_inputs(baseline, root, config, expected):
    run = _document(root / "manifest.json")
    split = baseline.split
    if (run.get("schema_version") != ARTIFACT_VERSION or run.get("purpose") != config.training.purpose
            or run.get("status") != "completed" or run.get("formal_research_eligible") is not (config.training.purpose == "research")
            or not expected == run.get("run_fingerprint") == run_fingerprint(run)
            or run["configuration_fingerprint"] != config.fingerprint
            or run["split_fingerprint"] != split.report["fingerprints"]["split_fingerprint"]
            or run["feature_dataset_fingerprint"] != split.report["input_provenance"]["feature_dataset_fingerprint"]
            or run["models"] != list(baseline.models) or run["outer_fold_count"] != config.tuning.outer_folds):
        raise ValueError("Tuned run does not match the experiment, cohort or outer assignments")
    predictions = {}
    for model in run["models"]:
        path = _read_checked(root, run, f"{model}/oof_predictions.jsonl")
        rows = [json.loads(line) for line in path.read_bytes().splitlines()]
        if oof_fingerprint(rows) != run["oof_fingerprints"][model]:
            raise ValueError(f"Tuned OOF semantic fingerprint mismatch for {model}")
        predictions[model] = rows
    responses, aligned = align_oof(predictions, split, baseline.models)
    if responses != baseline.responses:
        raise ValueError("Baseline and Tuned evaluation keys differ")
    # T7's report vocabulary can represent either arm. Fold-specific settings are emitted separately.
    manifest = {**run, "training_run_fingerprint": expected, "model_training_identities": run["fold_fingerprints"]}
    return replace(baseline, manifest=manifest, responses=responses, probabilities=aligned), run


def _arm_tables(inputs, root, mode, loader=None):
    tables, missing, scenarios = {}, [], {}
    if mode != "cold-start":
        tables, missing = sequential_tables(inputs)
        scenarios[None] = (inputs.responses, inputs.probabilities)
    if mode != "sequential":
        cold, responses, aligned = cold_start_tables(inputs, root, load_model=loader)
        tables.update(cold)
        scenarios.update({k: (responses, probabilities) for k, probabilities in aligned.items()})
    return tables, missing, scenarios


def _paired(tables):
    names = ("sequential_metrics.jsonl", "cold_start_metrics.jsonl")
    dimensions = ("scenario", "k", "scope", "scope_id", "model_id", "metric", "statistic")
    points = [{tuple(row[field] for field in dimensions): row for name in names for row in arm.get(name, ())}
              for arm in tables]
    if points[0].keys() != points[1].keys():
        raise ValueError("Baseline and Tuned metric keys differ")
    result = []
    for key, base in points[0].items():
        if base["statistic"] != "point":
            continue
        tuned = points[1][key]
        support = ("row_count", "child_count", "session_count", "positive_count", "negative_count")
        if any(base[field] != tuned[field] for field in support):
            raise ValueError("Baseline and Tuned metric support differs")
        reason = ",".join(f"{arm}:{row['reason']}" for arm, row in (("baseline", base), ("tuned", tuned))
                          if row["reason"]) or None
        result.append({**dict(zip(dimensions, key)), **{field: base[field] for field in support},
                       "baseline": base["value"], "tuned": tuned["value"], "reason": reason,
                       "delta": None if reason else tuned["value"] - base["value"]})
    return result


def _bootstrap(arms, paired, profile):
    scenarios, tables, pairs = {}, {}, []
    by_name = dict(zip(("baseline", "tuned"), arms, strict=True))
    for name, (arm, _, cases) in by_name.items():
        for k, (records, probabilities) in cases.items():
            reference, combined = scenarios.setdefault(k, (records, {}))
            if reference != records:
                raise ValueError("Baseline and Tuned scenario keys differ")
            combined.update({f"{name}/{model}": values for model, values in probabilities.items()})
        pairs.extend((f"{name}/{left}", f"{name}/{right}") for left, right in PAIRS)
        for filename in ("sequential_metrics.jsonl", "cold_start_metrics.jsonl", "calibration_bins.jsonl"):
            tables.setdefault(filename, []).extend({**row, "model_id": f"{name}/{row['model_id']}"}
                                                  for row in arm.get(filename, ()))
        tables.setdefault("paired_comparisons.jsonl", []).extend({
            **row, "left_model_id": f"{name}/{row['left_model_id']}",
            "right_model_id": f"{name}/{row['right_model_id']}",
        } for row in arm.get("paired_comparisons.jsonl", ()))
    pairs.extend((f"tuned/{model}", f"baseline/{model}") for model in sorted(REGISTRY))
    tables["paired_comparisons.jsonl"].extend({
        **row, "left_model_id": f"tuned/{row['model_id']}", "right_model_id": f"baseline/{row['model_id']}",
    } for row in paired if row["k"] is None and row["scope"] == "pooled")
    intervals = bootstrap_tables(scenarios, tables, profile, model_pairs=pairs)
    cross = []
    for filename, rows in intervals.items():
        for arm, _, _ in by_name.values():
            arm[filename] = []
        for row in rows:
            name, model = row["model_id"].split("/", 1)
            reference = row.get("reference_model_id")
            other, ref_model = reference.split("/", 1) if reference else (name, None)
            decoded = {**row, "model_id": model}
            if "reference_model_id" in row:
                decoded["reference_model_id"] = ref_model
            if other != name:
                cross.append({**decoded, "comparison": "tuned_minus_baseline"})
            else:
                by_name[name][0][filename].append(decoded)
    return cross


def run_comparison(features_dir, folds_dir, baseline_dir, tuned_dir, config, out, *, expected_tuned_fingerprint,
                   mode="both", trusted_local=False):
    """Publish six-model paired T7 evidence on the common held-out evaluation keys."""
    if trusted_local is not True:
        raise ValueError("Comparison requires trusted local fold models")
    if config.training.purpose != config.evaluation.purpose:
        raise ValueError("Comparison requires matching training and evaluation purposes")
    evaluation = replace(config.evaluation, mode=mode, models=tuple(sorted(REGISTRY)))
    validate_evaluation_config(evaluation)
    sources = tuple(Path(path).resolve() for path in (features_dir, folds_dir, baseline_dir, tuned_dir))
    out = Path(out).resolve()
    if out.exists() or any(out.is_relative_to(path) for path in sources):
        raise ValueError("Comparison requires a new output directory outside its inputs")
    split = load_splits(*sources[:2])
    baseline = _load_training(split, sources[2], evaluation)
    if baseline.training_config.fingerprint != config.training.fingerprint:
        raise ValueError("Baseline T6 configuration disagrees with the experiment")
    tuned, run = _tuned_inputs(baseline, sources[3], config, expected_tuned_fingerprint)
    folds = []

    def load(model, fold):
        item = loaded[model, fold]
        return item.model, item.spec

    loaded = {}
    for model in tuned.models:
        for fold in range(config.tuning.outer_folds):
            item = load_tuned_fold_model(sources[3], model, fold, expected_run_fingerprint=expected_tuned_fingerprint,
                                         trusted_local=True)
            loaded[model, fold] = item
            base = _document(sources[2] / model / f"fold_{fold}" / "fold_manifest.json")
            folds.append({"model_id": model, "fold_id": fold,
                          "baseline_feature_names": base["ordered_feature_names"],
                          "baseline_settings": base["configuration"]["model_settings"][model],
                          "baseline_selected_rounds": base["training_diagnostics"].get("selected_rounds"),
                          "tuned_feature_names": item.manifest["ordered_feature_names"],
                          "tuned_settings": item.manifest["configuration"]["model_settings"][model],
                          "tuned_selection": item.manifest["selection"], "tuned_rounds": item.manifest["boosting_rounds"]})
    arms = (_arm_tables(baseline, sources[2], mode), _arm_tables(tuned, sources[3], mode, load))
    paired = _paired([arm[0] for arm in arms])
    intervals = _bootstrap(arms, paired, evaluation.profile)
    report = _document(_read_checked(sources[3], run, "run_report.json"))
    if report["run_fingerprint"] != expected_tuned_fingerprint:
        raise ValueError("Tuned search cost report belongs to another run")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent, prefix=".t10-comparison-") as temp:
        stage = Path(temp) / "comparison"
        stage.mkdir()
        for name, inputs, arm, xgb in zip(("baseline", "tuned"), (baseline, tuned), arms,
                                           (xgboost_diagnostics(baseline), None), strict=True):
            directory = stage / name
            directory.mkdir()
            details = None if name == "baseline" else {
                "training_settings": {model: [row["tuned_settings"] for row in folds if row["model_id"] == model]
                                      for model in inputs.models},
                "training_seed": config.tuning.seed, "fixed_model_seed": config.training.master_seed,
                "training_config_version": config.document()["schema_version"],
            }
            write_evaluation(directory, inputs, evaluation, arm[0], arm[1], xgb, training_details=details)
        write_jsonl(stage / "paired_comparisons.jsonl", paired)
        write_jsonl(stage / "paired_bootstrap_intervals.jsonl", intervals)
        _write_csv(stage / "paired_comparisons.csv", paired)
        _write_csv(stage / "paired_bootstrap_intervals.csv", intervals)
        write_jsonl(stage / "fold_settings.jsonl", folds)
        write_json(stage / "search_cost.json", {key: report[key] for key in ("cost", "candidates_per_outer_fold")})
        evidence = {"schema_version": COMPARISON_VERSION, "purpose": config.training.purpose, "mode": mode,
                    "models": list(baseline.models), "dataset": run["feature_dataset_fingerprint"],
                    "feature_raw_sha256": split.feature_raw_sha256,
                    "split": run["split_fingerprint"], "experiment": config.fingerprint,
                    "baseline": baseline.manifest["training_run_fingerprint"], "tuned": expected_tuned_fingerprint,
                    "files": {path.relative_to(stage).as_posix(): raw_sha256(path)
                              for path in stage.rglob("*") if path.is_file()}}
        manifest = {**evidence, "comparison_fingerprint": fingerprint(evidence)}
        write_json(stage / "manifest.json", manifest)
        publish_directory(stage, out)
    return manifest
