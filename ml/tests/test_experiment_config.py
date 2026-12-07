import json

import pytest

from adaptive_ml.evaluation.config import load_evaluation_config
from adaptive_ml.experiments.config import load_experiment_config, resolve_experiment_config
from adaptive_ml.experiments.features import resolve_projection
from adaptive_ml.features.schema import dataset_feature_names, feature_names, project_features
from adaptive_ml.models.config import load_training_config
from conftest import ROOT


CONFIGS = ROOT / "ml/configs"
FULL = CONFIGS / "experiment_full.json"


@pytest.fixture
def document():
    return json.loads(FULL.read_bytes())


@pytest.mark.parametrize("profile,max_rounds", [("full", 500), ("smoke", 20)])
def test_experiment_profiles_preserve_baseline_identity(document, profile, max_rounds):
    document["baseline"] = {"training_budget": profile, "evaluation_profile": profile}
    document["tuning"]["spaces"]["xgboost"]["n_estimators"] = [max_rounds]
    experiment = resolve_experiment_config(document)
    training = load_training_config(CONFIGS / f"training_{profile}.json", purpose="engineering")
    evaluation = load_evaluation_config(CONFIGS / f"evaluation_{profile}.json", purpose="engineering")
    assert experiment.training.fingerprint == training.fingerprint
    assert experiment.evaluation.fingerprint == evaluation.fingerprint
    assert len(experiment.training.models) == 6
    resolved = experiment.document()
    assert resolved["formal_research_eligible"] is False
    assert resolved["feature_schema_version"] == "m2-v1"
    assert resolved["search_families"]["xgboost_static"] == resolved["search_families"]["xgboost_optimized"] == "xgboost"
    assert not {"per_level_mean", "per_level_irt"} & resolved["feature_sets"].keys()


def test_checked_in_defaults_and_fingerprint(document):
    experiment = load_experiment_config(FULL)
    assert (experiment.tuning.outer_folds, experiment.tuning.inner_folds) == (5, 4)
    assert (experiment.tuning.seed, experiment.tuning.primary_metric) == (42, "sequential_brier")
    assert (experiment.tuning.strategy, experiment.tuning.max_trials_per_feature_set) == ("random", 24)
    assert experiment.feature_sets["xgboost_static"][0].names == feature_names("static")
    assert experiment.feature_sets["xgboost_optimized"][0].names == dataset_feature_names()
    document["tuning"]["spaces"]["logistic_regression"]["C"] = [10, 1, 0.1, 0.01]
    assert resolve_experiment_config(document).fingerprint == experiment.fingerprint
    document["tuning"]["seed"] += 1
    changed = resolve_experiment_config(document)
    assert changed.fingerprint != experiment.fingerprint
    assert changed.training.fingerprint == experiment.training.fingerprint


def test_full_custom_and_ablated_feature_projection(document):
    fields = {name: index for index, name in enumerate(dataset_feature_names())}
    fields["historical_accuracy"] = None
    fields["is_correct"] = True
    optimized = resolve_projection({"kind": "optimized"})
    assert len(optimized.names) == 15
    assert optimized.project(fields) == project_features(fields)

    custom = {"kind": "custom", "columns": ["historical_accuracy", "age_month"]}
    ablation = {"kind": "ablation", "base": "optimized", "drop": ["historical_accuracy", "seq_num"]}
    candidates = document["feature_sets"]["logistic_regression"]
    candidates.extend([custom, ablation])
    experiment = resolve_experiment_config(document)
    projections = experiment.feature_sets["logistic_regression"]
    assert any(projection.names == ("age_month", "historical_accuracy") and projection.project(fields) == (0, None)
               for projection in projections)
    assert any(projection.names == tuple(name for name in optimized.names if name not in ablation["drop"])
               for projection in projections)
    candidates.reverse()
    custom["columns"].reverse()
    assert resolve_experiment_config(document).fingerprint == experiment.fingerprint


@pytest.mark.parametrize("candidate", [
    {"kind": "custom", "columns": []},
    {"kind": "custom", "columns": ["age_month", "age_month"]},
    {"kind": "custom", "columns": ["target.is_correct"]},
    {"kind": "custom", "columns": ["child_id"]},
    {"kind": "custom", "columns": ["response_time"]},
    {"kind": "custom", "columns": ["audio_replays"]},
    {"kind": "ablation", "base": "static", "drop": ["historical_accuracy"]},
    {"kind": "ablation", "base": "static", "drop": list(feature_names("static"))},
    {"kind": "optimized", "drop": ["seq_num"]},
])
def test_illegal_feature_projections(candidate):
    with pytest.raises(ValueError):
        resolve_projection(candidate)


