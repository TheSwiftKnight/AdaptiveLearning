"""Resume the existing real-only comparison without changing its evidence or policy.

Run from the repository root. --audit-only needs only the Python standard library.
Training uses the existing T10 API and requires the installed ml dependencies.
"""

import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys


MODELS = {"logistic_regression", "random_forest", "per_level_mean", "per_level_irt",
          "xgboost_static", "xgboost_optimized"}


def read(path):
    return json.loads(path.read_bytes())


def records(path):
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]


def digest(data):
    return hashlib.sha256(data).hexdigest()


def bound_path(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError("Evidence path escapes its manifest directory")
    return path


def original_bytes(path, expected):
    """Accept only exact bytes or a provable LF/CRLF round trip to the bound hash."""
    data = path.read_bytes()
    for candidate in (data, data.replace(b"\r\n", b"\n"),
                      data.replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")):
        if digest(candidate) == expected:
            return candidate
    raise ValueError(f"Changed evidence; newline conversion cannot restore its hash: {path}")


def audit(experiment):
    experiment = experiment.resolve()
    comparison = experiment / "experiment/comparison"
    manifest = read(comparison / "manifest.json")
    if set(manifest["models"]) != MODELS or manifest["purpose"] != "research":
        raise ValueError("Expected the completed six-model real research comparison")
    checked, repairs = 0, []
    for path in sorted(experiment.rglob("manifest.json")):
        document = read(path)
        for key in ("files", "artifact_raw_sha256"):
            for relative, expected in document.get(key, {}).items():
                target = bound_path(path.parent, relative)
                restored = original_bytes(target, expected)
                checked += 1
                if restored != target.read_bytes():
                    repairs.append(str(target.relative_to(experiment)))
    for name, expected in manifest["feature_raw_sha256"].items():
        # T4 bytes must match directly: do not reinterpret training data.
        if digest(bound_path(experiment / "features", name).read_bytes()) != expected:
            raise ValueError(f"T4 hash mismatch: {name}")
    rows = records(experiment / "features/features.jsonl")
    by_session = defaultdict(list)
    keys = set()
    for row in rows:
        key = (row["session_id"], row["seq_num"])
        if key in keys:
            raise ValueError("Duplicate feature response")
        keys.add(key)
        by_session[row["session_id"]].append(row)
    for group in by_session.values():
        group.sort(key=lambda row: row["seq_num"])
        if [row["seq_num"] for row in group] != list(range(1, 11)):
            raise ValueError("Incomplete session or practice row in T4")
        if len({row["child_id"] for row in group}) != 1:
            raise ValueError("Mixed children within session")
        for index, row in enumerate(group):
            previous = group[:index]
            features = row["features"]
            expected = {
                "history_count": index,
                "historical_accuracy": (sum(p["target"]["is_correct"] for p in previous) / index
                                        if index else None),
                "recent_accuracy": (sum(p["target"]["is_correct"] for p in previous[-3:])
                                    / len(previous[-3:]) if index else None),
            }
            for observation in ("response_time", "audio_replays"):
                expected[f"historical_mean_{observation}"] = (
                    sum(p["observation"][observation] for p in previous) / index if index else None)
            for name, value in expected.items():
                actual = features[name]
                if (actual is None) != (value is None) or (value is not None and
                        not math.isclose(actual, value, rel_tol=0, abs_tol=1e-12)):
                    raise ValueError(f"Strict-prefix history mismatch: {name}")
    folds = records(experiment / "folds/child_folds.jsonl")
    assignments = {row["child_id"]: row["test_fold"] for row in folds}
    if len(folds) != len(assignments) or set(assignments) != {r["child_id"] for r in rows}:
        raise ValueError("Invalid child-level outer fold coverage")
    if set(assignments.values()) != set(range(5)):
        raise ValueError("Expected five shared outer folds")
    expected_rows = {(r["session_id"], r["seq_num"]): r for r in rows}
    for arm in ("models-full", "experiment/tuned"):
        for model in sorted(MODELS):
            oof = records(experiment / arm / model / "oof_predictions.jsonl")
            observed = {(r["session_id"], r["seq_num"]) for r in oof}
            if len(oof) != len(keys) or observed != keys:
                raise ValueError(f"OOF coverage mismatch: {arm}/{model}")
            for prediction in oof:
                source = expected_rows[(prediction["session_id"], prediction["seq_num"])]
                if (prediction["child_id"] != source["child_id"] or
                        prediction["fold_id"] != assignments[source["child_id"]] or
                        prediction["y_true"] != source["target"]["is_correct"] or
                        not 0 <= prediction["p_predicted"] <= 1):
                    raise ValueError(f"OOF identity, label or probability mismatch: {arm}/{model}")
    for fold in range(5):
        split = read(experiment / f"experiment/tuned/inner_splits/fold_{fold}.json")
        children = {r["child_id"] for r in split["child_assignments"]}
        if children != {child for child, outer in assignments.items() if outer != fold}:
            raise ValueError("Nested search includes outer test children or omits training children")
    return {"status": "passed", "bound_files_checked": checked,
            "newline_repairs_required": repairs, "children": len(assignments),
            "sessions": len(by_session), "responses": len(rows),
            "labels": dict(Counter(str(r["target"]["is_correct"]) for r in rows)),
            "scope": "real-only; synthetic is not included",
            "numeric_model_reload": "not performed by this audit"}


def run(experiment, config_path, out):
    result = audit(experiment)
    # Import before creating output, so a missing environment leaves no partial run.
    from adaptive_ml.experiments.config import load_experiment_config
    from adaptive_ml.experiments.approval import run_final_tuning, approval_request

    config = load_experiment_config(config_path)
    original = experiment / "experiment/comparison"
    if out.exists() or out.resolve().is_relative_to(experiment.resolve()):
        raise ValueError("Use a new output directory outside the original experiment")
    out.mkdir(parents=True)
    (out / "audit.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    shutil.copyfile(config_path, out / "experiment-config.json")
    copied = out / "comparison"
    shutil.copytree(original, copied)
    comparison = read(copied / "manifest.json")
    for name, expected in comparison["files"].items():
        path = bound_path(copied, name)
        restored = original_bytes(path, expected)
        if restored != path.read_bytes():
            path.write_bytes(restored)
    final = run_final_tuning(experiment / "features", copied, config, out / "final",
                             model_ids=["logistic_regression"],
                             expected_comparison_fingerprint=comparison["comparison_fingerprint"])
    request = approval_request(out / "final", expected_final_fingerprint=final["final_tuning_fingerprint"])
    (out / "approval-request.json").write_text(json.dumps(request, indent=2) + "\n", encoding="utf-8")
    return {"status": "passed", "score_use": "tuning_only", "selection": final["selections"],
            "output": str(out.resolve()), "next": "Review settings before approval and delivery"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-run", type=Path, default=Path("data/report/real/r1-01/experiment"))
    parser.add_argument("--config", type=Path, default=Path("data/report/real/r1-01/experiment-config.json"))
    parser.add_argument("--audit-only", action="store_true")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if not args.audit_only and args.out is None:
        parser.error("--out is required for tuning")
    try:
        result = audit(args.experiment_run) if args.audit_only else run(args.experiment_run, args.config, args.out)
    except (ValueError, OSError, ImportError) as error:
        print(str(error), file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
