"""Validate T9 inference inputs and outputs."""

import json
from collections.abc import Sequence
from copy import deepcopy
from dataclasses import dataclass, field
from math import isfinite
from sys import float_info
from typing import Literal

from ..data.ingest import EXPECTED_SEQ
from ..data.validate import ValidationPolicy, index_bank
from ..features.build import (
    CandidateQuestion, ChildProfile, PriorResponse, SessionContext, validate_history_prefix,
)
from ..models.irt import MODEL_ID as IRT_MODEL_ID
from .reload import validate_model_bundle


CONTRACT_VERSION = "t9-inference-v1"
HistoryMode = Literal["sequential", "frozen_prefix"]


@dataclass(frozen=True)
class HistoryResponse:
    context: SessionContext
    question_id: str
    seq_num: int
    selected_option_id: str
    response_time: int | float
    audio_replays: int


@dataclass(frozen=True)
class InferenceRequest:
    model_id: str
    child_profile: ChildProfile
    response_history: tuple[HistoryResponse, ...]
    candidate_question_ids: tuple[str, ...]
    seq_num: int
    mode: HistoryMode = "sequential"


def read_inference_request(data: str | bytes) -> InferenceRequest:
    """Decode one JSON request without ignoring ambiguous or unknown fields."""
    def unique(pairs):
        values = dict(pairs)
        if len(values) != len(pairs):
            raise ValueError("Duplicate JSON key in inference request")
        return values

    def invalid_constant(value):
        raise ValueError(f"Invalid JSON constant in inference request: {value}")

    def object_value(value):
        if not isinstance(value, dict):
            raise ValueError("Expected an object in inference request")
        return value

    request = object_value(json.loads(data, object_pairs_hook=unique, parse_constant=invalid_constant))
    profile = object_value(request["child_profile"])
    history = request["response_history"]
    candidates = request["candidate_question_ids"]
    if not isinstance(history, list) or not isinstance(candidates, list):
        raise ValueError("response_history and candidate_question_ids must be JSON arrays")
    responses = []
    for value in history:
        row = object_value(value)
        responses.append(HistoryResponse(**{**row, "context": SessionContext(**object_value(row["context"]))}))
    return InferenceRequest(**{
        **request,
        "child_profile": ChildProfile(**{**profile, "context": SessionContext(**object_value(profile["context"]))}),
        "response_history": tuple(responses),
        "candidate_question_ids": tuple(candidates),
    })


def _finite_number(value):
    return (type(value) is float and isfinite(value)
            or type(value) is int and abs(value) <= float_info.max)


@dataclass(frozen=True)
class IRTDiagnostics:
    theta_before: float
    se_before: float

    def __post_init__(self):
        if not _finite_number(self.theta_before):
            raise ValueError("theta_before must be finite")
        if not _finite_number(self.se_before) or self.se_before < 0:
            raise ValueError("se_before must be finite and nonnegative")


@dataclass(frozen=True)
class CandidatePrediction:
    question_id: str
    p_correct: float

    def __post_init__(self):
        if not _finite_number(self.p_correct) or not 0 <= self.p_correct <= 1:
            raise ValueError(f"p_correct for {self.question_id!r} must be finite and in [0, 1]")


@dataclass(frozen=True)
class InferenceResult:
    model_id: str
    model_version: str
    seq_num: int
    predictions: tuple[CandidatePrediction, ...]
    irt: IRTDiagnostics | None
    schema_version: str = field(default=CONTRACT_VERSION, init=False)
    purpose: str = "engineering"
    formal_research_eligible: bool = False


@dataclass(frozen=True)
class PreparedInference:
    model_id: str
    model_version: str
    child_profile: ChildProfile
    response_history: tuple[PriorResponse, ...]
    candidates: tuple[CandidateQuestion, ...]
    mode: HistoryMode
    purpose: str = "engineering"
    formal_research_eligible: bool = False

    def result(
        self, probabilities: Sequence[float], *, irt: IRTDiagnostics | None = None,
    ) -> InferenceResult:
        """Bind one probability per candidate in the original request order."""
        if self.model_id == IRT_MODEL_ID:
            if not isinstance(irt, IRTDiagnostics):
                raise ValueError("IRT predictions require theta_before and se_before")
        elif irt is not None:
            raise ValueError("IRT diagnostics are only available for per_level_irt")
        if len(probabilities) != len(self.candidates):
            raise ValueError("Expected exactly one probability per candidate")
        return InferenceResult(
            self.model_id, self.model_version, self.candidates[0].seq_num,
            tuple(CandidatePrediction(candidate.question_id, probability)
                  for candidate, probability in zip(self.candidates, probabilities, strict=True)),
            irt, self.purpose, self.formal_research_eligible,
        )


