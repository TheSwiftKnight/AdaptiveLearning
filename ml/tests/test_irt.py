import json
import subprocess
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from adaptive_ml import cli
from adaptive_ml.data.split import load_splits
from adaptive_ml.features.build import SessionContext
from adaptive_ml.models import irt
from adaptive_ml.models.artifacts import load_fold_model
from adaptive_ml.models.config import TrainingConfig, load_training_config
from adaptive_ml.models.inputs import TrainingInputs, targets
from adaptive_ml.models.train import run_training, validate_oof
from conftest import CURRENT_BANK, CURRENT_PLANS, ROOT
from training_support import read_json, read_jsonl, training_inputs


def candidate(seq=1, level=1, options=3, *, session="s1", child="child", condition="R1"):
    return irt.Candidate(SessionContext(session, child, "bank", 1 if condition == "R1" else 2, condition),
                         seq, level, options)


def sample():
    questions = tuple(candidate(seq, level, options, session=session, child=child)
                      for child, session in (("a", "s1"), ("a", "s2"), ("b", "s3"))
                      for seq, (level, options) in enumerate(zip(irt.LEVELS, (3, 6, 9, 3, 9)), 1))
    labels = np.array([1, 1, 0, 0, 0, 1, 0, 1, 0, 0, 1, 1, 0, 1, 0])
    return TrainingInputs(questions, labels, tuple(q.context.child_id for q in questions))


def test_prior_and_response_function():
    weights = np.exp(irt.LOG_PRIOR)
    assert len(irt.THETA) == 161 and (irt.THETA[0], irt.THETA[-1]) == (-8, 8)
    np.testing.assert_allclose(np.diff(irt.THETA), 0.1, atol=2e-15, rtol=0)
    np.testing.assert_allclose(weights, weights[::-1], atol=1e-15, rtol=0)
    assert weights.sum() == pytest.approx(1)
    assert weights @ irt.THETA == pytest.approx(0, abs=1e-15)
    assert weights @ irt.THETA**2 == pytest.approx(1, abs=1e-12)
    for count in irt.OPTION_COUNTS:
        assert irt.response_probability(-1000, 0, count) == 1 / count
        assert irt.response_probability(1000, 0, count) == 1
        assert irt.response_probability(0, 0, count) == pytest.approx((1 + 1/count)/2)
        assert irt.response_probability(-1, 0, count) < irt.response_probability(0, 0, count)
        assert irt.response_probability(0, 1, count) < irt.response_probability(0, 0, count)


@pytest.mark.parametrize("changes", [{"level": 0}, {"level": 6}, {"level": True},
                                    {"n_options": 1}, {"n_options": None}, {"n_options": 3.0},
                                    {"seq_num": 0}, {"seq_num": 11}, {"seq_num": "2"}])
def test_invalid_candidate(changes):
    with pytest.raises(ValueError):
        replace(candidate(), **changes)


def test_invalid_label():
    with pytest.raises(ValueError, match="boolean label"):
        irt.Observation(candidate(), 1)
    with pytest.raises(ValueError, match="aligned integers"):
        irt.PerLevelIRT().fit(replace(sample(), targets=np.full(15, 2)))


def test_child_marginal_matches_independent_row_calculation():
    data = sample()
    b = np.array([0.2, -1.3, 1.7, 0.4, -0.9])
    grid = np.arange(-80, 81) / 10
    weights = np.exp(-grid**2 / 2)
    weights /= weights.sum()
    likelihoods = {}
    independent = 0
    for question, label in zip(data.values, data.targets):
        guess = 1 / question.n_options
        p = guess + (1 - guess) / (1 + np.exp(b[question.level - 1] - grid))
        term = p if label else 1 - p
        likelihoods.setdefault(question.context.child_id, np.ones(161))[:] *= term
        independent -= np.log(weights @ term)
    marginal = -sum(np.log(weights @ vector) for vector in likelihoods.values())
    loss, _ = irt.objective(b, irt.child_counts(data.values, data.targets))
    assert loss == pytest.approx(marginal + b @ b / 18, abs=1e-12, rel=0)
    assert marginal != pytest.approx(independent)
    reversed_counts = irt.child_counts(data.values[::-1], data.targets[::-1])
    np.testing.assert_array_equal(reversed_counts, irt.child_counts(data.values, data.targets))


