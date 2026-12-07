"""Calculate features from data available before a candidate is answered."""

from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from statistics import mean
from typing import Literal

from ..data.ingest import EXPECTED_SEQ
from .schema import FEATURE_GROUPS, QUESTION_TYPES


@dataclass(frozen=True)
class SessionContext:
    session_id: str
    child_id: str
    bank_version: str
    round: int
    condition: str

    def __post_init__(self):
        for value in (self.session_id, self.child_id, self.bank_version):
            if not isinstance(value, str) or not value.strip():
                raise ValueError("Session context requires nonempty session, child and bank identities")
        if type(self.round) is not int or (self.round, self.condition) not in ((1, "R1"), (2, "A"), (2, "B")):
            raise ValueError("Invalid round/condition in session context")


@dataclass(frozen=True)
class ChildProfile:
    context: SessionContext
    age_month: int

    def __post_init__(self):
        if not isinstance(self.context, SessionContext):
            raise ValueError("Child profile requires a SessionContext")
        if type(self.age_month) is not int or not 24 <= self.age_month <= 96:
            raise ValueError("age_month must be an integer from 24 to 96")


@dataclass(frozen=True)
class CandidateQuestion:
    context: SessionContext
    question_id: str
    question_difficulty: int
    question_type: str
    n_options: int
    seq_num: int

    def __post_init__(self):
        if not isinstance(self.context, SessionContext):
            raise ValueError("Candidate question requires a SessionContext")
        if not isinstance(self.question_id, str) or not self.question_id.strip():
            raise ValueError("question_id must be a nonempty string")
        if type(self.question_difficulty) is not int or self.question_difficulty not in range(1, 7):
            raise ValueError("question_difficulty must be a formal level from 1 to 6")
        if self.question_type not in QUESTION_TYPES:
            raise ValueError("Unknown or practice question_type")
        if type(self.n_options) is not int or self.n_options not in (3, 6, 9):
            raise ValueError("n_options must be 3, 6 or 9")
        if type(self.seq_num) is not int or self.seq_num not in EXPECTED_SEQ:
            raise ValueError("seq_num must be an integer from 1 to 10")


@dataclass(frozen=True)
class PriorResponse:
    question: CandidateQuestion
    is_correct: bool
    response_time: int | float
    audio_replays: int

    def __post_init__(self):
        if not isinstance(self.question, CandidateQuestion):
            raise ValueError("Prior response requires its CandidateQuestion metadata")
        if type(self.is_correct) is not bool:
            raise ValueError("is_correct must be boolean")
        rt = self.response_time
        if not ((type(rt) is int and 0 <= rt < 10**308)
                or (type(rt) is float and isfinite(rt) and rt >= 0)):
            raise ValueError("response_time must be a nonnegative finite number in seconds")
        if type(self.audio_replays) is not int or self.audio_replays < 0:
            raise ValueError("audio_replays must be a nonnegative integer")


def _static(profile, history, candidate):
    return (profile.age_month, candidate.question_difficulty, candidate.n_options, candidate.seq_num,
            *(int(candidate.question_type == name) for name in QUESTION_TYPES))


def _historical_basic(profile, history, candidate):
    if not history:
        return (0, None, None, None, None)
    recent = history[-3:]
    try:
        return (
            len(history),
            sum(response.is_correct for response in history) / len(history),
            sum(response.is_correct for response in recent) / len(recent),
            float(mean(response.response_time for response in history)),
            float(mean(response.audio_replays for response in history)),
        )
    except OverflowError as error:
        raise ValueError("History mean cannot be represented as a finite float") from error


GROUP_BUILDERS = {"static": _static, "historical_basic": _historical_basic}


def validate_history_prefix(
    profile: ChildProfile,
    prior_responses: Sequence[PriorResponse],
    candidate: CandidateQuestion,
    *,
    mode: Literal["sequential", "frozen_prefix"] = "sequential",
) -> None:
    """Validate an ordered, same-session prefix before using its observations."""
    if mode not in ("sequential", "frozen_prefix"):
        raise ValueError(f"Unknown feature construction mode: {mode!r}")
    if candidate.context != profile.context:
        raise ValueError("Candidate and profile session contexts differ")
    if any(response.question.context != profile.context for response in prior_responses):
        raise ValueError("Prior response and candidate session contexts differ")
    if any(response.question.seq_num != seq or response.question.question_id == candidate.question_id
           for seq, response in enumerate(prior_responses, start=1)):
        raise ValueError("History must be an ordered contiguous prefix excluding the candidate")
    if len(prior_responses) >= candidate.seq_num:
        raise ValueError("History includes the candidate position or future responses")
    if mode == "sequential" and len(prior_responses) != candidate.seq_num - 1:
        raise ValueError("Sequential history must contain every prior response")


def build_one(
    profile: ChildProfile,
    prior_responses: Sequence[PriorResponse],
    candidate: CandidateQuestion,
    *,
    mode: Literal["sequential", "frozen_prefix"] = "sequential",
) -> dict[str, int | float | None]:
    """Return candidate features using an already ordered, same-session prefix."""
    validate_history_prefix(profile, prior_responses, candidate, mode=mode)
    return {
        field.name: value
        for group, definitions in FEATURE_GROUPS.items()
        for field, value in zip(definitions, GROUP_BUILDERS[group](profile, prior_responses, candidate), strict=True)
    }
