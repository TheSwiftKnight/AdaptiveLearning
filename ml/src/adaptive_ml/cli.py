"""Command-line interface for the local data stages."""

import argparse
import hashlib
import json
import sys
from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

from .data.ingest import canonical, ingest, read_config
from .data.metadata import metadata_paths, repository_root as _repository_root
from .data.split import FOLD_FILES, build_splits
from .data.synthetic import ANOMALIES, generate
from .data.validate import ValidationPolicy, load_banks, validate
from .features.dataset import SOURCE_KINDS, build_dataset


def _json(path, value):
    path.write_bytes(canonical(value) + b"\n")


def _jsonl(path, rows):
    with path.open("wb") as stream:
        for row in rows:
            stream.write(canonical(row) + b"\n")


def _read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def _metadata_paths(bank_override=None, plans_override=None, *, no_plans=False):
    return metadata_paths(bank_override, plans_override, no_plans=no_plans, find_root=_repository_root)


def _ingest(args, out):
    if len(args.input) != 1 and (args.session_id is not None or args.manifest is not None):
        raise ValueError("--session-id and --manifest require exactly one --input")
    batches = [ingest(path, args.source_kind, args.format, args.session_id, manifest_path=args.manifest)
               for path in args.input]
    summaries = [batch["summary"] for batch in batches]
    _jsonl(out / "raw_responses.jsonl", (row for batch in batches for row in batch["raw_rows"]))
    _jsonl(out / "session_index.jsonl", (row for batch in batches for row in batch["sessions"]))
    _json(out / "ingestion_summary.json", summaries)
    counts = {name: sum(summary[name] for summary in summaries)
              for name in ("sessions_read", "responses_read", "responses_skipped")}
    failed = sum(summary["input_failed"] for summary in summaries)
    return {**counts, "failed_inputs": failed}, bool(failed)


def _generate(args, out):
    bank_path, plans_path = _metadata_paths(args.bank, args.plans)
    bank, bank_hash = read_config(bank_path)
    plans, plans_hash = read_config(plans_path)
    anomalies = list(ANOMALIES) if args.all_anomalies else args.anomaly
    document, manifest, anomalies = generate(
        bank, plans, args.children, args.seed, anomalies, app_version=args.app_version,
        bank_sha256=bank_hash, plans_sha256=plans_hash,
    )
    manifest["metadata_mode"] = "override" if args.bank or args.plans else "current"
    _write_snapshot(out / "round1.json", canonical(document), manifest)
    if anomalies:
        anomaly_dir = out / "anomalies"
        anomaly_dir.mkdir()
        first_session = next(iter(document["sessions"]))
        for name, data in anomalies.items():
            _write_snapshot(anomaly_dir / f"{name}.json", data, {
                **manifest, "n_children": 1, "parent_n_children": manifest["n_children"],
                "assignments": {first_session: manifest["assignments"][first_session]},
                "anomaly": name, "expected_issue": ANOMALIES[name],
            })
    return {"source_kind": "synthetic", "children": args.children, "seed": args.seed,
            "response_count": 10 * args.children, "bank_version": manifest["bank_version"],
            "anomalies": list(anomalies)}, False


def _write_snapshot(path, data, manifest):
    data += b"\n"
    path.write_bytes(data)
    _json(path.with_name(path.stem + ".manifest.json"),
          {**manifest, "input_sha256": hashlib.sha256(data).hexdigest()})


def _validate(args, out):
    if len(args.bank or []) > 1 or len(args.plans or []) > 1:
        raise ValueError("validate accepts one --bank and one --plans file per run")
    args.bank = args.bank[0] if args.bank else None
    args.plans = args.plans[0] if args.plans else None
    src = args.input
    summaries = json.loads((src / "ingestion_summary.json").read_text(encoding="utf-8"))
    rows = _read_jsonl(src / "raw_responses.jsonl")
    sessions = _read_jsonl(src / "session_index.jsonl")
    batches = []
    row_start = session_start = 0
    for summary in summaries:
        row_stop = row_start + summary["responses_read"]
        session_stop = session_start + summary["sessions_read"]
        batches.append({"summary": summary, "raw_rows": rows[row_start:row_stop],
                        "sessions": sessions[session_start:session_stop]})
        row_start, session_start = row_stop, session_stop
    if row_start != len(rows) or session_start != len(sessions):
        raise ValueError("Ingestion artifacts do not match summary counts")
    bank_path, plans_path = _metadata_paths(args.bank, args.plans, no_plans=args.no_plans)
    banks = load_banks([bank_path])
    plans = [read_config(plans_path)[0]] if plans_path is not None else []
    result = validate(batches, banks, ValidationPolicy(long_rt_seconds=args.long_rt_seconds), plans=plans)
    for name in ("cleaned", "rejects", "warnings", "issues", "structural_missing", "sessions"):
        _jsonl(out / f"{name}.jsonl", result[name])
    report = result["quality_report"]
    report["metadata_mode"] = "override" if args.bank or args.plans or args.no_plans else "current"
    _json(out / "quality_report.json", report)
    return {name: report[name] for name in ("sessions", "responses", "issue_counts")}, bool(report["inputs"]["failed"])


