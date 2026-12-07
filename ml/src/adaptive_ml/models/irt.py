"""Calibrate five shared IRT difficulties and predict from same-session response prefixes."""

import json
from dataclasses import dataclass
from math import isfinite
from types import MappingProxyType

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit, log_expit, logsumexp

from ..data.ingest import EXPECTED_SEQ, canonical, fingerprint
from ..features.build import SessionContext
from .inputs import binary_training_labels


MODEL_ID = "per_level_irt"
PARAMETER_VERSION = "t6-per-level-irt-v1"
FIT_DIAGNOSTICS_REF = "fold_manifest.json#training_diagnostics"
LEVELS = (1, 2, 3, 4, 5)
OPTION_COUNTS = (3, 6, 9)
HISTORICAL_PROFILE = MappingProxyType({
    "discrimination": 1.0,
    "guessing_policy": "reciprocal_n_options",
    "ability_prior_mean": 0.0,
    "ability_prior_sd": 1.0,
    "difficulty_prior_mean": 0.0,
    "difficulty_prior_sd": 3.0,
    "theta_min": -8.0,
    "theta_max": 8.0,
    "theta_step": 0.1,
    "theta_grid_size": 161,
    "optimizer": "L-BFGS-B",
    "optimizer_maxiter": 500,
    "optimizer_ftol": 1e-12,
    "optimizer_gtol": 1e-6,
    "gradient_acceptance_atol": 1e-4,
    "hessian_step": 1e-4,
    "hessian_condition_limit": 1e10,
    "prediction_policy": "eap_plugin",
    "history_policy": "sequential_predict_then_observe",
})
CONFIG_VERSION = "t6-config-v5"
PROFILE = MappingProxyType({**HISTORICAL_PROFILE, "optimizer_ftol": 1e-13})
PROFILES = MappingProxyType({"t6-config-v4": HISTORICAL_PROFILE, CONFIG_VERSION: PROFILE})


def approved_profile(profile):
    for candidate in PROFILES.values():
        if canonical(dict(candidate)) == canonical(profile):
            return candidate
    raise ValueError("Unsupported IRT profile")


def configured_profile(configuration):
    version = configuration["schema_version"]
    profile = approved_profile(configuration["model_settings"][MODEL_ID])
    if profile is not PROFILES.get(version):
        raise ValueError("Unsupported IRT profile for configuration version")
    return profile


THETA = np.linspace(PROFILE["theta_min"], PROFILE["theta_max"], PROFILE["theta_grid_size"])
LOG_PRIOR = -0.5 * THETA**2
LOG_PRIOR -= logsumexp(LOG_PRIOR)
THETA.flags.writeable = LOG_PRIOR.flags.writeable = False
DIFFICULTY_VARIANCE = PROFILE["difficulty_prior_sd"] ** 2
IDENTITY_DIAGNOSTICS = ("estimated_b", "parameter_schema_version")


@dataclass(frozen=True)
class Candidate:
    context: SessionContext
    seq_num: int
    level: int
    n_options: int

    def __post_init__(self):
        if not isinstance(self.context, SessionContext):
            raise ValueError("IRT candidate requires a session context")
        if type(self.seq_num) is not int or self.seq_num not in EXPECTED_SEQ:
            raise ValueError("Invalid IRT sequence position")
        if type(self.level) is not int or self.level not in LEVELS:
            raise ValueError("IRT difficulty must be an integer from 1 to 5")
        if type(self.n_options) is not int or self.n_options not in OPTION_COUNTS:
            raise ValueError("IRT n_options must be 3, 6 or 9")


@dataclass(frozen=True)
class Observation:
    candidate: Candidate
    correct: bool

    def __post_init__(self):
        if not isinstance(self.candidate, Candidate) or type(self.correct) is not bool:
            raise ValueError("IRT observation requires a candidate and a boolean label")


def project_candidates(records):
    # T4 exposes validated Round 1 records with a globally unique session ID.
    return tuple(Candidate(
        SessionContext(row["session_id"], row["child_id"], row["bank_version"], 1, "R1"),
        row["seq_num"], row["features"]["question_difficulty"], row["features"]["n_options"],
    ) for row in records)


def log_probabilities(z, guess):
    non_guess = np.log1p(-guess)
    return (np.logaddexp(np.log(guess), non_guess + log_expit(z)),
            non_guess + log_expit(-z))


def response_probability(theta, difficulty, n_options):
    guess = 1.0 / n_options
    return float(guess + (1 - guess) * expit(theta - difficulty))


