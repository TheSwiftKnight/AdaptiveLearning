"""Command-line interface for the local data stages."""

import argparse
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from .data.ingest import canonical, ingest, read_config
from .data.synthetic import ANOMALIES, generate
from .data.validate import ValidationPolicy, load_banks, validate


def _json(path, value):
    path.write_bytes(canonical(value) + b"\n")


def _jsonl(path, rows):
    with path.open("wb") as stream:
        for row in rows:
            stream.write(canonical(row) + b"\n")


def _read_jsonl(path):
    with path.open(encoding="utf-8") as stream:
        return [json.loads(line) for line in stream]


def _ingest(args, out):
    if len(args.input) != 1 and (args.session_id is not None or args.manifest is not None):
        raise ValueError("--session-id and --manifest require exactly one --input")
    batches = [ingest(path, args.source_kind, args.format, args.session_id, manifest_path=args.manifest)
               for path in args.input]
    summaries = [batch["summary"] for batch in batches]
    _jsonl(out / "raw_responses.jsonl", (row for batch in batches for row in batch["raw_rows"]))
    _jsonl(out / "session_index.jsonl", (row for batch in batches for row in batch["sessions"]))
    _json(out / "ingestion_summary.json", summaries)
    counts = {name: sum(summary[name] for summary in summaries)
              for name in ("sessions_read", "responses_read", "responses_skipped")}
    failed = sum(summary["input_failed"] for summary in summaries)
    return {**counts, "failed_inputs": failed}, bool(failed)


def _generate(args, out):
    bank, bank_hash = read_config(args.bank)
    plans, plans_hash = read_config(args.plans)
    anomalies = list(ANOMALIES) if args.all_anomalies else args.anomaly
    document, manifest, anomalies = generate(
        bank, plans, args.children, args.seed, anomalies, app_version=args.app_version,
        bank_sha256=bank_hash, plans_sha256=plans_hash,
    )
    _write_snapshot(out / "round1.json", canonical(document), manifest)
    if anomalies:
        anomaly_dir = out / "anomalies"
        anomaly_dir.mkdir()
        first_session = next(iter(document["sessions"]))
        for name, data in anomalies.items():
            _write_snapshot(anomaly_dir / f"{name}.json", data, {
                **manifest, "n_children": 1, "parent_n_children": manifest["n_children"],
                "assignments": {first_session: manifest["assignments"][first_session]},
                "anomaly": name, "expected_issue": ANOMALIES[name],
            })
    return {"source_kind": "synthetic", "children": args.children, "seed": args.seed,
            "response_count": 10 * args.children, "bank_version": manifest["bank_version"],
            "anomalies": list(anomalies)}, False


def _write_snapshot(path, data, manifest):
    data += b"\n"
    path.write_bytes(data)
    _json(path.with_name(path.stem + ".manifest.json"),
          {**manifest, "input_sha256": hashlib.sha256(data).hexdigest()})


def _validate(args, out):
    src = args.input
    summaries = json.loads((src / "ingestion_summary.json").read_text(encoding="utf-8"))
    rows = _read_jsonl(src / "raw_responses.jsonl")
    sessions = _read_jsonl(src / "session_index.jsonl")
    batches = []
    row_start = session_start = 0
    for summary in summaries:
        row_stop = row_start + summary["responses_read"]
        session_stop = session_start + summary["sessions_read"]
        batches.append({"summary": summary, "raw_rows": rows[row_start:row_stop],
                        "sessions": sessions[session_start:session_stop]})
        row_start, session_start = row_stop, session_stop
    if row_start != len(rows) or session_start != len(sessions):
        raise ValueError("Ingestion artifacts do not match summary counts")
    banks = load_banks(args.bank)
    plans = [read_config(path)[0] for path in args.plans]
    result = validate(batches, banks, ValidationPolicy(long_rt_seconds=args.long_rt_seconds), plans=plans)
    for name in ("cleaned", "rejects", "warnings", "issues", "structural_missing", "sessions"):
        _jsonl(out / f"{name}.jsonl", result[name])
    report = result["quality_report"]
    _json(out / "quality_report.json", report)
    return {name: report[name] for name in ("sessions", "responses", "issue_counts")}, bool(report["inputs"]["failed"])


def main(argv=None):
    parser = argparse.ArgumentParser(prog="adaptive-ml")
    commands = parser.add_subparsers(dest="command", required=True)
    reader = commands.add_parser("ingest", help="Flatten local JSON and preserve source provenance")
    reader.set_defaults(handler=_ingest)
    reader.add_argument("--input", type=Path, action="append", required=True)
    reader.add_argument("--format", choices=("auto", "single", "root", "sessions"), default="auto")
    reader.add_argument("--source-kind", choices=("fixture", "synthetic", "real"), required=True)
    reader.add_argument("--session-id")
    reader.add_argument("--manifest", type=Path)

    generator = commands.add_parser("generate", help="Create synthetic Round 1 inputs")
    generator.set_defaults(handler=_generate)
    generator.add_argument("--bank", type=Path, required=True)
    generator.add_argument("--plans", type=Path, required=True)
    generator.add_argument("--children", type=int, required=True)
    generator.add_argument("--seed", type=int, required=True)
    generator.add_argument("--app-version", default="0.1.0")
    anomalies = generator.add_mutually_exclusive_group()
    anomalies.add_argument("--anomaly", choices=ANOMALIES, action="append", default=[])
    anomalies.add_argument("--all-anomalies", action="store_true")

    validator = commands.add_parser("validate", help="Validate raw responses against versioned banks")
    validator.set_defaults(handler=_validate)
    validator.add_argument("--input", type=Path, required=True, help="Output directory from ingest")
    validator.add_argument("--bank", type=Path, action="append", required=True)
    validator.add_argument("--plans", type=Path, action="append", default=[])
    validator.add_argument("--long-rt-seconds", type=float, default=60.0)

    for command in (reader, generator, validator):
        command.add_argument("--out", type=Path, required=True, help="New output directory")
    args = parser.parse_args(argv)
    out = args.out.resolve()
    try:
        if out.exists():
            raise ValueError("Output directory already exists")
        out.parent.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=out.parent) as temporary:
            stage = Path(temporary) / "output"
            stage.mkdir()
            counts, failed = args.handler(args, stage)
            stage.rename(out)
    except (OSError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, f"adaptive-ml: {error}\n")
    print(json.dumps(counts, sort_keys=True))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