def _features(args, out):
    current_metadata = _metadata_paths() if args.source_kind == "real" else None
    try:
        result = build_dataset(args.input, args.source_kind, current_metadata=current_metadata)
    except AttributeError as error:
        raise ValueError("Unexpected object structure in T3 artifacts or metadata") from error
    _jsonl(out / "features.jsonl", result["features"])
    _json(out / "feature_schema.json", result["feature_schema"])
    report = result["feature_report"]
    _json(out / "feature_report.json", report)
    return {name: report[name] for name in ("session_count", "child_count", "feature_row_count", "label_counts")}, False


def _split(args, out):
    result = build_splits(args.input, mode=args.mode, n_splits=args.n_splits)
    child_file, response_file, report_file = FOLD_FILES
    _jsonl(out / child_file, result.child_folds)
    _jsonl(out / response_file, result.response_folds)
    _json(out / report_file, result.report)
    return {**result.report["dataset_summary"],
            "actual_n_splits": result.report["split_configuration"]["actual_n_splits"],
            "split_fingerprint": result.report["fingerprints"]["split_fingerprint"]}, False


def _train(args, *, test_registry):
    from .models.config import load_training_config
    from .models.train import run_training

    config = load_training_config(args.config, purpose=args.purpose, models=args.models,
                                  _test_registry=test_registry)
    return run_training(args.input, args.folds, config, args.out, _test_registry=test_registry)


def _evaluate(args):
    from .evaluation.config import load_evaluation_config
    from .evaluation.runner import run_evaluation

    config = load_evaluation_config(args.config, purpose=args.purpose, models=args.models, mode=args.mode)
    return run_evaluation(args.input, args.folds, args.training, config, args.out)


def _bundle_bank(path):
    bank, _ = _metadata_paths(path, no_plans=True)
    return json.loads(bank.read_bytes())


def _refit(args):
    from .delivery.bundle import check_bundle_destination, export_model_bundle
    from .delivery.parity import verify_prediction_parity
    from .delivery.refit import refit_models
    from .delivery.reload import load_model_bundle
    from .models.config import load_training_config

    if args.purpose == "research":
        raise ValueError("Research refit is pending cohort, selection and boosting-rounds policy approval")
    out = check_bundle_destination(args.out, args.input)
    config = load_training_config(args.config, purpose=args.purpose, models=args.models)
    rounds = dict(args.xgboost_rounds)
    if len(rounds) != len(args.xgboost_rounds):
        raise ValueError("Duplicate XGBoost rounds for a model")
    bank = _bundle_bank(args.bank)
    result = refit_models(args.input, config, xgboost_rounds=rounds)

    def verify(stage, manifest, examples):
        loaded = load_model_bundle(stage, expected_model_version=manifest["model_version"], bank=bank,
                                   trusted_local=True)
        verify_prediction_parity(result.models, loaded, examples)

    manifest = export_model_bundle(result, out, bank=bank, verify=verify)
    return {"model_version": manifest["model_version"], "models": sorted(manifest["models"]),
            "purpose": "engineering", "prediction_parity": "passed", "formal_research_eligible": False}


def _boosting_rounds(value):
    model, separator, rounds = value.partition("=")
    if separator and model:
        try:
            return model, int(rounds)
        except ValueError:
            pass
    raise argparse.ArgumentTypeError("Expected MODEL_ID=INTEGER")