@pytest.mark.parametrize("b", [np.zeros(5), np.array([0.2, -1.3, 1.7, 0.4, -0.9])])
def test_analytical_gradient(b):
    data = sample()
    counts = irt.child_counts(data.values, data.targets)
    analytical = irt.objective(b, counts)[1]
    step = 1e-5
    numerical = np.array([(irt.objective(b + e, counts)[0] - irt.objective(b - e, counts)[0]) / (2 * step)
                          for e in np.eye(5) * step])
    np.testing.assert_allclose(analytical, numerical, atol=1e-8, rtol=0)


def test_extreme_likelihood_and_eap_are_finite():
    data = sample()
    extreme = np.array([-1000, 1000, -1000, 1000, -1000], dtype=float)
    loss, gradient = irt.objective(extreme, irt.child_counts(data.values, data.targets))
    assert np.isfinite(loss) and np.isfinite(gradient).all()
    for correct in (True, False):
        history = [irt.Observation(candidate(i, level=(i-1) % 5 + 1), correct) for i in range(1, 11)]
        theta, se = irt.estimate_eap(extreme, history)
        assert np.isfinite(theta) and np.isfinite(se) and se >= 0
        assert irt.posterior_weights(extreme, history).sum() == pytest.approx(1)


def test_optimizer_and_hessian():
    model = irt.PerLevelIRT()
    data = sample()
    report = model.fit(data)
    assert report["optimizer_success"] and report["final_objective"] < report["initial_objective"]
    assert report["final_objective"] == pytest.approx(
        report["marginal_negative_log_likelihood"] + report["regularization_penalty"],
    )
    assert report["gradient_infinity_norm"] <= 1e-4
    assert report["initial_b"] == dict.fromkeys("12345", 0)
    assert report["train_session_count"] == 3
    assert report["single_class_levels"] == [1, 5]
    assert model.difficulty[0] < model.difficulty[4]
    assert report["hessian_positive_definite"] and all(v > 0 for v in report["b_local_sd"].values())
    assert model.fit(data) == report
    matrix = np.diag([1.0, 4, 9, 16, 25])
    hessian = irt.estimate_hessian(lambda b: matrix @ b, model.difficulty)
    np.testing.assert_array_equal(hessian, hessian.T)
    np.testing.assert_allclose(hessian, matrix, atol=1e-9, rtol=0)
    assert irt.uncertainty(hessian)["b_local_sd"] == pytest.approx(dict(zip("12345", (1, .5, 1/3, .25, .2))))


@pytest.mark.parametrize("matrix", [np.eye(4), np.eye(5) * np.nan, np.diag([-1, 1, 1, 1, 1]),
                                     np.diag([1e-11, 1, 1, 1, 1]), np.zeros((5, 5))])
def test_unreliable_uncertainty_is_null(matrix):
    diagnostics = irt.uncertainty(matrix)
    assert diagnostics["b_local_sd"] is None and diagnostics["uncertainty_warning"]


@pytest.mark.parametrize("label", [0, 1])
def test_single_class_policies(label):
    data = replace(sample(), targets=np.full(15, label))
    report = irt.PerLevelIRT().fit(data)
    assert report["single_class_levels"] == list(irt.LEVELS)
    assert any("entire IRT training fold" in warning for warning in report["warnings"])
    with pytest.raises(ValueError, match="single-class training fold"):
        irt.PerLevelIRT("research").fit(data)


