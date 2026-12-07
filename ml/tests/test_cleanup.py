"""Exercise the shared PowerShell cleanup against isolated run trees."""

import base64
import json
import os
import shutil
import subprocess

import pytest

from conftest import ROOT


POWERSHELL = shutil.which("powershell" if os.name == "nt" else "pwsh")
pytestmark = pytest.mark.skipif(not POWERSHELL, reason="PowerShell is unavailable")

CLEANUP = r"""
$ErrorActionPreference = 'Stop'
. ./ml/scripts/_common.ps1
$case = ConvertFrom-Json $env:ADAPTIVE_ML_CLEANUP_CASE
$run = @{ Directory = $case.current; Category = $case.category }
$cleanup = @{ Removed = [Collections.Generic.List[string]]::new() }
try {
    Invoke-RunCleanup $case.path $case.targets $case.targets $cleanup
    Write-Output ($cleanup.Removed -join ',')
} catch {
    Write-Output $_.Exception.Message
    exit 2
}
"""


def _cleanup(run, category, *targets, current=None):
    data = json.dumps({"path": str(run), "current": str(current or run),
                       "category": category, "targets": targets})
    encoded = base64.b64encode(CLEANUP.encode("utf-16-le")).decode("ascii")
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-EncodedCommand", encoded],
        cwd=ROOT, env={**os.environ, "ADAPTIVE_ML_CLEANUP_CASE": data},
        capture_output=True, text=True, timeout=30,
    )


def _write_files(root, paths):
    for relative in paths:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(relative.encode("ascii"))


def _assert_retained(root, paths):
    for relative in paths:
        assert (root / relative).read_bytes() == relative.encode("ascii")


def test_automatic_cleans_mock_acceptance_tree_and_keeps_run_evidence(tmp_path):
    retained = ("report.txt", "junit.xml", "logs/Regression.log")
    fixture = "pytest-temp/test_synthetic_cli_all_models_0"
    _write_files(tmp_path, (*retained, f"{fixture}/logs/Refit-smoke.log",
                            f"{fixture}/report.txt", f"{fixture}/junit.xml", f"{fixture}/evidence/result.txt",
                            f"{fixture}/engineering-bundle-smoke/manifest.json",
                            f"{fixture}/inference-vectors-smoke.json",
                            f"{fixture}/evaluation-smoke/report/index.html"))
    result = _cleanup(tmp_path, "automatic", "pytest-temp")
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert not (tmp_path / "pytest-temp").exists()
    _assert_retained(tmp_path, retained)


def test_synthetic_cleans_repeat_and_intermediate_trees_only(tmp_path):
    retained = ("report.txt", "logs/Refit-full.log", "evidence/provenance.txt",
                "evaluation-full/report/index.html", "evaluation-subset/manifest.json",
                "inference-vectors-full.json", "inference-vectors-smoke.json", "evidence/inference.txt",
                "engineering-bundle-full/manifest.json", "engineering-bundle-smoke/manifest.json")
    _write_files(tmp_path, (*retained, "engineering-bundle-repeat-full/manifest.json",
                            "evaluation-repeat-full/report/index.html", "features/features.jsonl",
                            "protection/tampered-bundle/manifest.json", "inference-repeat-full/vectors.json"))
    targets = ("engineering-bundle-repeat-full", "evaluation-repeat-full", "features", "protection",
               "inference-repeat-full")
    result = _cleanup(tmp_path, "synthetic", *targets)
    assert result.returncode == 0, (result.stdout, result.stderr)
    assert all(not (tmp_path / name).exists() for name in targets)
    _assert_retained(tmp_path, retained)


@pytest.mark.parametrize(("category", "target", "blocker", "rule"), [
    ("synthetic", "engineering-bundle-full", "engineering-bundle-full/manifest.json", "retained-output"),
    ("synthetic", "evaluation-smoke", "evaluation-smoke/report/index.html", "retained-output"),
    ("synthetic", "features", "features/nested/report.txt", "retained-output"),
    ("synthetic", "features", "features/nested/engineering-bundle-smoke/manifest.json", "retained-output"),
    ("synthetic", "features", "features/nested/inference-vectors-smoke.json", "retained-output"),
    ("synthetic", "inference-vectors-full.json", "inference-vectors-full.json", "outside the allowlist"),
    ("automatic", "features", "features/features.jsonl", "pytest-temp boundary"),
    ("real", "features", "features/features.jsonl", "run-category"),
    ("synthetic", "../outside", "features/features.jsonl", "outside the allowlist"),
])
def test_cleanup_rejects_unsafe_targets_before_deleting(tmp_path, category, target, blocker, rule):
    first = "raw/data.json" if category != "automatic" else "pytest-temp/test-data.json"
    files = (first, blocker)
    _write_files(tmp_path, files)
    result = _cleanup(tmp_path, category, first.split("/")[0], target)
    assert result.returncode == 2 and rule in result.stdout, (result.stdout, result.stderr)
    if rule == "retained-output":
        path = tmp_path / blocker
        if path.name != "report.txt" and not path.name.startswith("inference-vectors-"):
            path = path.parent if target != "evaluation-smoke" else tmp_path / target
        assert str(path) in result.stdout
    _assert_retained(tmp_path, files)


def test_cleanup_requires_current_run(tmp_path):
    other = tmp_path / "other"
    _write_files(other, ("features/features.jsonl",))
    result = _cleanup(other, "synthetic", "features", current=tmp_path)
    assert result.returncode == 2 and "current run directory" in result.stdout
    _assert_retained(other, ("features/features.jsonl",))


def test_synthetic_names_each_blocking_item(tmp_path):
    files = ("features/first/report.txt", "features/second/evidence/data.json")
    _write_files(tmp_path, files)
    result = _cleanup(tmp_path, "synthetic", "features")
    assert result.returncode == 2 and "retained-output rule" in result.stdout
    for blocker in ("features/first/report.txt", "features/second/evidence"):
        assert str(tmp_path / blocker) in result.stdout
    _assert_retained(tmp_path, files)


@pytest.mark.parametrize("safe_alias", [False, True])
def test_automatic_reparse_preflight_and_pytest_alias(tmp_path, safe_alias):
    run = tmp_path / "run"
    scratch = run / "pytest-temp"
    destination = scratch / "test_case0" if safe_alias else tmp_path / "outside"
    _write_files(destination, ("sentinel.txt",))
    scratch.mkdir(parents=True, exist_ok=True)
    link = scratch / "test_casecurrent"
    try:
        link.symlink_to(destination, target_is_directory=True)
    except OSError as error:
        pytest.skip(f"Directory symlink creation unavailable: {error}")
    try:
        result = _cleanup(run, "automatic", "pytest-temp")
        if safe_alias:
            assert result.returncode == 0, (result.stdout, result.stderr)
            assert not scratch.exists()
        else:
            assert result.returncode == 2 and "reparse-point rule" in result.stdout
            assert str(link) in result.stdout
            assert link.is_symlink()
            _assert_retained(destination, ("sentinel.txt",))
    finally:
        if link.is_symlink():
            link.unlink()