class InferenceContract:
    """Bind validation to a verified local Engineering Bundle and bank snapshot."""

    def __init__(self, path, *, expected_model_version: str, bank: dict, trusted_local: bool = False):
        bank_snapshot = deepcopy(bank)
        manifest = validate_model_bundle(
            path, expected_model_version=expected_model_version, bank=bank_snapshot,
            trusted_local=trusted_local,
        )
        self._bind(manifest, bank_snapshot)

    @classmethod
    def _from_validated_manifest(cls, manifest, bank_snapshot):
        """Bind the snapshot already validated by the loader."""
        contract = cls.__new__(cls)
        contract._bind(manifest, bank_snapshot)
        return contract

    def _bind(self, manifest, bank_snapshot):
        source = manifest["input_provenance"]
        self._model_version = manifest["model_version"]
        self._purpose = manifest["purpose"]
        self._formal_research_eligible = manifest["formal_research_eligible"]
        self._model_ids = frozenset(manifest["models"])
        self._bank_version = source["bank_version"]
        self._items = index_bank(bank_snapshot, ValidationPolicy(source["validation_policy_version"]))

    def _question(self, context, question_id, seq_num):
        if not isinstance(question_id, str) or question_id not in self._items:
            raise ValueError(f"Unknown question_id {question_id!r} in the bound bank")
        item = self._items[question_id]
        if not 1 <= item["level"] <= 5:
            raise ValueError(f"Question {question_id!r} must be a formal level 1–5 item")
        return CandidateQuestion(
            context, question_id, item["level"], item["question_type"], item["n_options"], seq_num,
        )

    def _observation(self, row):
        question = self._question(row.context, row.question_id, row.seq_num)
        item = self._items[question.question_id]
        if not isinstance(row.selected_option_id, str) or not any(
            option["option_id"] == row.selected_option_id for option in item["options"]
        ):
            raise ValueError(f"Unknown selected_option_id for history at seq_num {row.seq_num}")
        if type(row.audio_replays) is not int or not 0 <= row.audio_replays <= 2**53 - 1:
            raise ValueError(f"audio_replays at seq_num {row.seq_num} must be a nonnegative safe integer")
        return PriorResponse(
            question, row.selected_option_id == item["correct_option_id"],
            row.response_time, row.audio_replays,
        )

    def prepare(self, request: InferenceRequest) -> PreparedInference:
        """Validate the entire batch and return inputs for T4 and the frozen model."""
        if not isinstance(request, InferenceRequest):
            raise ValueError("Expected an InferenceRequest")
        if not isinstance(request.model_id, str) or request.model_id not in self._model_ids:
            raise ValueError(f"model_id {request.model_id!r} is missing from the bound Bundle")
        profile = request.child_profile
        if not isinstance(profile, ChildProfile) or profile.context.bank_version != self._bank_version:
            raise ValueError("Child profile must use the bound bank_version")
        if type(request.seq_num) is not int or request.seq_num not in EXPECTED_SEQ:
            raise ValueError("seq_num must be an integer from 1 to 10")
        ids = request.candidate_question_ids
        if not isinstance(ids, tuple) or not ids:
            raise ValueError("Provide a nonempty tuple of candidate_question_ids")
        candidates = tuple(self._question(profile.context, item_id, request.seq_num) for item_id in ids)
        if len(set(ids)) != len(ids):
            raise ValueError("candidate_question_ids must be unique")
        history = request.response_history
        if not isinstance(history, tuple) or any(not isinstance(row, HistoryResponse) for row in history):
            raise ValueError("response_history must be a tuple of HistoryResponse records")
        if any(row.context != profile.context for row in history):
            raise ValueError("Prior responses and child profile must share the same session context")
        observations = tuple(self._observation(row) for row in history)
        if len({row.question.question_id for row in observations}) != len(observations):
            raise ValueError("response_history must contain unique question IDs")
        for candidate in candidates:
            validate_history_prefix(profile, observations, candidate, mode=request.mode)
        return PreparedInference(
            request.model_id, self._model_version, profile, observations, candidates, request.mode,
            self._purpose, self._formal_research_eligible,
        )
