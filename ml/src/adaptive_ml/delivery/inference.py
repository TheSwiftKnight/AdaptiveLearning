"""Score candidate batches with a frozen local Engineering Bundle."""

from copy import deepcopy
from pathlib import Path

from ..features.build import build_one
from ..experiments.features import FeatureProjection
from ..experiments.search import projection_spec
from ..models import irt
from ..models.inputs import probabilities, project_model_inputs
from ..models.registry import REGISTRY
from .bundle import PROJECTED_BUNDLE_VERSIONS
from .inference_contract import IRTDiagnostics, InferenceContract, InferenceRequest, InferenceResult
from .reload import load_model_bundle_with_manifest


class InferencePredictor:
    """Load once and score independent, explicitly supplied session prefixes."""

    def __init__(
        self, path: str | Path, *, expected_model_version: str, bank: dict, trusted_local: bool = False,
    ):
        bank_snapshot = deepcopy(bank)
        manifest, self._models = load_model_bundle_with_manifest(
            path, expected_model_version=expected_model_version, bank=bank_snapshot,
            trusted_local=trusted_local,
        )
        self._contract = InferenceContract._from_validated_manifest(manifest, bank_snapshot)
        self._specs = {model_id: REGISTRY[model_id] for model_id in self._models}
        if manifest.get("schema_version") in PROJECTED_BUNDLE_VERSIONS:
            for model_id, metadata in manifest["models"].items():
                if metadata["feature_set"] == "custom":
                    projection = FeatureProjection(tuple(metadata["ordered_feature_names"]))
                    self._specs[model_id] = projection_spec(REGISTRY[model_id], projection)

    def predict(self, request: InferenceRequest) -> InferenceResult:
        """Return predictions in request order using only the supplied prior responses."""
        prepared = self._contract.prepare(request)
        model = self._models[prepared.model_id]
        if prepared.model_id == irt.MODEL_ID:
            history = []
            for observation in prepared.response_history:
                question = observation.question
                item = irt.Candidate(
                    question.context, question.seq_num, question.question_difficulty, question.n_options,
                )
                history.append(irt.Observation(item, observation.is_correct))
            theta, se = irt.estimate_eap(model.difficulty, history)
            scores = [
                irt.response_probability(theta, model.difficulty[candidate.question_difficulty - 1], candidate.n_options)
                for candidate in prepared.candidates
            ]
            return prepared.result(scores, irt=IRTDiagnostics(theta, se))

        records = tuple(
            {"features": build_one(
                prepared.child_profile, prepared.response_history, candidate, mode=prepared.mode,
            )}
            for candidate in prepared.candidates
        )
        inputs = project_model_inputs(self._specs[prepared.model_id], records)
        return prepared.result(probabilities(model.predict(inputs), len(records)))
