"""Run evaluation and publish a complete output directory once."""

import os
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from ..models.artifacts import publish_directory
from .bootstrap import bootstrap_tables
from .cold_start import cold_start_tables
from .comparison import xgboost_diagnostics
from .config import validate_evaluation_config
from .inputs import load_evaluation_inputs
from .report import write_evaluation
from .sequential import sequential_tables


def run_evaluation(features_dir, folds_dir, training_dir, config, out):
    """Evaluate an existing T6 run using the requested held-out evaluation modes."""
    validate_evaluation_config(config)
    sources = tuple(Path(directory).resolve() for directory in (features_dir, folds_dir, training_dir))
    out = Path(out)
    out = out.parent.resolve() / out.name
    if os.path.lexists(out):
        raise ValueError("Output directory already exists")
    if any(out.is_relative_to(source) for source in sources):
        raise ValueError("Output directory must be outside the feature, fold and training directories")

    inputs = load_evaluation_inputs(*sources, config)
    resolved = replace(config, models=inputs.models)
    xgboost = xgboost_diagnostics(inputs)
    tables, unrequested, scenarios = {}, [], {}
    if config.mode != "cold-start":
        tables, unrequested = sequential_tables(inputs)
        scenarios[None] = (inputs.responses, inputs.probabilities)
    if config.mode != "sequential":
        cold_tables, responses, aligned = cold_start_tables(inputs, sources[2])
        tables.update(cold_tables)
        scenarios.update({k: (responses, probabilities) for k, probabilities in aligned.items()})
    tables.update(bootstrap_tables(scenarios, tables, resolved.profile))

    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent, prefix=".t7-") as temporary:
        stage = Path(temporary) / "output"
        stage.mkdir()
        summary = write_evaluation(stage, inputs, resolved, tables, unrequested, xgboost)
        publish_directory(stage, out)
    return summary