def _bundle_access(args):
    from .delivery.reload import load_model_bundle, validate_model_bundle

    binding = {"expected_model_version": args.expected_model_version, "bank": _bundle_bank(args.bank),
               "trusted_local": args.trusted_local}
    if args.command == "reload-bundle":
        models = load_model_bundle(args.input, **binding)
    else:
        models = validate_model_bundle(args.input, **binding)["models"]
    return {"model_version": args.expected_model_version, "models": sorted(models), "status": "passed"}


def _predict(args):
    from .delivery.inference import InferencePredictor
    from .delivery.inference_contract import read_inference_request

    raw = sys.stdin.buffer.read() if args.request == "-" else Path(args.request).read_bytes()
    request = read_inference_request(raw)
    predictor = InferencePredictor(
        args.input, expected_model_version=args.expected_model_version, bank=_bundle_bank(args.bank),
        trusted_local=args.trusted_local,
    )
    return asdict(predictor.predict(request))


def _experiment_progress(args, operation, *operation_args, **kwargs):
    if args.progress_file is None:
        return operation(*operation_args, **kwargs)
    destination = args.progress_file.resolve()
    sources = (args.input, args.out, getattr(args, "folds", None), getattr(args, "comparison", None))
    if any(destination.is_relative_to(source.resolve()) for source in sources if source is not None):
        raise ValueError("Progress file must be outside the evidence inputs and output directory")
    with destination.open("x", encoding="ascii", newline="\n") as stream:
        def progress(event):
            stream.write(f"fits {event['completed_fits']} {event['planned_fits']}\n")
            stream.flush()

        return operation(*operation_args, progress=progress, **kwargs)


def _experiment(args):
    from .experiments.config import TABULAR_MODELS, load_experiment_config

    config = load_experiment_config(args.config)
    if args.command == "validate-experiment-config":
        from .experiments.search import parameter_candidates

        counts = {model: len(config.feature_sets[model]) * len(parameter_candidates(config.tuning, family))
                  for model, family in TABULAR_MODELS.items()}
        return {"status": "passed", "configuration_fingerprint": config.fingerprint,
                "baseline_training_fingerprint": config.training.fingerprint,
                "resolved_config": config.document(), "candidates_per_outer_fold": counts,
                "planned_nested_fits": config.tuning.outer_folds * (
                    config.tuning.inner_folds * sum(counts.values()) + len(config.training.models))}
    if args.command == "train-nested":
        from .experiments.nested import run_nested_training

        return _experiment_progress(args, run_nested_training, args.input, args.folds, config, args.out)
    if args.command == "compare-experiment":
        from .experiments.evaluation import run_comparison

        return run_comparison(args.input, args.folds, args.baseline, args.tuned, config, args.out,
                              expected_tuned_fingerprint=args.expected_tuned_fingerprint,
                              mode=args.mode, trusted_local=args.trusted_local)
    if args.command == "tune-final":
        from .experiments.approval import run_final_tuning

        return _experiment_progress(args, run_final_tuning, args.input, args.comparison, config, args.out,
                                    model_ids=args.models, expected_comparison_fingerprint=args.expected_comparison_fingerprint)
    from .delivery.bundle import check_bundle_destination, export_model_bundle
    from .delivery.refit import refit_approved_models
    from .models.config import _unique_object

    out = check_bundle_destination(args.out, args.input)
    if any(out.is_relative_to(path.resolve()) for path in (args.comparison, args.final)):
        raise ValueError("Bundle output must be outside comparison and final tuning evidence")
    approval = json.loads(args.approval.read_bytes(), object_pairs_hook=_unique_object)
    bank = _bundle_bank(args.bank)
    result = refit_approved_models(args.input, config, args.comparison, args.final, approval=approval,
                                   expected_approval_fingerprint=args.expected_approval_fingerprint,
                                   purpose=args.purpose)
    manifest = export_model_bundle(result, out, bank=bank)
    return {"schema_version": manifest["schema_version"], "model_version": manifest["model_version"],
            "models": sorted(manifest["models"]), "purpose": manifest["purpose"],
            "formal_research_eligible": manifest["formal_research_eligible"], "prediction_parity": "passed"}


def _request_approval(args):
    from .data.ingest import canonical
    from .experiments.approval import approval_request

    request = approval_request(args.final, expected_final_fingerprint=args.expected_final_fingerprint)
    out = args.out.resolve()
    if out.is_relative_to(args.final.resolve()):
        raise ValueError("Approval request output must be outside final tuning evidence")
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as stream:
        stream.write(canonical(request) + b"\n")
    return request


