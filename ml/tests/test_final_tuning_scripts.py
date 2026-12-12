"""Evidence portability and real/synthetic provenance protections (no real data)."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from adaptive_ml.data.ingest import canonical, read_config
from adaptive_ml.data.synthetic import generate


ROOT = Path(__file__).resolve().parents[2]


def script(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "ml/scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


cohort = script("prepare-final-cohort")
tuning = script("run-final-lr")


class EvidenceTests(unittest.TestCase):
    def test_exact_newline_restoration_and_tamper_rejection(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "table.csv"
            original = b"a,b\r\n1,2\r\n"
            path.write_bytes(original.replace(b"\r\n", b"\n"))
            self.assertEqual(tuning.original_bytes(path, tuning.digest(original)), original)
            self.assertEqual(path.read_bytes(), original.replace(b"\r\n", b"\n"))
            path.write_bytes(b"a,b\n1,3\n")
            with self.assertRaisesRegex(ValueError, "Changed evidence"):
                tuning.original_bytes(path, tuning.digest(original))

    def test_manifest_cannot_escape_input_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, "escapes"):
                tuning.bound_path(Path(temporary), "../outside")


class CohortTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.bank_path = ROOT / "content/question_bank.json"
        self.plans_path = ROOT / "web/src/setup/question-plans.json"
        bank, _ = read_config(self.bank_path)
        plans, _ = read_config(self.plans_path)
        self.real = generate(bank, plans, 1, 42)[0]
        self.synthetic = generate(bank, plans, 1, 43)[0]
        old = next(iter(self.synthetic["children"]))
        self.synthetic["children"]["SYN0AA"] = self.synthetic["children"].pop(old)
        next(iter(self.synthetic["sessions"].values()))["child_id"] = "SYN0AA"
        self.real_path, self.synthetic_path = self.root / "real.json", self.root / "synthetic.json"
        self.save()

    def save(self):
        cohort.write(self.real_path, self.real)
        cohort.write(self.synthetic_path, self.synthetic)

    def prepare(self, name="out"):
        return cohort.prepare(self.real_path, self.synthetic_path, self.bank_path,
                              self.plans_path, self.root / name)

    def test_counts_provenance_id_repair_and_original_payloads(self):
        before = self.real_path.read_bytes(), self.synthetic_path.read_bytes()
        result = self.prepare()
        self.assertEqual(result["counts"], {"real_sessions": 1, "synthetic_sessions": 1,
                                          "total_sessions": 2, "responses": 20,
                                          "synthetic_child_ids_rekeyed": 1})
        merged = tuning.read(self.root / "out/augmented.json")
        provenance = tuning.read(self.root / "out/provenance.json")
        self.assertEqual(sorted(row["source"] for row in provenance["sessions"]), ["real", "synthetic"])
        new_id = provenance["synthetic_child_id_mapping"]["SYN0AA"]
        self.assertTrue(cohort.CHILD_ID.fullmatch(new_id))
        for key, session in self.real["sessions"].items():
            self.assertEqual(merged["sessions"][key], session)
        for key, session in self.synthetic["sessions"].items():
            self.assertEqual(merged["sessions"][key], {**session, "child_id": new_id})
        self.assertEqual(before, (self.real_path.read_bytes(), self.synthetic_path.read_bytes()))
        self.assertEqual(result["input_sha256"], tuning.digest((self.root / "out/augmented.json").read_bytes()))
        self.assertEqual(result["source_kind"], "synthetic")

    def test_reproducible_snapshot_and_identity_mapping(self):
        self.prepare("first")
        self.prepare("second")
        for name in ("augmented.json", "augmented.manifest.json", "provenance.json"):
            self.assertEqual((self.root / "first" / name).read_bytes(), (self.root / "second" / name).read_bytes())

    def test_collision_is_rejected_before_output(self):
        child = next(iter(self.real["children"]))
        self.synthetic["children"][child] = self.synthetic["children"].pop("SYN0AA")
        next(iter(self.synthetic["sessions"].values()))["child_id"] = child
        self.save()
        with self.assertRaisesRegex(ValueError, "collision"):
            self.prepare()
        self.assertFalse((self.root / "out").exists())

    def test_wrong_label_is_rejected_instead_of_repaired(self):
        session = next(iter(self.synthetic["sessions"].values()))
        response = next(iter(session["responses"].values()))
        response["is_correct"] = not response["is_correct"]
        self.save()
        with self.assertRaisesRegex(ValueError, "validation failed"):
            self.prepare()
        self.assertFalse((self.root / "out").exists())

    def test_existing_output_is_never_overwritten(self):
        self.prepare()
        before = (self.root / "out/provenance.json").read_bytes()
        with self.assertRaises(FileExistsError):
            self.prepare()
        self.assertEqual((self.root / "out/provenance.json").read_bytes(), before)

    def test_snapshot_does_not_alias_session_source(self):
        selected = {"session": {"child_id": "ABCDEF"}}
        result = cohort.snapshot(selected, {"ABCDEF": {"created_at": 1}})
        result["sessions"]["synthetic"] = {"child_id": "GHIJKL"}
        self.assertEqual(list(selected), ["session"])


if __name__ == "__main__":
    unittest.main()