def test_static_history_and_duplicate_projection_are_rejected(document):
    document["feature_sets"]["xgboost_static"] = [{"kind": "optimized"}]
    with pytest.raises(ValueError, match="only static"):
        resolve_experiment_config(document)
    document["feature_sets"]["xgboost_static"] = [
        {"kind": "static"}, {"kind": "custom", "columns": list(feature_names("static"))},
    ]
    with pytest.raises(ValueError, match="Duplicate feature projection"):
        resolve_experiment_config(document)


@pytest.mark.parametrize("family,parameter,values", [
    ("logistic_regression", "C", [0]),
    ("logistic_regression", "C", [1, 1.0]),
    ("logistic_regression", "C", [float("nan")]),
    ("logistic_regression", "class_weight", ["auto"]),
    ("logistic_regression", "solver", ["saga"]),
    ("per_level_mean", "smoothing_policy", ["none"]),
    ("random_forest", "min_samples_leaf", [True]),
    ("random_forest", "max_depth", [4.0]),
    ("random_forest", "n_estimators", [301]),
    ("random_forest", "max_features", ["auto"]),
    ("xgboost", "n_estimators", [501]),
    ("xgboost", "learning_rate", [float("inf")]),
    ("xgboost", "subsample", [0.0]),
    ("xgboost", "gamma", [-1]),
    ("xgboost_static", "max_depth", [4]),
])
def test_illegal_search_values(document, family, parameter, values):
    document["tuning"]["spaces"].setdefault(family, {})[parameter] = values
    with pytest.raises(ValueError):
        resolve_experiment_config(document)


def test_grid_budget_and_fixed_xgboost_rounds(document):
    search = document["tuning"]["search"]
    search.update(strategy="grid", max_trials_per_feature_set=4)
    spaces = document["tuning"]["spaces"]
    spaces.update(random_forest={}, xgboost={"n_estimators": [1, 20]})
    with pytest.raises(ValueError, match="exceeds max_trials_per_feature_set"):
        resolve_experiment_config(document)
    spaces["logistic_regression"] = {"C": [0.0001, 100], "class_weight": [None, "balanced"]}
    document["baseline"]["training_budget"] = "smoke"
    assert resolve_experiment_config(document).tuning.strategy == "grid"
    spaces["xgboost"]["n_estimators"] = [21]
    with pytest.raises(ValueError, match="Invalid candidate value for xgboost.n_estimators"):
        resolve_experiment_config(document)
    del spaces["xgboost"]["n_estimators"]
    with pytest.raises(ValueError, match="required for fixed-round tuning"):
        resolve_experiment_config(document)


def test_tie_breaking_is_deterministic_and_uses_unrounded_scores(document):
    document["tuning"]["primary_metric"] = "sequential_log_loss"
    tuning = resolve_experiment_config(document).tuning
    score = 0.2
    one = ("age_month",)
    two = (*one, "seq_num")
    first = {"C": 0.1, "class_weight": None}
    second = {"C": 1.0, "class_weight": None}
    assert tuning.rank_key(score, two, second) < tuning.rank_key(score + 1e-14, one, first)
    assert tuning.rank_key(score, one, second) < tuning.rank_key(score, two, first)
    assert tuning.rank_key(score, one, first) < tuning.rank_key(score, one, second)
    with pytest.raises(ValueError, match="finite"):
        tuning.rank_key(float("nan"), one, first)


@pytest.mark.parametrize("key,value", [
    ("outer_folds", 1), ("inner_folds", 6), ("seed", True), ("seed", 2**32), ("primary_metric", "roc_auc"),
])
def test_invalid_policy(document, key, value):
    document["tuning"][key] = value
    with pytest.raises(ValueError):
        resolve_experiment_config(document)


def test_research_uses_full_profile_and_rejects_duplicate_nested_json_keys(document, tmp_path):
    document["purpose"] = "research"
    config = resolve_experiment_config(document)
    assert config.training.purpose == config.evaluation.purpose == "research"
    assert not config.document()["formal_research_eligible"]
    document["baseline"]["training_budget"] = "smoke"
    with pytest.raises(ValueError, match="full budget"):
        resolve_experiment_config(document)
    path = tmp_path / "experiment.json"
    path.write_text('{"tuning":{"seed":42,"seed":43}}', encoding="utf-8")
    with pytest.raises(ValueError, match="Duplicate configuration key"):
        load_experiment_config(path)