def _register_experiment_commands(commands, modes):
    validate = commands.add_parser("validate-experiment-config", help="Resolve a T10 engineering experiment")
    validate.add_argument("--config", type=Path, required=True)
    validate.set_defaults(run=_experiment)
    for name, help_text in (
        ("train-nested", "Run Nested Group CV on existing T4/T5 artifacts"),
        ("compare-experiment", "Compare Baseline and Tuned predictions on shared evaluation keys"),
        ("tune-final", "Tune manually selected models over the complete dataset"),
        ("refit-approved", "Verify explicit approval and export an eligible Bundle"),
    ):
        command = commands.add_parser(name, help=help_text)
        command.set_defaults(run=_experiment)
        for argument in ("input", "config", "out"):
            command.add_argument(f"--{argument}", type=Path, required=True)
        if name in ("train-nested", "compare-experiment"):
            command.add_argument("--folds", type=Path, required=True)
        if name in ("train-nested", "tune-final"):
            command.add_argument("--progress-file", type=Path, help="New fit-count sidecar outside inputs and output")
        if name == "compare-experiment":
            command.add_argument("--baseline", type=Path, required=True)
            command.add_argument("--tuned", type=Path, required=True)
            command.add_argument("--expected-tuned-fingerprint", required=True)
            command.add_argument("--trusted-local", action="store_true")
            command.add_argument("--mode", choices=modes, default="both")
        if name in ("tune-final", "refit-approved"):
            command.add_argument("--comparison", type=Path, required=True)
        if name == "tune-final":
            command.add_argument("--expected-comparison-fingerprint", required=True)
            command.add_argument("--models", nargs="+", required=True, metavar="MODEL_ID")
        if name == "refit-approved":
            command.add_argument("--final", type=Path, required=True)
            command.add_argument("--approval", type=Path, required=True)
            command.add_argument("--expected-approval-fingerprint", required=True)
            command.add_argument("--purpose", choices=("engineering", "research"), required=True)
            command.add_argument("--bank", type=Path)
    request = commands.add_parser("request-approval", help="Write an unsigned, undecided approval request")
    request.set_defaults(run=_request_approval)
    request.add_argument("--final", type=Path, required=True)
    request.add_argument("--expected-final-fingerprint", required=True)
    request.add_argument("--out", type=Path, required=True, help="New JSON file outside final tuning evidence")