def test_missing_level():
    data = sample()
    keep = [i for i, q in enumerate(data.values) if q.level != 3]
    with pytest.raises(ValueError, match=r"Missing IRT difficulty levels: \[3\]"):
        irt.PerLevelIRT().fit(TrainingInputs(tuple(data.values[i] for i in keep),
                                             data.targets[keep], tuple(data.groups[i] for i in keep)))


@pytest.mark.parametrize("false_success", [False, True], ids=["optimizer-error", "gradient-guard"])
def test_optimizer_failure_is_atomic(tmp_path, training_inputs, monkeypatch, capsys, false_success):
    arguments = ["train", "--input", str(training_inputs[0]), "--folds", str(training_inputs[1]),
                 "--config", str(ROOT / "ml/configs/training_smoke.json"), "--purpose", "engineering",
                 "--models", "per_level_irt", "--out", str(tmp_path / "out")]
    monkeypatch.setattr(irt, "minimize", lambda *args, **kwargs: SimpleNamespace(
        success=false_success, status=int(not false_success), message="iteration limit",
        x=np.zeros(5), fun=0., jac=np.zeros(5),
    ))
    with pytest.raises(SystemExit) as exited:
        cli.main(arguments)
    assert exited.value.code == 2
    error = capsys.readouterr().err
    if false_success:
        assert "per_level_irt fold 0: IRT optimization acceptance failed (0)" in error and "gradient norm" in error
    else:
        assert "per_level_irt fold 0: IRT optimization failed (1): iteration limit" in error
    assert not list(tmp_path.iterdir())


def test_optimizer_success_cannot_bypass_gradient_acceptance(monkeypatch):
    monkeypatch.setattr(irt, "minimize", lambda *args, **kwargs: SimpleNamespace(
        success=True, status=0, message="false convergence", x=np.zeros(5), fun=1., jac=np.zeros(5),
    ))
    with pytest.raises(ValueError, match="gradient norm"):
        irt.PerLevelIRT().fit(sample())


def test_eap_plugin_and_invalid_history():
    b = np.zeros(5)
    model = irt.PerLevelIRT(difficulty=b)
    answer = irt.Observation(candidate(), True)
    wrong = replace(answer, correct=False)
    assert model.predict(candidate(), ()) == (pytest.approx(2/3), {"theta_before": 0, "se_before": 1})
    assert irt.estimate_eap(b, [answer])[0] > 0 > irt.estimate_eap(b, [wrong])[0]
    target = candidate(4)
    p, diagnostics = model.predict(target, [answer])  # A valid strict prefix with a gap before the candidate.
    assert p == irt.response_probability(diagnostics["theta_before"], 0, 3)
    assert diagnostics["se_before"] >= 0
    for history in ([answer, answer], [irt.Observation(candidate(2), True), answer],
                    [irt.Observation(candidate(session="s2"), True)],
                    [irt.Observation(candidate(child="other"), True)],
                    [irt.Observation(candidate(condition="B"), True)]):
        with pytest.raises(ValueError, match="same-session"):
            model.predict(target, history)
    with pytest.raises(ValueError, match="prior prefix"):
        model.predict(candidate(), [answer])


def fit_partition(rows):
    inputs = TrainingInputs(irt.project_candidates(rows), targets(rows), tuple(row["child_id"] for row in rows))
    model = irt.PerLevelIRT()
    return model, model.fit(inputs)


