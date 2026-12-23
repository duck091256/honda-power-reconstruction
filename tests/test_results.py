import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from scripts.verify_results import verify


RESULTS = Path(__file__).resolve().parents[1] / "results"


class ArchivedResultsTests(unittest.TestCase):
    def test_published_files_match_manifest(self):
        verify(RESULTS)
        manifest = json.loads((RESULTS / "checksums.json").read_text(encoding="utf-8"))
        published = {p.relative_to(RESULTS).as_posix() for p in RESULTS.rglob("*")
                     if p.suffix in {".md", ".json", ".csv", ".svg"}}
        self.assertEqual(set(manifest["sha256"]), published - {"README.md", "checksums.json"})

    def test_reports_changed_and_missing_files(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "checksums.json").write_text(json.dumps({
                "run": "test", "sha256": {"report.md": "0" * 64, "table.csv": "1" * 64},
            }), encoding="utf-8")
            (root / "report.md").write_text("changed", encoding="utf-8")
            with self.assertRaises(ValueError) as error:
                verify(root)
            self.assertIn("SHA-256 mismatch: report.md", str(error.exception))
            self.assertIn("Missing file: table.csv", str(error.exception))
