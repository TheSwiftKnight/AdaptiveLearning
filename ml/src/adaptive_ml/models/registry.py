"""Model contracts and the production registry."""

from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from types import MappingProxyType
from typing import Protocol

from .inputs import TrainingInputs
from . import irt, mean, sklearn_models, xgboost_models


class FoldModel(Protocol):
    def fit(self, inputs: TrainingInputs) -> dict: ...


@dataclass(frozen=True)
class ModelCodec:
    format: str
    filename: str
    save: Callable[[FoldModel, Path], None]
    load: Callable[[Path], FoldModel]
    validate_loaded: Callable[[FoldModel, dict], None] | None = None


@dataclass(frozen=True)
class ModelSpec:
    model_id: str
    input_contract: str
    feature_set: str | None = None
    factory: Callable[[dict, int], FoldModel] | None = None
    codec: ModelCodec | None = None
    dependencies: tuple[str, ...] = ()
    implementation_version: str | None = None
    structured_projection: Callable[[tuple[dict, ...]], object] | None = None
    identity_diagnostics: tuple[str, ...] = ()
    record_projection: Callable[[tuple[dict, ...]], object] | None = None
    sequential_replay: Callable[[FoldModel, tuple[dict, ...]], tuple[list, dict]] | None = None

    @property
    def implemented(self):
        return self.factory is not None and self.codec is not None and self.implementation_version is not None


def _sklearn_spec(model_id):
    return ModelSpec(
        model_id, "tabular", "optimized", partial(sklearn_models.make_model, model_id),
        ModelCodec("sklearn-pipeline-joblib-v1", "pipeline.joblib", sklearn_models.save_model,
                   partial(sklearn_models.load_model, model_id)),
        dependencies=("scikit-learn", "joblib", "scipy"), implementation_version="t6-baseline-v1",
    )


def _xgboost_spec(model_id, feature_set):
    return ModelSpec(
        model_id, "tabular", feature_set, partial(xgboost_models.make_model, model_id),
        ModelCodec("xgboost-json-v1", "model.json", xgboost_models.save_model,
                   partial(xgboost_models.load_model, model_id), xgboost_models.validate_loaded_model),
        dependencies=("xgboost", "scikit-learn", "scipy"), implementation_version="t6-xgboost-v1",
        identity_diagnostics=xgboost_models.IDENTITY_DIAGNOSTICS,
    )


REGISTRY = MappingProxyType({spec.model_id: spec for spec in (
    ModelSpec("per_level_mean", "difficulty", factory=mean.make_model,
              codec=ModelCodec("per-level-mean-json-v1", "parameters.json", mean.save_model, mean.load_model),
              implementation_version="t6-baseline-v1", structured_projection=mean.project_difficulty),
    _sklearn_spec("logistic_regression"),
    _sklearn_spec("random_forest"),
    *(_xgboost_spec(*entry) for entry in xgboost_models.MODEL_FEATURE_SETS.items()),
    ModelSpec(irt.MODEL_ID, "difficulty_n_options_response_history", factory=irt.make_model,
              codec=ModelCodec("per-level-irt-json-v1", "parameters.json", irt.save_model,
                               irt.load_model, irt.validate_loaded_model),
              dependencies=("scipy",), implementation_version="t6-irt-v1",
              identity_diagnostics=irt.IDENTITY_DIAGNOSTICS, record_projection=irt.project_candidates,
              sequential_replay=irt.replay),
)})


def package_versions(spec: ModelSpec) -> dict[str, str]:
    packages = {}
    for name in sorted({"numpy", *spec.dependencies}):
        try:
            packages[name] = version(name)
        except PackageNotFoundError as error:
            raise ValueError(f"{spec.model_id}: required package {name!r} is unavailable") from error
    return packages


def model_specs(test_registry):
    if test_registry is None:
        return REGISTRY
    for model_id, spec in test_registry.items():
        if model_id != spec.model_id or model_id in REGISTRY or not model_id.isascii() or (
            not model_id.startswith("test_") or not model_id.replace("_", "").isalnum()
        ):
            raise ValueError("Injected model IDs must be test_* IDs outside the production registry")
    return test_registry