def main(argv=None, *, _test_registry=None):
    parser = argparse.ArgumentParser(prog="adaptive-ml")
    commands = parser.add_subparsers(dest="command", required=True)
    reader = commands.add_parser("ingest", help="Flatten local JSON and preserve source provenance")
    reader.set_defaults(handler=_ingest)
    reader.add_argument("--input", type=Path, action="append", required=True)
    reader.add_argument("--format", choices=("auto", "single", "root", "sessions"), default="auto")
    reader.add_argument("--source-kind", choices=SOURCE_KINDS, required=True)
    reader.add_argument("--session-id")
    reader.add_argument("--manifest", type=Path)

    generator = commands.add_parser("generate", help="Create synthetic Round 1 inputs")
    generator.set_defaults(handler=_generate)
    generator.add_argument("--bank", type=Path, help="Override content/question_bank.json")
    generator.add_argument("--plans", type=Path, help="Override web/src/setup/question-plans.json")
    generator.add_argument("--children", type=int, required=True)
    generator.add_argument("--seed", type=int, required=True)
    generator.add_argument("--app-version", default="0.1.0")
    anomalies = generator.add_mutually_exclusive_group()
    anomalies.add_argument("--anomaly", choices=ANOMALIES, action="append", default=[])
    anomalies.add_argument("--all-anomalies", action="store_true")

    validator = commands.add_parser("validate", help="Validate raw responses against one question bank")
    validator.set_defaults(handler=_validate)
    validator.add_argument("--input", type=Path, required=True, help="Output directory from ingest")
    validator.add_argument("--bank", type=Path, action="append", help="Override content/question_bank.json")
    metadata = validator.add_mutually_exclusive_group()
    metadata.add_argument("--plans", type=Path, action="append", help="Override web/src/setup/question-plans.json")
    metadata.add_argument("--no-plans", action="store_true", help="Skip optional plan matching in an override run")
    validator.add_argument("--long-rt-seconds", type=float, default=60.0)

    features = commands.add_parser("features", help="Build sequential features from validated Round 1 data")
    features.set_defaults(handler=_features)
    features.add_argument("--input", type=Path, required=True, help="Output directory from validate")
    features.add_argument("--source-kind", choices=SOURCE_KINDS, required=True)

    split = commands.add_parser("split", help="Build shared child-grouped outer folds from T4 features")
    split.set_defaults(handler=_split)
    split.add_argument("--input", type=Path, required=True, help="Output directory from features")
    split.add_argument("--mode", choices=("formal", "smoke"), default="formal",
                       help="Formal five-fold protocol or small-sample smoke test (default: formal)")
    split.add_argument("--n-splits", type=int, default=5, help="Requested fold count (default: 5)")

    train = commands.add_parser("train", help="Train models on verified shared outer folds")
    train.add_argument("--input", type=Path, required=True, help="Output directory from features")
    train.add_argument("--folds", type=Path, required=True, help="Output directory from split")
    train.add_argument("--config", type=Path, required=True)
    train.add_argument("--purpose", choices=("engineering", "research"), required=True)
    train.add_argument("--models", nargs="+", metavar="MODEL_ID")

    from .evaluation.config import EVALUATION_MODES

    _register_experiment_commands(commands, EVALUATION_MODES)

    evaluate = commands.add_parser("evaluate", help="Evaluate held-out responses and generate an offline report")
    evaluate.add_argument("--input", type=Path, required=True, help="Output directory from features")
    evaluate.add_argument("--folds", type=Path, required=True, help="Output directory from split")
    evaluate.add_argument("--training", type=Path, required=True, help="Output directory from train")
    evaluate.add_argument("--config", type=Path, required=True)
    evaluate.add_argument("--purpose", choices=("engineering", "research"), required=True)
    evaluate.add_argument("--models", nargs="+", metavar="MODEL_ID")
    evaluate.add_argument("--mode", choices=EVALUATION_MODES, default="sequential")
    evaluate.set_defaults(run=_evaluate)

    refit = commands.add_parser("refit", help="Refit explicit models and export a verified Engineering Bundle")
    refit.set_defaults(run=_refit)
    refit.add_argument("--input", type=Path, required=True, help="Output directory from features")
    refit.add_argument("--config", type=Path, required=True)
    refit.add_argument("--purpose", choices=("engineering", "research"), required=True)
    refit.add_argument("--models", nargs="+", metavar="MODEL_ID", required=True)
    refit.add_argument("--xgboost-rounds", type=_boosting_rounds, action="append", default=[],
                       metavar="MODEL_ID=INTEGER", help="Repeat once for each requested XGBoost model")
    refit.add_argument("--bank", type=Path, help="Override content/question_bank.json")

    for name, help_text in (("validate-bundle", "Verify Engineering Bundle metadata and hashes"),
                            ("reload-bundle", "Verify and reload a trusted local Engineering Bundle"),
                            ("predict", "Score the candidates in one JSON request")):
        bundle = commands.add_parser(name, help=help_text)
        bundle.set_defaults(run=_predict if name == "predict" else _bundle_access)
        bundle.add_argument("--input", type=Path, required=True, help="Engineering Bundle directory")
        bundle.add_argument("--expected-model-version", required=True, help="Version from trusted export record")
        bundle.add_argument("--bank", type=Path, help="Override content/question_bank.json")
        bundle.add_argument("--trusted-local", action="store_true", help="Confirm a stable, trusted local artifact")
        if name == "predict":
            bundle.add_argument("--request", required=True, help="JSON request file or - for stdin")

    for command in (reader, generator, validator, features, split, train, evaluate, refit):
        command.add_argument("--out", type=Path, required=True, help="New output directory")
    args = parser.parse_args(argv)
    if args.command == "train" or hasattr(args, "run"):
        try:
            result = _train(args, test_registry=_test_registry) if args.command == "train" else args.run(args)
        except (OSError, ValueError, KeyError, TypeError) as error:
            parser.exit(2, f"adaptive-ml: {error}\n")
        print(json.dumps(result, sort_keys=True))
        return 0

    from .models.artifacts import publish_directory

    out = args.out.resolve()
    try:
        if out.exists():
            raise ValueError("Output directory already exists")
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as temporary:
            stage = Path(temporary) / "output"
            stage.mkdir()
            counts, failed = args.handler(args, stage)
            publish_directory(stage, out)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"adaptive-ml: {error}\n")
    print(json.dumps(counts, sort_keys=True))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