def test_held_out_mutation_and_numeric_order(training_inputs):
    fold = load_splits(*training_inputs).get_fold(0)
    baseline, _ = fit_partition(fold.train_records)
    rows = fold.test_records
    original, replay_info = irt.replay(baseline, rows)
    reversed_predictions, _ = irt.replay(baseline, rows[::-1])
    assert original == reversed_predictions[::-1]
    assert replay_info["cold_start_prediction_count"] == replay_info["session_reset_count"]
    # Change the held-out label at position 3 and add a second (independent) session.
    index = next(i for i, row in enumerate(rows) if row["seq_num"] == 3)
    altered = deepcopy(rows)
    altered[index]["target"]["is_correct"] ^= True
    replayed, _ = irt.replay(baseline, altered)
    sid = rows[index]["session_id"]
    for row, old, new in zip(rows, original, replayed, strict=True):
        if row["session_id"] != sid or row["seq_num"] <= 3:
            assert old == new
    assert replayed[index + 1] != original[index + 1]
    second = tuple({**row, "session_id": sid + "-2"} for row in rows if row["session_id"] == sid)
    extended, info = irt.replay(baseline, (*altered, *second))
    assert info["session_reset_count"] == replay_info["session_reset_count"] + 1
    assert extended[len(rows):] == [result for row, result in zip(rows, original) if row["session_id"] == sid]
    with pytest.raises(ValueError, match="Duplicate"):
        irt.replay(baseline, (*rows, rows[0]))


@pytest.fixture
def irt_run(tmp_path, training_inputs):
    out = tmp_path / "out"
    run_training(*training_inputs, TrainingConfig("engineering", "smoke", 42, (irt.MODEL_ID,)), out)
    return out


def test_runner_held_out_mutation_preserves_calibration(irt_run, training_inputs, tmp_path, monkeypatch):
    split = load_splits(*training_inputs)
    original_get_fold = type(split).get_fold

    def mutated_get_fold(self, fold_id):
        fold = original_get_fold(self, fold_id)
        if fold_id != 0:
            return fold
        held_out = deepcopy(fold.test_records)
        row = next(row for row in held_out if row["seq_num"] == 3)
        row["target"]["is_correct"] ^= True
        return fold._replace(test_records=held_out)

    monkeypatch.setattr(type(split), "get_fold", mutated_get_fold)
    out = tmp_path / "mutated"
    run_training(*training_inputs, TrainingConfig("engineering", "smoke", 42, (irt.MODEL_ID,)), out)
    relative = f"{irt.MODEL_ID}/fold_0"
    for filename in ("fold_manifest.json", "parameters.json"):
        assert read_json(irt_run / relative / filename) == read_json(out / relative / filename)
    oof_path = f"{irt.MODEL_ID}/oof_predictions.jsonl"
    original, mutated = read_jsonl(irt_run / oof_path), read_jsonl(out / oof_path)
    changed_labels = [left for left, right in zip(original, mutated, strict=True)
                      if left["y_true"] != right["y_true"]]
    assert len(changed_labels) == 1 and changed_labels[0]["seq_num"] == 3
    changed_session = changed_labels[0]["session_id"]
    changed_predictions = [left for left, right in zip(original, mutated, strict=True)
                           if left["p_predicted"] != right["p_predicted"]]
    assert changed_predictions
    assert all(row["session_id"] == changed_session and row["seq_num"] > 3 for row in changed_predictions)


@pytest.mark.parametrize("field,value", [("theta_step", 0.2), ("prediction_policy", "integrated"),
                                         ("optimizer_gtol", 1e-4), ("optimizer_ftol", 1e-14),
                                         ("gradient_acceptance_atol", 1e-3)])
def test_config_rejects_irt_profile_changes(tmp_path, field, value):
    config = read_json(ROOT / "ml/configs/training_full.json")
    config["model_settings"][irt.MODEL_ID][field] = value
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError, match="match the approved settings"):
        load_training_config(path, purpose="engineering")


