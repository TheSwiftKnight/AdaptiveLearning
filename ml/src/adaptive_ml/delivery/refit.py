"""Fit explicitly configured engineering models on a validated full T4 dataset."""

from collections import Counter
from collections.abc import Mapping
from copy import deepcopy
from dataclasses import dataclass, replace
from pathlib import Path

from ..data.ingest import EXPECTED_SEQ, fingerprint
from ..data.validate import ValidationPolicy
from ..features.artifacts import load_feature_dataset
from ..models.config import TrainingConfig, validate_config
from ..models.inputs import TrainingInputs, project_model_inputs, targets
from ..models.registry import REGISTRY, FoldModel, package_versions
from ..models.xgboost_models import MODEL_FEATURE_SETS, validate_refit_rounds


REFIT_VERSION = "t8-refit-v1"
APPROVED_REFIT_VERSION = "t8-approved-refit-v2"


@dataclass(frozen=True)
class RefittedModel:
    model: FoldModel
    diagnostics: dict
    implementation_version: str
    package_versions: dict[str, str]


@dataclass(frozen=True)
class RefitResult:
    configuration: dict
    configuration_fingerprint: str
    input_provenance: dict
    input_raw_sha256: dict[str, str]
    dataset_summary: dict[str, int]
    models: dict[str, RefittedModel]
    features_dir: Path


def refit_models(
    features_dir: str | Path,
    config: TrainingConfig,
    *,
    xgboost_rounds: Mapping[str, int] | None = None,
) -> RefitResult:
    """Refit the requested models in memory using fresh estimators and the master seed."""
    if config.purpose == "research":
        raise ValueError("Research refit requires refit-approved")
    validate_config(config, REGISTRY, test_run=False)
    training = config.document()
    ids = training["models"]
    required = set(ids).intersection(MODEL_FEATURE_SETS)
    if xgboost_rounds is not None and not isinstance(xgboost_rounds, Mapping):
        raise ValueError("xgboost_rounds must be a mapping of model IDs to boosting rounds")
    rounds = {} if xgboost_rounds is None else dict(xgboost_rounds)
    if rounds.keys() != required:
        raise ValueError("Specify boosting rounds for exactly the requested XGBoost models")
    for model_id, count in rounds.items():
        validate_refit_rounds(count, training["model_settings"][model_id])

    features_dir = Path(features_dir).resolve()
    dataset = load_feature_dataset(features_dir)
    if dataset.provenance["source_kind"] not in ("synthetic", "fixture"):
        raise ValueError("Engineering refit requires synthetic or fixture T4 data")
    ValidationPolicy(dataset.provenance["validation_policy_version"])
    session_sizes = Counter(row["session_id"] for row in dataset.rows)
    if any(size != len(EXPECTED_SEQ) for size in session_sizes.values()):
        raise ValueError("Full-data refit requires complete Round 1 sessions")

    configuration = {
        "schema_version": REFIT_VERSION, "purpose": "engineering", "seed": config.master_seed,
        "training_configuration": training, "training_configuration_fingerprint": fingerprint(training),
        "xgboost_rounds": rounds,
    }
    versions = {model_id: package_versions(REGISTRY[model_id]) for model_id in ids}
    groups = tuple(row["child_id"] for row in dataset.rows)
    labels = targets(dataset.rows)
    models = {}
    for model_id in ids:
        spec = REGISTRY[model_id]
        model = spec.factory(training, config.master_seed)
        inputs = TrainingInputs(project_model_inputs(spec, dataset.rows), labels, groups)
        try:
            if model_id in rounds:
                diagnostics = model.fit_full_data(inputs, rounds=rounds[model_id])
            else:
                diagnostics = model.fit(inputs)
        except (ValueError, RuntimeError) as error:
            error.add_note(f"Full-data refit failed for {model_id}")
            raise
        models[model_id] = RefittedModel(model, diagnostics, spec.implementation_version, versions[model_id])

    return RefitResult(
        configuration, fingerprint(configuration), dataset.provenance, dataset.raw_sha256, dataset.summary, models,
        features_dir,
    )


def refit_approved_models(features_dir, experiment, comparison_dir, final_dir, *, approval,
                          expected_approval_fingerprint=None, purpose="engineering"):
    """Bind a manual approval before fitting fresh full-data estimators."""
    from ..experiments.approval import validate_approval
    from ..experiments.features import FeatureProjection
    from ..experiments.search import candidate_configuration, fit_model, projection_spec

    features_dir = Path(features_dir).resolve()
    dataset = load_feature_dataset(features_dir)
    approval = deepcopy(approval)
    final = validate_approval(approval, expected_approval_fingerprint=expected_approval_fingerprint,
                              dataset=dataset, config=experiment, comparison_dir=comparison_dir, final_dir=final_dir)
    source = dataset.provenance
    if purpose == "research":
        if (source["source_kind"] != "real" or not source["formal_research_eligible"]
                or source["formal_round1_eligible_sessions"] != dataset.summary["session_count"]):
            raise ValueError("Research Refit requires eligible current real Round 1 data")
    elif purpose != "engineering" or source["source_kind"] not in ("synthetic", "fixture"):
        raise ValueError("Approved Engineering Refit requires synthetic or fixture T4 data")
    if purpose != experiment.training.purpose:
        raise ValueError("Approved Refit purpose must match the experiment")
    training = experiment.training
    if purpose == "engineering":
        training = replace(training, models=tuple(final["models"]))
    validate_config(training, REGISTRY, test_run=False)
    configuration = {"schema_version": APPROVED_REFIT_VERSION, "purpose": purpose,
                     "seed": experiment.tuning.seed, "training_configuration": training.document(),
                     "training_configuration_fingerprint": training.fingerprint,
                     "approval": approval, "approval_fingerprint": fingerprint(approval),
                     "xgboost_rounds": {}}
    labels = targets(dataset.rows)
    groups = tuple(row["child_id"] for row in dataset.rows)
    models = {}
    for model_id in final["models"]:
        spec = REGISTRY[model_id]
        selection = final["selections"][model_id]
        projection, rounds = None, None
        if selection is None:
            if spec.feature_set is not None:
                raise ValueError(f"Missing approved feature selection for {model_id}")
            settings, seed = training.document(), training.master_seed
        else:
            candidates = experiment.feature_sets.get(model_id, ())
            projection = FeatureProjection(tuple(selection["feature_names"]))
            if projection not in candidates:
                raise ValueError(f"Invalid approved feature projection for {model_id}")
            settings, rounds = candidate_configuration(training, model_id, selection["parameters"])
            seed = experiment.tuning.seed
        if rounds is not None:
            configuration["xgboost_rounds"][model_id] = rounds
        inputs = TrainingInputs(project_model_inputs(projection_spec(spec, projection), dataset.rows), labels, groups)
        model, diagnostics = fit_model(spec, settings, seed, inputs, projection, rounds)
        models[model_id] = RefittedModel(model, diagnostics, spec.implementation_version, package_versions(spec))
    return RefitResult(configuration, fingerprint(configuration), source, dataset.raw_sha256, dataset.summary,
                       models, features_dir)
