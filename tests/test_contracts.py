from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from ad_schematic_reader.snapshot import write_snapshot
from ad_schematic_reader.util import sha256_file
from schdoc_toolkit.contracts import SCHEMA, validate_contract


class ContractTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.source = self.root / "source.txt"
        self.source.write_text("synthetic source\n", encoding="utf-8")

    def tearDown(self):
        self.temporary.cleanup()

    def snapshot(self, name="logic", net_ids=("n1", "n1", "n1")):
        components = [
            {"designator": "R1", "value": "10k", "pins": [
                {"number": "1", "name": "1", "net_name": "VCC", "net_id": net_ids[0], "connection_state": "connected"},
                {"number": "2", "name": "2", "net_name": "SENSE", "net_id": net_ids[1], "connection_state": "connected"}]},
            {"designator": "U1", "value": "COMPARATOR", "pins": [
                {"number": "1", "name": "IN", "net_name": "SENSE", "net_id": net_ids[2], "connection_state": "connected"},
                {"number": "2", "name": "VCC", "net_name": "VCC", "net_id": net_ids[0], "connection_state": "connected"},
                {"number": "3", "name": "NC", "net_name": None, "net_id": None, "connection_state": "unconnected"}]},
        ]
        payload = {
            "schema": "ad-schematic-reader/snapshot/v2", "snapshot_id": name, "status": "pass",
            "verification": {"state": "pass", "confirmed": True, "blocking_diagnostic_codes": []},
            "input": {"source_root": str(self.root), "source_sha256": sha256_file(self.source)},
            "backend": {"name": "synthetic", "version": "1"}, "counts": {},
            "source_files": [{"relative_path": self.source.name, "sha256": sha256_file(self.source), "exists": True}],
            "sheets": [], "components": components, "nets": [], "annotations": [], "diagnostics": [],
        }
        path = self.root / name
        write_snapshot(payload, path)
        return path

    def contract(self, **changes):
        value = {
            "schema": SCHEMA, "snapshots": {"logic": "logic"},
            "connections": [
                {"net": "VCC", "pins": [{"sheet": "logic", "designator": "R1", "pin": "1"},
                                          {"sheet": "logic", "designator": "U1", "pin": "2"}]},
                {"net": "SENSE", "pins": [{"sheet": "logic", "designator": "R1", "pin": "2"},
                                            {"sheet": "logic", "designator": "U1", "pin": "1"}]},
            ],
            "expected_values": [{"sheet": "logic", "designator": "R1", "value": "10k"}],
        }
        value.update(changes)
        path = self.root / "contract.json"
        path.write_text(json.dumps(value), encoding="utf-8")
        return path

    def test_verified_contract_passes(self):
        self.snapshot()
        report = validate_contract(self.contract())
        self.assertEqual(report["status"], "pass")
        self.assertEqual(report["summary"]["passed"], report["summary"]["total"])

    def test_wrong_net_fails(self):
        path = self.snapshot()
        payload = json.loads((path / "snapshot.json").read_text())
        payload["components"][1]["pins"][0]["net_name"] = "OTHER"
        write_snapshot(payload, path)
        self.assertEqual(validate_contract(self.contract())["status"], "fail")

    def test_same_name_different_net_identity_fails(self):
        self.snapshot(net_ids=("n1", "different-a", "different-b"))
        report = validate_contract(self.contract())
        self.assertEqual(report["status"], "fail")
        sense = next(c for c in report["checks"] if c["name"] == "connection_2:SENSE")
        self.assertFalse(sense["detail"]["same_sheet_net_identity"])

    def test_stale_source_fails(self):
        self.snapshot()
        self.source.write_text("changed\n")
        report = validate_contract(self.contract())
        self.assertEqual(report["status"], "fail")
        self.assertFalse(next(c for c in report["checks"] if c["name"] == "source_freshness:logic")["pass"])

    def test_unconnected_policy_and_allow_list(self):
        self.snapshot()
        report = validate_contract(self.contract(fail_on_unconnected=True))
        self.assertEqual(report["status"], "fail")
        allowed = [{"sheet": "logic", "designator": "U1", "pin": "3"}]
        report = validate_contract(self.contract(fail_on_unconnected=True, allowed_unconnected=allowed))
        self.assertEqual(report["status"], "pass")


if __name__ == "__main__":
    unittest.main()
