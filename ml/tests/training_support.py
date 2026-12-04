"""Test-only model implementations and artifact setup for T6."""

import json
from dataclasses import replace

import numpy as np
import pytest

from adaptive_ml.models.artifacts import write_json
from adaptive_ml.models.registry import ModelCodec, ModelSpec
from test_split import _pipeline, _run


def read_json(path):
    return json.loads(path.read_bytes())


def read_jsonl(path):
    return [json.loads(line) for line in path.read_bytes().splitlines()]


class ProbabilityDouble:
    def __init__(self, seed):
        self.seed = seed
        self.fitted = False

    def fit(self, inputs):
        assert not self.fitted
        self.fitted = True
        self.probability = (int(inputs.targets.sum()) + self.seed % 3) / (len(inputs.targets) + 2)
        return {"test_double": True}

    def predict(self, values):
        assert self.fitted and isinstance(values, np.ndarray)
        return np.minimum(1, self.probability + values[:, 3] / 1000)


def save_model(model, path):
    write_json(path, {"seed": model.seed, "probability": model.probability})


def load_model(path):
    saved = read_json(path)
    model = ProbabilityDouble(saved["seed"])
    model.probability = saved["probability"]
    model.fitted = True
    return model


CODEC = ModelCodec("test-probability-json-v1", "test_model.json", save_model, load_model)
REGISTRY = {
    model_id: ModelSpec(model_id, "tabular", feature_set, lambda _, seed: ProbabilityDouble(seed),
                       CODEC, implementation_version="test-double-v1")
    for model_id, feature_set in (("test_optimized", "optimized"), ("test_static", "static"))
}
MODEL_IDS = tuple(REGISTRY)


def failing_registry(operation, seed=43):
    class FailingModel(ProbabilityDouble):
        def fit(self, inputs):
            if operation == "fit" and self.seed == seed:
                raise RuntimeError("injected failure")
            return {**super().fit(inputs), "warnings": ["test diagnostic"]}

        def predict(self, values):
            if operation == "predict" and self.seed == seed:
                return [float("nan")] * len(values)
            return super().predict(values)

    def save(model, path):
        if operation == "serialize" and model.seed == seed:
            raise OSError("injected failure")
        save_model(model, path)

    def load(path):
        model = load_model(path)
        if operation == "reload" and model.seed == seed:
            model.probability *= 0.5
        return model

    return {key: replace(spec, codec=replace(CODEC, save=save, load=load),
                         factory=lambda _, seed: FailingModel(seed)) for key, spec in REGISTRY.items()}


def pipeline(tmp, *, children=5, source="synthetic", mode="formal"):
    features = _pipeline(tmp, children, source_kind=source)
    return features, _run("split", tmp / "folds", input=features, mode=mode)


@pytest.fixture(scope="module")
def training_inputs(tmp_path_factory):
    return pipeline(tmp_path_factory.mktemp("t6-inputs"))