@pytest.mark.parametrize("field,value", [
    ("difficulty_by_level", {"1": 0}), ("difficulty_by_level", dict.fromkeys("123456", 0)),
    ("difficulty_by_level", {**dict.fromkeys("12345", 0), "3": True}),
    ("difficulty_by_level", {**dict.fromkeys("12345", 0), "1": float("inf")}),
    ("profile", {**irt.PROFILE, "theta_grid_size": 81}),
    ("profile", {**irt.PROFILE, "ability_prior_sd": 2.0}),
    ("profile", {**irt.PROFILE, "prediction_policy": "integrated"}),
    ("schema_version", "future-irt"), ("model_id", "per_level_mean"),
])
def test_invalid_codec_payload(tmp_path, field, value):
    model = irt.PerLevelIRT(config_fingerprint="a" * 64, difficulty=np.zeros(5))
    path = tmp_path / "parameters.json"
    irt.save_model(model, path)
    doc = read_json(path)
    path.write_text(json.dumps({**doc, field: value}))
    with pytest.raises(ValueError, match="IRT"):
        irt.load_model(path)


def test_reload_and_oof_validation(irt_run, training_inputs):
    split = load_splits(*training_inputs)
    root = read_json(irt_run / "manifest.json")
    binding = {"expected_dataset": root["feature_dataset_fingerprint"], "expected_split": root["split_fingerprint"]}
    restored = load_fold_model(irt_run, irt.MODEL_ID, 0, **binding)
    rows = read_jsonl(irt_run / irt.MODEL_ID / "oof_predictions.jsonl")
    replayed, _ = irt.replay(restored, split.get_fold(0).test_records)
    np.testing.assert_allclose(
        [(p, *d.values()) for p, d in replayed],
        [(r["p_predicted"], r["diagnostics"]["theta_before"], r["diagnostics"]["se_before"])
         for r in rows if r["fold_id"] == 0], atol=1e-12, rtol=0,
    )
    rows[0]["diagnostics"]["se_before"] = -1
    with pytest.raises(ValueError, match="invalid OOF ability"):
        validate_oof({irt.MODEL_ID: rows}, split)
    for field in binding:
        with pytest.raises(ValueError, match="fingerprint mismatch"):
            load_fold_model(irt_run, irt.MODEL_ID, 0, **{**binding, field: "wrong"})
    codec_path = irt_run / irt.MODEL_ID / "fold_0/parameters.json"
    codec_path.write_bytes(codec_path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="artifact raw SHA-256 mismatch"):
        load_fold_model(irt_run, irt.MODEL_ID, 0, **binding)


def parity_differences(vectors):
    cases, expected = [], []
    for b in vectors:
        for size, labels in ((0, "mixed"), (1, "mixed"), (3, "mixed"), (10, "mixed"),
                             (10, "correct"), (10, "incorrect")):
            history, ts_history = [], []
            for i in range(size):
                level, count = i % 5 + 1, irt.OPTION_COUNTS[i % 3]
                correct = labels == "correct" or (labels == "mixed" and i % 3 != 0)
                history.append(irt.Observation(candidate(i + 1, level, count), correct))
                ts_history.append({"difficulty": float(b[level - 1]), "optionCount": count, "correct": correct})
            theta, se = irt.estimate_eap(b, history)
            for level in irt.LEVELS:
                for count in irt.OPTION_COUNTS:
                    cases.append([ts_history, {"difficulty": float(b[level - 1]), "optionCount": count}])
                    expected.append([theta, se, irt.response_probability(theta, b[level - 1], count)])
    return np.abs(typescript_irt_cases(cases) - expected).max(axis=0)


def typescript_irt_cases(cases):
    module = (ROOT / "web/src/adaptive/irt.ts").as_uri()
    script = f"""
import {{ readFileSync }} from 'node:fs'
import {{ estimateAbility, probability }} from {json.dumps(module)}
const cases = JSON.parse(readFileSync(0, 'utf8'))
process.stdout.write(JSON.stringify(cases.map(([history, candidate]) => {{
    const {{ theta, se }} = estimateAbility(history)
    return [theta, se, probability(theta, candidate)]
}})))
"""
    process = subprocess.run(["node", "--experimental-strip-types", "--input-type=module", "--eval", script],
                             input=json.dumps(cases), text=True, capture_output=True, check=True, timeout=30)
    actual = np.asarray(json.loads(process.stdout), dtype=float)
    assert actual.shape == (len(cases), 3) and np.isfinite(actual).all()
    return actual


