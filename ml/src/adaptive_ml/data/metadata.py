"""Resolve the repository's bank and plan documents for local ML commands."""

from pathlib import Path


def repository_root():
    for directory in (*Path(__file__).resolve().parents, Path.cwd(), *Path.cwd().parents):
        if (directory / "SPEC.md").is_file() and (directory / "ml/pyproject.toml").is_file():
            return directory
    raise ValueError("Cannot locate repository metadata; provide explicit --bank and --plans paths")


def metadata_paths(bank_override=None, plans_override=None, *, no_plans=False, find_root=repository_root):
    root = find_root() if bank_override is None or (plans_override is None and not no_plans) else None
    bank = bank_override if bank_override is not None else root / "content/question_bank.json"
    plans = plans_override
    if plans is None and not no_plans:
        plans = root / "web/src/setup/question-plans.json"
    for name, override, path in (("bank", bank_override, bank), ("plans", plans_override, plans)):
        if override is None and path is not None and not path.is_file():
            raise ValueError(f"Default {name} file not found: {path}; provide --{name}")
    return bank, plans
