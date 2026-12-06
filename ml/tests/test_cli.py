import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import BANK, FIXTURE, PLANS, ROOT


def _cli(*args, expected=0):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "ml/src")}
    result = subprocess.run([sys.executable, "-m", "adaptive_ml.cli", *map(str, args)],
                            cwd=ROOT, env=env, capture_output=True, text=True)
    assert result.returncode == expected, result.stderr
    return json.loads(result.stdout) if result.stdout else result.stderr


def test_cli_stages_and_manifest_binding(tmp_path):
    generated = tmp_path / "generated"
    raw, clean = tmp_path / "raw", tmp_path / "clean"
    _cli("generate", "--bank", BANK, "--plans", PLANS, "--children", 10, "--seed", 42,
         "--all-anomalies", "--out", generated)
    snapshot = generated / "round1.json"
    original = snapshot.read_bytes()
    counts = _cli("ingest", "--input", snapshot, "--source-kind", "synthetic", "--out", raw)
    assert counts["responses_read"] == 100
    counts = _cli("validate", "--input", raw, "--bank", BANK, "--plans", PLANS, "--out", clean)
    assert counts["responses"]["valid"] == 100
    assert len((clean / "cleaned.jsonl").read_bytes().splitlines()) == 100
    report = json.loads((clean / "quality_report.json").read_bytes())
    assert report["formal_round1_eligible_sessions"] == 0
    assert snapshot.read_bytes() == original
    assert (generated / "anomalies/duplicate-key.json").exists()
    error = _cli("ingest", "--input", snapshot, "--source-kind", "real",
                 "--out", tmp_path / "real", expected=2)
    assert "Manifest source kind" in error
    snapshot.write_bytes(original + b" ")
    error = _cli("ingest", "--input", snapshot, "--source-kind", "synthetic",
                 "--out", tmp_path / "tampered", expected=2)
    assert "input SHA-256" in error


def test_fixture_cli_and_failed_input_diagnostics(tmp_path):
    raw, clean = tmp_path / "raw", tmp_path / "clean"
    counts = _cli("ingest", "--input", FIXTURE, "--source-kind", "fixture", "--out", raw)
    assert counts["sessions_read"] == 1 and counts["responses_read"] == 10
    counts = _cli("validate", "--input", raw, "--bank", BANK, "--plans", PLANS, "--out", clean)
    assert counts["responses"]["valid"] == 10 and counts["responses"]["correct"] == 2
    bad = tmp_path / "invalid.json"
    bad.write_bytes(b"{")
    bad_raw, bad_clean = tmp_path / "bad-raw", tmp_path / "bad-clean"
    counts = _cli("ingest", "--input", bad, "--source-kind", "fixture", "--out", bad_raw, expected=1)
    assert counts["failed_inputs"] == 1
    counts = _cli("validate", "--input", bad_raw, "--bank", BANK, "--no-plans",
                  "--out", bad_clean, expected=1)
    assert counts["issue_counts"]["invalid_json"] == 1


@pytest.mark.skipif(os.name != "nt", reason="Windows file sharing semantics")
def test_failed_input_diagnostics_publish_after_transient_windows_lock(tmp_path, monkeypatch, capsys):
    from adaptive_ml import cli
    from adaptive_ml.models import artifacts

    source = tmp_path / "invalid.json"
    source.write_bytes(b"{")
    out = tmp_path / "bad-raw"
    original_rename = Path.rename
    observed = []
    delays = []

    def rename_with_initial_lock(stage, destination):
        if destination == out and not observed:
            with (stage / "ingestion_summary.json").open("rb"):
                try:
                    return original_rename(stage, destination)
                except OSError as error:
                    observed.append(error.winerror)
                    raise
        return original_rename(stage, destination)

    monkeypatch.setattr(Path, "rename", rename_with_initial_lock)
    monkeypatch.setattr(artifacts, "sleep", delays.append)
    result = cli.main(["ingest", "--input", str(source), "--source-kind", "fixture", "--out", str(out)])
    assert result == 1
    assert observed == [5] and len(delays) == 1
    assert json.loads(capsys.readouterr().out)["failed_inputs"] == 1
    assert (out / "ingestion_summary.json").is_file()