def test_actual_typescript_parity(irt_run):
    paths = [ROOT / "models/item_params_mock_v1.json", irt_run / irt.MODEL_ID / "fold_0/parameters.json"]
    vectors = [[read_json(path)["difficulty_by_level"][str(level)] for level in irt.LEVELS] for path in paths]
    np.testing.assert_allclose(parity_differences(vectors), np.zeros(3), atol=1e-6, rtol=0)


def test_nine_grid_session_parity():
    bank, plans = map(read_json, (CURRENT_BANK, CURRENT_PLANS))
    mock = read_json(ROOT / "models/item_params_mock_v1.json")
    assert mock["model_version"] == "mock-v4-nine-grid-bridge"
    assert mock["bank_version"] == bank["bank_version"] == plans["bank_version"] == "prototype-0.5.0"
    b = np.array([mock["difficulty_by_level"][str(level)] for level in irt.LEVELS])
    np.testing.assert_array_equal(b, [-1.8, -1.1, -0.4, 0.3, 1.0])
    model = irt.PerLevelIRT(difficulty=b)
    items = {item["item_id"]: item for item in bank["items"]}
    cases, expected = [], []
    for index, plan in enumerate(plans["round1"][:2]):
        context = SessionContext(f"session-{index}", "child", bank["bank_version"], 1, "R1")
        history, ts_history = [], []
        assert len(plan) == 10
        for seq, item_id in enumerate(plan, 1):
            item = items[item_id]
            assert item["n_options"] == 9
            question = irt.Candidate(context, seq, item["level"], item["n_options"])
            ts_question = {"difficulty": b[question.level - 1], "optionCount": question.n_options}
            p, state = model.predict(question, tuple(history))
            cases.append((list(ts_history), ts_question))
            expected.append([state["theta_before"], state["se_before"], p])
            correct = item["options"][(seq - 1) % 9]["option_id"] == item["correct_option_id"]
            history.append(irt.Observation(question, correct))
            ts_history.append({**ts_question, "correct": correct})
            theta, se = irt.estimate_eap(b, history)
            cases.append((list(ts_history), ts_question))
            expected.append([theta, se, irt.response_probability(theta, ts_question["difficulty"], 9)])
    actual = typescript_irt_cases(cases)
    np.testing.assert_array_equal(actual[[0, 20], :2], [[0, 1], [0, 1]])
    assert not np.array_equal(actual[19, :2], [0, 1])
    np.testing.assert_allclose(actual, expected, atol=1e-6, rtol=0)

@pytest.mark.parametrize("version,ftol", [("t6-config-v4", 1e-12), ("t6-config-v5", 1e-13)])
def test_versioned_optimizer_and_codec(tmp_path, monkeypatch, version, ftol):
    document = read_json(ROOT / "ml/configs/training_full.json")
    document["schema_version"] = version
    profile = document["model_settings"][irt.MODEL_ID]
    profile["optimizer_ftol"] = ftol
    path = tmp_path / "config.json"
    path.write_text(json.dumps(document))
    config = load_training_config(path, purpose="engineering")
    if version == "t6-config-v4":
        with pytest.raises(ValueError, match="current training configuration"):
            load_training_config(path, purpose="research")
    model = irt.make_model(config.document(), 42)
    minimize = irt.minimize

    def observed(*args, **kwargs):
        assert kwargs["options"] == {"ftol": ftol, "gtol": 1e-6, "maxiter": 500}
        return minimize(*args, **kwargs)

    monkeypatch.setattr(irt, "minimize", observed)
    diagnostics = model.fit(sample())
    artifact = tmp_path / "parameters.json"
    irt.save_model(model, artifact)
    restored = irt.load_model(artifact)
    fold = {"configuration": config.document(), "training_diagnostics": diagnostics}
    irt.validate_loaded_model(restored, fold)
    assert restored.profile == profile
    other = "t6-config-v4" if version == "t6-config-v5" else "t6-config-v5"
    tampered = read_json(artifact)
    tampered["profile"] = dict(irt.PROFILES[other])
    artifact.write_text(json.dumps(tampered))
    with pytest.raises(ValueError, match="fold manifest"):
        irt.validate_loaded_model(irt.load_model(artifact), fold)
    document["schema_version"] = other
    path.write_text(json.dumps(document))
    with pytest.raises(ValueError, match="approved settings"):
        load_training_config(path, purpose="engineering")