def child_counts(candidates, labels):
    children = {child: index for index, child in enumerate(sorted({q.context.child_id for q in candidates}))}
    # Each cell counts identical log-likelihood terms within one child.
    counts = np.zeros((len(children), len(LEVELS), len(OPTION_COUNTS), 2), dtype=np.float64)
    for q, label in zip(candidates, labels, strict=True):
        counts[children[q.context.child_id], q.level - 1, OPTION_COUNTS.index(q.n_options), label] += 1
    return counts


def objective(b, counts):
    z = THETA - b[:, None, None]
    guess = (1.0 / np.asarray(OPTION_COUNTS))[:, None]
    log_p, log_fail = log_probabilities(z, guess)
    joint = LOG_PRIOR + np.einsum("jlny,lnyg->jg", counts, np.stack((log_fail, log_p), axis=2))
    marginal = logsumexp(joint, axis=1)
    posterior = np.exp(joint - marginal[:, None])
    # d log(p) / db = -(1-c) * sigmoid(z) * sigmoid(-z) / p.
    correct_gradient = -np.exp(np.log1p(-guess) + log_expit(z) + log_expit(-z) - log_p)
    incorrect_gradient = np.broadcast_to(expit(z), correct_gradient.shape)
    conditional = np.einsum(
        "jlny,lnyg->jlg", counts, np.stack((incorrect_gradient, correct_gradient), axis=2),
    )
    gradient = -np.einsum("jg,jlg->l", posterior, conditional) + b / DIFFICULTY_VARIANCE
    penalty = float(b @ b / (2 * DIFFICULTY_VARIANCE))
    return float(-marginal.sum()) + penalty, gradient


def estimate_hessian(gradient, b):
    step = PROFILE["hessian_step"]
    hessian = np.column_stack([
        (gradient(b + offset) - gradient(b - offset)) / (2 * step)
        for offset in np.eye(len(LEVELS)) * step
    ])
    return (hessian + hessian.T) / 2


def uncertainty(hessian):
    result = dict.fromkeys(("hessian_positive_definite", "hessian_condition_number",
                            "hessian_min_eigenvalue", "b_local_sd", "uncertainty_warning"))
    result["hessian_step"] = PROFILE["hessian_step"]
    if hessian.shape != (len(LEVELS), len(LEVELS)) or not np.isfinite(hessian).all():
        reason = "IRT Hessian has invalid shape or non-finite values"
    else:
        try:
            minimum = float(np.linalg.eigvalsh(hessian)[0])
            condition = float(np.linalg.cond(hessian))
            result.update(hessian_positive_definite=minimum > 0,
                          hessian_min_eigenvalue=minimum if isfinite(minimum) else None,
                          hessian_condition_number=condition if isfinite(condition) else None)
            if not isfinite(minimum) or minimum <= 0:
                reason = "IRT Hessian is not reliably positive definite"
            elif not condition <= PROFILE["hessian_condition_limit"]:
                reason = "IRT Hessian is ill-conditioned"
            else:
                variance = np.linalg.solve(hessian, np.eye(len(LEVELS))).diagonal()
                if np.isfinite(variance).all() and (variance > 0).all():
                    result["b_local_sd"] = _by_level(np.sqrt(variance).tolist())
                    return result
                reason = "IRT local difficulty variance is invalid"
        except np.linalg.LinAlgError as error:
            reason = f"IRT Hessian calculation failed: {error}"
    result["uncertainty_warning"] = reason
    return result


def _by_level(values):
    return dict(zip(map(str, LEVELS), values, strict=True))


def _difficulty_vector(values):
    if type(values) is not dict or values.keys() != set(map(str, LEVELS)):
        raise ValueError("IRT requires exactly five difficulty levels")
    if any(type(value) not in (float, int) or not -float("inf") < value < float("inf")
           for value in values.values()):
        raise ValueError("IRT difficulties must be finite numbers")
    return np.array([values[str(level)] for level in LEVELS], dtype=np.float64)


def posterior_weights(b, history):
    joint = LOG_PRIOR.copy()
    for observation in history:
        item = observation.candidate
        log_p, log_fail = log_probabilities(THETA - b[item.level - 1], 1.0 / item.n_options)
        joint += log_p if observation.correct else log_fail
    return np.exp(joint - logsumexp(joint))


def estimate_eap(b, history):
    if not history:
        return 0.0, 1.0
    if any(not isinstance(obs, Observation) for obs in history):
        raise ValueError("IRT history must contain observations")
    context = history[0].candidate.context
    if any(obs.candidate.context != context or obs.candidate.seq_num != index
           for index, obs in enumerate(history, 1)):
        raise ValueError("IRT history must be an ordered same-session prior prefix")
    weights = posterior_weights(b, history)
    theta = float(weights @ THETA)
    return theta, float(np.sqrt(weights @ (THETA - theta)**2))


