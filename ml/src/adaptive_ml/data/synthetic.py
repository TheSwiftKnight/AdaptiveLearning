"""Generate reproducible Round 1 RTDB-shaped smoke data."""

from copy import deepcopy
from math import exp
from random import Random
from string import ascii_uppercase

from .ingest import canonical, fingerprint
from .validate import index_bank, index_plans


GENERATOR_VERSION = "round1-v1"
START_MS = 1_800_000_000_000
CHILD_ALPHABET = ascii_uppercase + "23456789"
ANOMALIES = {
    "missing-response": "missing_response",
    "duplicate-key": "duplicate_json_key",
    "wrong-version": "unknown_bank_version",
    "wrong-question": "unknown_question_id",
    "wrong-label": "correctness_mismatch",
    "illegal-option": "selected_option_out_of_range",
    "negative-rt": "invalid_response_time",
    "long-rt": "long_response_time",
    "all-incorrect": "all_incorrect",
    "replay": None,
}


def _child_id(index):
    digits = []
    for _ in range(6):
        index, digit = divmod(index, len(CHILD_ALPHABET))
        digits.append(CHILD_ALPHABET[digit])
    return "".join(reversed(digits))


def generate(bank, plans, n_children, seed, anomalies=(), *, app_version="0.1.0",
             bank_sha256=None, plans_sha256=None):
    """Return a normal snapshot, its manifest, and independent anomaly bytes."""
    if type(n_children) is not int or not 1 <= n_children <= len(CHILD_ALPHABET)**6:
        raise ValueError("n_children must fit the six-character child identifier space")
    if type(seed) is not int or not isinstance(app_version, str) or not app_version.strip():
        raise ValueError("seed must be an integer and app_version a nonempty string")
    anomalies = tuple(dict.fromkeys(anomalies))
    if set(anomalies) - ANOMALIES.keys():
        raise ValueError("Unknown synthetic anomaly")
    version = bank.get("bank_version")
    if version != plans.get("bank_version"):
        raise ValueError("Bank and plan versions must match")
    items = index_bank(bank)
    index_plans(plans, items)
    rng = Random(seed)
    order = list(range(len(plans["round1"])))
    rng.shuffle(order)
    snapshot = {"children": {}, "sessions": {}}
    assignments = {}
    for index in range(n_children):
        cycle, position = divmod(index, len(order))
        plan_index = order[position]
        child = _child_id(index)
        session_id = fingerprint([GENERATOR_VERSION, seed, index])[:32]
        assignments[session_id] = {"plan_index": plan_index, "cycle": cycle}
        start = START_MS + 600_000 * index
        session = _simulate(rng, items, plans["round1"][plan_index], start, child, version, app_version)
        snapshot["sessions"][session_id] = session
        snapshot["children"][child] = {"created_at": session["uploaded_at"] - 100}

    manifest = {
        "source_kind": "synthetic", "generator_version": GENERATOR_VERSION, "seed": seed,
        "n_children": n_children, "bank_version": version, "bank_sha256": bank_sha256 or fingerprint(bank),
        "plans_sha256": plans_sha256 or fingerprint(plans),
        "config": {"app_version": app_version, "start_ms": START_MS, "session_spacing_ms": 600_000,
                   "plan_assignment": "seeded_shuffle_then_cycle", "anomalies": list(anomalies)},
        "assignments": assignments,
    }
    first_session = next(iter(snapshot["sessions"]))
    fixtures = {name: _anomaly(snapshot, first_session, name, items) for name in anomalies}
    return snapshot, manifest, fixtures


def _simulate(rng, items, plan, start, child, version, app_version):
    age = rng.randint(36, 71)
    ability = (age - 54) / 12 + rng.gauss(0, 0.8)
    speed = rng.uniform(1.0, 3.0)
    responses = {}
    presented = start
    for seq, question in enumerate(plan, 1):
        item = items[question]
        level, options = item["level"], item["options"]
        chance = 1 / item["n_options"]
        probability = chance + (1 - chance) / (1 + exp(0.55 * (level - 3) - ability))
        correct = item["correct_option_id"]
        want_correct = rng.random() < probability
        choice = rng.choice([i for i, option in enumerate(options) if (option["option_id"] == correct) == want_correct])
        option_id = options[choice]["option_id"]
        replays = int(rng.random() < 0.17) + int(rng.random() < 0.04)
        rt = round(0.3 + speed * rng.uniform(0.55, 1.65) + 2.2 * replays, 3)
        responses[str(seq)] = {
            "seq_num": seq, "question_id": question, "question_difficulty": level,
            "question_type": item["question_type"], "n_options": item["n_options"],
            "selected_option": choice, "selected_option_id": option_id,
            "is_correct": option_id == correct, "response_time": rt,
            "audio_replays": replays, "presented_at": presented,
        }
        # First audio, then reaction (including replays), then feedback.
        clicked = presented + 2200 + round(1000 * rt)
        presented = clicked + 1800
    return {
        "child_id": child, "age_month": age, "round": 1, "condition": "R1", "started_at": start,
        "ended_at": clicked, "uploaded_at": clicked + 500, "device": "Synthetic Tablet",
        "app_version": app_version, "bank_version": version, "responses": responses,
    }


def _anomaly(snapshot, session_id, name, items):
    session = deepcopy(snapshot["sessions"][session_id])
    child = session["child_id"]
    sample = {"children": {child: deepcopy(snapshot["children"][child])},
              "sessions": {session_id: session}}
    responses = session["responses"]
    first = responses["1"]
    if name == "duplicate-key":
        needle = b'"1":' + canonical(first)
        return canonical(sample).replace(needle, needle + b"," + needle, 1)
    if name == "missing-response":
        del responses["4"]
    if name == "wrong-version":
        session["bank_version"] = "synthetic-unknown-version"
    changes = {
        "wrong-question": {"question_id": "synthetic-unknown-question"},
        "wrong-label": {"is_correct": not first["is_correct"]},
        "illegal-option": {"selected_option": first["n_options"]},
        "negative-rt": {"response_time": -1.0},
        "long-rt": {"response_time": 120.0},
        "replay": {"audio_replays": 2, "response_time": 5.6},
    }
    first.update(changes.get(name, {}))
    if name in {"long-rt", "replay"}:
        delay = round(1000 * (first["response_time"] - snapshot["sessions"][session_id]["responses"]["1"]["response_time"]))
        for seq in range(2, 11):
            responses[str(seq)]["presented_at"] += delay
        session["ended_at"] += delay
        session["uploaded_at"] += delay
        sample["children"][child]["created_at"] += delay
    if name == "all-incorrect":
        for response in responses.values():
            item = items[response["question_id"]]
            index, option = next((i, option) for i, option in enumerate(item["options"])
                                 if option["option_id"] != item["correct_option_id"])
            response.update(selected_option=index, selected_option_id=option["option_id"], is_correct=False)
    return canonical(sample)