def test_current_fold_three_numerical_acceptance(tmp_path):
    from training_support import pipeline

    features, folds = pipeline(tmp_path, children=140)
    split = load_splits(features, folds)
    assert split.report["fingerprints"]["split_fingerprint"] == "afddb680c002846ee7397e5cf80dc3a18c2a948aedfb0b48ef058367b313cd13"
    assert split.report["input_provenance"]["feature_dataset_fingerprint"] == "f04b8e3562fb5bb457f239c47d97dd06af5fb5921e609a5251a81cf284528bbc"
    records = split.get_fold(3).train_records
    candidates = irt.project_candidates(records)
    groups = tuple(q.context.child_id for q in candidates)
    assert (len(records), len(set(groups))) == (1120, 112)
    inputs = TrainingInputs(candidates, targets(records), groups, 3)
    try:
        previous = irt.PerLevelIRT(profile=irt.HISTORICAL_PROFILE).fit(inputs)
    except ValueError as error:
        assert "IRT optimization acceptance failed" in str(error) and "gradient norm" in str(error)
    else:
        assert previous["gradient_infinity_norm"] <= 1e-4
    diagnostics = irt.PerLevelIRT().fit(inputs)
    assert diagnostics["optimizer_success"]
    assert diagnostics["gradient_infinity_norm"] <= 1e-4
    assert diagnostics["final_objective"] <= diagnostics["initial_objective"]
    assert diagnostics["final_objective"] <= 714.9707547566666 + 1e-9

    config = load_training_config(ROOT / "ml/configs/training_full.json", purpose="engineering")
    out = tmp_path / "six-models"
    run_training(features, folds, config, out)
    report = read_json(out / "training_report.json")
    assert len(report["models"]) == 6 and len(report["integrity"]) == 10
    assert all(report["integrity"].values())
    for model, details in report["models"].items():
        assert details["oof_count"] == 1400
        assert len(report["folds"][model]) == 5
        assert all(fold["reload_verified"] for fold in report["folds"][model])
    parameters = [read_json(ROOT / "models/item_params_mock_v1.json")["difficulty_by_level"]]
    parameters.extend(fold["training_diagnostics"]["estimated_b"] for fold in report["folds"][irt.MODEL_ID])
    differences = parity_differences([[p[str(level)] for level in irt.LEVELS] for p in parameters])
    np.testing.assert_allclose(differences, np.zeros(3), atol=1e-6, rtol=0)


def test_run_and_fold_config_binding(irt_run):
    manifest = read_json(irt_run / "manifest.json")
    path = irt_run / "training_config.json"
    config = read_json(path)
    config["schema_version"] = "t6-config-v4"
    config["model_settings"][irt.MODEL_ID] = dict(irt.HISTORICAL_PROFILE)
    from adaptive_ml.models.artifacts import raw_sha256, write_json

    write_json(path, config)
    manifest["artifact_raw_sha256"][path.name] = raw_sha256(path)
    write_json(irt_run / "manifest.json", manifest)
    with pytest.raises(ValueError, match="configuration fingerprint mismatch"):
        load_fold_model(irt_run, irt.MODEL_ID, 0, expected_dataset=manifest["feature_dataset_fingerprint"],
                        expected_split=manifest["split_fingerprint"])
