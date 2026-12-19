from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ad_schematic_reader.diagnostics import ReaderError
from ad_schematic_reader.snapshot import load_snapshot, verify_snapshot, write_snapshot
from ad_schematic_reader.util import sha256_file


def _snapshot(root: Path, source: Path) -> dict:
    return {
        "schema": "ad-schematic-reader/snapshot/v2",
        "snapshot_id": "test-snapshot",
        "status": "pass",
        "verification": {
            "state": "pass",
            "confirmed": True,
            "blocking_diagnostic_codes": [],
        },
        "input": {
            "source_root": str(root),
            "source_sha256": "source-digest",
        },
        "backend": {"name": "altium-monkey", "version": "test"},
        "counts": {},
        "source_files": [
            {
                "relative_path": source.name,
                "sha256": sha256_file(source),
                "exists": True,
            }
        ],
        "sheets": [],
        "components": [],
        "nets": [],
        "annotations": [],
        "diagnostics": [],
    }


class SnapshotTests(unittest.TestCase):
    def test_verify_detects_source_changes(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "example.SchDoc"
            source.write_bytes(b"original")
            output = root / "artifact"
            write_snapshot(_snapshot(root, source), output)

            self.assertEqual(verify_snapshot(output)["state"], "current")
            source.write_bytes(b"changed")
            result = verify_snapshot(output)

            self.assertEqual(result["state"], "stale")
            self.assertEqual(result["changed_sources"][0]["state"], "changed")

    def test_load_rejects_legacy_v1_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "example.SchDoc"
            source.write_bytes(b"original")
            output = root / "artifact"
            legacy = _snapshot(root, source)
            legacy["schema"] = "ad-schematic-reader/snapshot/v1"
            write_snapshot(legacy, output)

            with self.assertRaises(ReaderError) as captured:
                load_snapshot(output)
            self.assertEqual(
                captured.exception.diagnostic.code, "SNAPSHOT_SCHEMA_UNSUPPORTED"
            )

    def test_load_rejects_tampered_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "example.SchDoc"
            source.write_bytes(b"original")
            output = root / "artifact"
            write_snapshot(_snapshot(root, source), output)

            path = output / "snapshot.json"
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["snapshot_id"] = "tampered"
            path.write_text(json.dumps(payload), encoding="utf-8")

            with self.assertRaises(ReaderError) as captured:
                load_snapshot(output)
            self.assertEqual(captured.exception.diagnostic.code, "SNAPSHOT_INTEGRITY_FAILED")