def _fit_difficulties(counts, profile=PROFILE):
    initial = np.zeros(len(LEVELS), dtype=np.float64)
    initial_objective, _ = objective(initial, counts)
    result = minimize(
        objective, initial, args=(counts,), method=profile["optimizer"], jac=True,
        options={key: profile[f"optimizer_{key}"] for key in ("maxiter", "ftol", "gtol")},
    )
    if (not result.success or not np.isfinite(result.x).all()
            or not np.isfinite(result.fun) or not np.isfinite(result.jac).all()):
        raise ValueError(f"IRT optimization failed ({result.status}): {result.message}")
    b = result.x
    final_objective, gradient = objective(b, counts)
    gradient_norm = float(np.linalg.norm(gradient, ord=np.inf))
    if (not isfinite(initial_objective) or not isfinite(final_objective)
            or final_objective > initial_objective + 1e-10
            or not isfinite(gradient_norm) or gradient_norm > profile["gradient_acceptance_atol"]):
        raise ValueError(f"IRT optimization acceptance failed ({result.status}): {result.message}; "
                         f"objective {initial_objective} -> {final_objective}, gradient norm {gradient_norm}")
    penalty = float(b @ b / (2 * DIFFICULTY_VARIANCE))
    return b, {
        "initial_b": _by_level(initial.tolist()), "estimated_b": _by_level(b.tolist()),
        "initial_objective": initial_objective, "final_objective": final_objective,
        "marginal_negative_log_likelihood": final_objective - penalty, "regularization_penalty": penalty,
        "optimizer_method": profile["optimizer"], "optimizer_success": bool(result.success),
        "optimizer_status": int(result.status), "optimizer_message": str(result.message),
        "optimizer_iterations": int(result.nit), "objective_evaluations": int(result.nfev),
        "gradient_evaluations": int(result.njev), "final_gradient": _by_level(gradient.tolist()),
        "gradient_infinity_norm": gradient_norm,
    }


def _validate_sessions(candidates):
    sessions = {}
    positions = set()
    for item in candidates:
        sid = item.context.session_id
        if sessions.setdefault(sid, item.context) != item.context:
            raise ValueError("Inconsistent IRT session context")
        key = sid, item.seq_num
        if key in positions:
            raise ValueError("Duplicate IRT response position")
        positions.add(key)
    return sessions


class PerLevelIRT:
    def __init__(self, purpose="engineering", config_fingerprint=None, difficulty=None, *, profile=PROFILE):
        self.profile = approved_profile(dict(profile))
        self.purpose = purpose
        self.config_fingerprint = config_fingerprint
        self.difficulty = difficulty

    def fit(self, inputs):
        candidates = inputs.values
        labels = binary_training_labels(inputs.targets, len(candidates))
        if tuple(q.context.child_id for q in candidates) != inputs.groups:
            raise ValueError("IRT groups must match candidate child IDs")
        sessions = _validate_sessions(candidates)
        counts = child_counts(candidates, labels)
        by_level = counts.sum(axis=(0, 2)).astype(int)
        missing = [level for level in LEVELS if not by_level[level - 1].sum()]
        if missing:
            raise ValueError(f"Missing IRT difficulty levels: {missing}")
        single_class = [level for level in LEVELS if not by_level[level - 1].all()]
        warnings = []
        if single_class:
            warnings.append(f"Weak information in single-class IRT levels: {single_class}")
        if not by_level.sum(axis=0).all():
            if self.purpose == "research":
                raise ValueError("Research IRT cannot fit a single-class training fold")
            warnings.append("Weak identification: entire IRT training fold is single-class")
        b, diagnostics = _fit_difficulties(counts, self.profile)
        local = uncertainty(estimate_hessian(lambda value: objective(value, counts)[1], b))
        if local["uncertainty_warning"]:
            warnings.append(local["uncertainty_warning"])
        violations = [[left, right] for left, right in zip(LEVELS, LEVELS[1:])
                      if b[left - 1] >= b[right - 1]]
        if violations:
            warnings.append(f"Non-increasing IRT difficulty at level pairs: {violations}")
        self.difficulty = b
        return {
            **diagnostics, **local, "warnings": warnings, "parameter_schema_version": PARAMETER_VERSION,
            "profile": dict(self.profile), "train_session_count": len(sessions),
            "response_counts_by_level": _by_level(by_level.sum(axis=1).tolist()),
            "correct_counts_by_level": _by_level(by_level[:, 1].tolist()),
            "incorrect_counts_by_level": _by_level(by_level[:, 0].tolist()),
            "n_options_distribution": dict(zip(map(str, OPTION_COUNTS), counts.sum(axis=(0, 1, 3)).astype(int).tolist())),
            "missing_levels": missing, "single_class_levels": single_class,
            "ordering_violations": violations, "difficulty_order_monotonic": not violations,
        }

    def predict(self, candidate, history):
        if self.difficulty is None:
            raise ValueError("IRT model must be fitted before prediction")
        if len(history) >= candidate.seq_num:
            raise ValueError("IRT history must be an ordered same-session prior prefix")
        theta, se = estimate_eap(self.difficulty, history)
        if history and history[0].candidate.context != candidate.context:
            raise ValueError("IRT history and candidate must share the same-session context")
        p = response_probability(theta, self.difficulty[candidate.level - 1], candidate.n_options)
        return p, {"theta_before": theta, "se_before": se}


