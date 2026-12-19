"""Regenerate the fabricated validator example; run from the repository root."""
from pathlib import Path
import json

from ad_schematic_reader.snapshot import write_snapshot
from ad_schematic_reader.util import sha256_file

root = Path("examples/synthetic")
root.mkdir(parents=True, exist_ok=True)
source = root / "source.txt"
source.write_text(
    "This is a synthetic source token for hash/freshness tests only.\n"
    "It is not an Altium schematic and was not produced by a parser.\n", encoding="utf-8", newline="\n")
components = [
    {"designator": "R1", "value": "1k", "pins": [
        {"number": "1", "name": "1", "net_name": "VCC", "net_id": "net-vcc", "connection_state": "connected"},
        {"number": "2", "name": "2", "net_name": "SENSE", "net_id": "net-sense", "connection_state": "connected"}]},
    {"designator": "R2", "value": "10k", "pins": [
        {"number": "1", "name": "1", "net_name": "FAULT", "net_id": "net-fault", "connection_state": "connected"},
        {"number": "2", "name": "2", "net_name": "GND", "net_id": "net-gnd", "connection_state": "connected"}]},
    {"designator": "U1", "value": "SYNTHETIC COMPARATOR", "pins": [
        {"number": "1", "name": "IN", "net_name": "SENSE", "net_id": "net-sense", "connection_state": "connected"},
        {"number": "2", "name": "VCC", "net_id": "net-vcc", "net_name": "VCC", "connection_state": "connected"},
        {"number": "3", "name": "NC", "net_name": None, "net_id": None, "connection_state": "unconnected"},
        {"number": "4", "name": "OUT", "net_name": "FAULT", "net_id": "net-fault", "connection_state": "connected"}]},
]
snapshot = {
    "schema": "ad-schematic-reader/snapshot/v2", "snapshot_id": "synthetic-contract-example", "status": "pass",
    "verification": {"state": "pass", "confirmed": True, "blocking_diagnostic_codes": []},
    "input": {"source_root": "examples/synthetic", "source_sha256": sha256_file(source)},
    "backend": {"name": "synthetic-test-double", "version": "1"}, "counts": {"components": 3},
    "source_files": [{"relative_path": "source.txt", "sha256": sha256_file(source), "exists": True}],
    "sheets": [{"file": "synthetic.txt", "name": "SYNTHETIC"}], "components": components,
    "nets": [], "annotations": [], "diagnostics": [],
}
write_snapshot(snapshot, root / "snapshot")
contract = {
    "schema": "schdoc-toolkit/connection-contract/v1",
    "description": "Fabricated data for validator demonstration only; not a real circuit or parser result.",
    "snapshots": {"logic": "snapshot"},
    "connections": [
        {"name": "sense_input", "net": "SENSE", "pins": [
            {"sheet": "logic", "designator": "R1", "pin": "2"},
            {"sheet": "logic", "designator": "U1", "pin": "1"}]},
        {"name": "fault_output", "net": "FAULT", "pins": [
            {"sheet": "logic", "designator": "U1", "pin": "4"},
            {"sheet": "logic", "designator": "R2", "pin": "1"}]},
        {"name": "supply", "net": "VCC", "pins": [
            {"sheet": "logic", "designator": "R1", "pin": "1"},
            {"sheet": "logic", "designator": "U1", "pin": "2"}]},
    ],
    "expected_values": [{"sheet": "logic", "designator": "R1", "value": "1k"}],
    "fail_on_unconnected": True,
    "allowed_unconnected": [{"sheet": "logic", "designator": "U1", "pin": "3"}],
}
(root / "connection-contract.json").write_text(
    json.dumps(contract, indent=2) + "\n", encoding="utf-8", newline="\n"
)
print(root / "connection-contract.json")