def replay(model, records):
    candidates = project_candidates(records)
    sessions = _validate_sessions(candidates)
    order = sorted(range(len(candidates)), key=lambda index: (
        candidates[index].context.child_id, candidates[index].context.session_id, candidates[index].seq_num,
    ))
    predictions = [None] * len(records)
    context = None
    cold_starts = 0
    for index in order:
        candidate = candidates[index]
        if candidate.context != context:
            context = candidate.context
            history = []
        if len(history) != candidate.seq_num - 1:
            raise ValueError("IRT replay requires every prior response in the session")
        predictions[index] = model.predict(candidate, tuple(history))
        if not history and predictions[index][1] == {"theta_before": 0.0, "se_before": 1.0}:
            cold_starts += 1
        history.append(Observation(candidate, records[index]["target"]["is_correct"]))
    if cold_starts != len(sessions):
        raise ValueError("IRT cold-start predictions disagree with session boundaries")
    return predictions, {
        "sequential_prediction_count": len(predictions), "session_reset_count": len(sessions),
        "cold_start_prediction_count": cold_starts, "history_boundary_integrity": True,
        "predict_before_observe_integrity": True,
    }


def make_model(configuration, seed):
    profile = configured_profile(configuration)
    return PerLevelIRT(configuration["purpose"], fingerprint(configuration), profile=profile)


def save_model(model, path):
    path.write_bytes(canonical({
        "schema_version": PARAMETER_VERSION, "model_id": MODEL_ID, "profile": dict(model.profile),
        "difficulty_by_level": _by_level(model.difficulty.tolist()),
        "configuration_fingerprint": model.config_fingerprint,
        "fit_diagnostics_ref": FIT_DIAGNOSTICS_REF,
    }) + b"\n")


def _unique_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate IRT parameter key")
    return result


def load_model(path):
    document = json.loads(path.read_bytes(), object_pairs_hook=_unique_object)
    if (type(document) is not dict or document.keys() != {
        "schema_version", "model_id", "profile", "difficulty_by_level", "configuration_fingerprint",
        "fit_diagnostics_ref",
    } or document["schema_version"] != PARAMETER_VERSION or document["model_id"] != MODEL_ID):
        raise ValueError("Invalid IRT parameter schema or model ID")
    profile = approved_profile(document["profile"])
    if document["fit_diagnostics_ref"] != FIT_DIAGNOSTICS_REF:
        raise ValueError("Invalid IRT fit diagnostics reference")
    config_id = document["configuration_fingerprint"]
    if type(config_id) is not str or len(config_id) != 64 or any(char not in "0123456789abcdef" for char in config_id):
        raise ValueError("Invalid IRT configuration fingerprint")
    difficulty = _difficulty_vector(document["difficulty_by_level"])
    return PerLevelIRT(config_fingerprint=config_id, profile=profile, difficulty=difficulty)


def validate_loaded_model(model, fold):
    diagnostics = fold["training_diagnostics"]
    configuration = fold["configuration"]
    expected = configured_profile(configuration)
    if (model.profile != expected or canonical(diagnostics["profile"]) != canonical(dict(expected))
            or model.config_fingerprint != fingerprint(fold["configuration"])
            or diagnostics["parameter_schema_version"] != PARAMETER_VERSION
            or _by_level(model.difficulty.tolist()) != diagnostics["estimated_b"]):
        raise ValueError("IRT parameters disagree with the fold manifest")
