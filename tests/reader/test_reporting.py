from __future__ import annotations

import copy
import tempfile
import unittest
from pathlib import Path

from ad_schematic_reader import api
from ad_schematic_reader.reporting import build_report
from ad_schematic_reader.snapshot import write_snapshot
from ad_schematic_reader.util import sha256_file


def _component(
    component_id: str,
    designator: str | None,
    *,
    value: str = "10K",
    library_ref: str = "Res2",
    footprint: str = "0603",
    sheet: str = "Main.SchDoc",
    pins: list[dict] | None = None,
) -> dict:
    return {
        "id": component_id,
        "designator": designator,
        "logical_designator": designator,
        "physical_designator": designator,
        "value": value,
        "library_ref": library_ref,
        "footprint": footprint,
        "sheet": sheet,
        "source_file": sheet,
        "pin_inventory_state": "complete",
        "pins": pins or [],
    }


def _pin(number: str, state: str, net_id: str | None = None) -> dict:
    return {
        "number": number,
        "name": f"PIN{number}",
        "connection_state": state,
        "net_id": net_id,
        "evidence": {"parser": "altium-monkey", "pin": number},
    }


def _endpoint(designator: str, pin: str, sheet: str = "Main.SchDoc") -> dict:
    return {
        "id": f"{sheet}:{designator}.{pin}",
        "role": "pin",
        "designator": designator,
        "pin": pin,
        "pin_name": f"PIN{pin}",
        "sheet": sheet,
        "source_file": sheet,
        "component_id": f"component:{designator}",
    }


def _snapshot() -> dict:
    return {
        "snapshot_id": "report-fixture",
        "status": "pass",
        "verification": {"state": "pass", "confirmed": True},
        "sheets": [
            {
                "filename": "Main.SchDoc",
                "relative_path": "Main.SchDoc",
                "annotation_state": "complete",
            },
            {
                "filename": "Power.SchDoc",
                "relative_path": "Power.SchDoc",
                "annotation_state": "complete",
            },
        ],
        "components": [
            _component("component:R1", "R1", pins=[_pin("1", "connected", "net:signal")]),
            _component(
                "component:R2",
                "R2",
                pins=[
                    _pin("1", "connected", "net:signal"),
                    _pin("2", "connected", "net:possible-stub"),
                ],
            ),
            _component(
                "component:U1A",
                "U1",
                value="GATE",
                library_ref="Driver",
                footprint="SOIC-8",
                pins=[_pin("35", "unconnected")],
            ),
            _component(
                "component:U1B",
                "U1",
                value="GATE",
                library_ref="Driver",
                footprint="SOIC-8",
                sheet="Power.SchDoc",
            ),
            _component("component:C?", "C?", value="100nF", library_ref="CAP", footprint="0603"),
        ],
        "nets": [
            {
                "id": "net:signal",
                "name": "SIG",
                "auto_named": False,
                "source_sheets": ["Main.SchDoc"],
                "endpoints": [_endpoint("R1", "1"), _endpoint("R2", "1")],
            },
            {
                "id": "net:possible-stub",
                "name": "N$2",
                "auto_named": True,
                "source_sheets": ["Main.SchDoc"],
                "endpoints": [
                    _endpoint("R2", "2"),
                    {"id": "port:1", "role": "port", "name": "OFF_PAGE"},
                ],
            },
        ],
        "annotations": [
            {
                "id": "sheet:main.schdoc:annotation:4",
                "sheet": "Main.SchDoc",
                "source_file": "Main.SchDoc",
                "text": "输入电压：24V",
                "location": {"x": 10.0, "y": 20.0},
                "decode_state": "exact",
            }
        ],
        "diagnostics": [],
    }


class ReportTests(unittest.TestCase):
    def test_combined_report_groups_bom_and_preserves_review_boundaries(self) -> None:
        status, data, diagnostics = build_report(_snapshot())

        self.assertEqual(status, "pass")
        self.assertEqual(diagnostics, [])
        self.assertTrue(data["bom"]["complete"])
        self.assertEqual(data["bom"]["component_occurrence_count"], 5)
        self.assertEqual(data["bom"]["logical_component_count"], 4)
        self.assertEqual(data["bom"]["group_count"], 3)
        resistor = next(
            group for group in data["bom"]["groups"] if group["designators"] == ["R1", "R2"]
        )
        self.assertEqual(resistor["quantity"], 2)
        driver = next(
            group for group in data["bom"]["groups"] if group["designators"] == ["U1"]
        )
        self.assertEqual(driver["quantity"], 1)
        self.assertEqual(driver["component_ids"], ["component:U1A", "component:U1B"])
        unannotated = next(
            group for group in data["bom"]["groups"] if group["designators"] == ["C?"]
        )
        self.assertEqual(unannotated["review_flags"], ["UNANNOTATED_DESIGNATOR"])

        self.assertEqual(data["annotations"]["state"], "complete")
        self.assertEqual(data["annotations"]["items"][0]["text"], "输入电压：24V")
        issues = data["connectivity_issues"]
        self.assertEqual(issues["confirmation"], "confirmed")
        self.assertEqual(issues["counts"]["unconnected_pins"], 1)
        self.assertEqual(issues["counts"]["single_pin_networks"], 1)
        self.assertEqual(issues["single_pin_networks"][0]["review_state"], "possible_stub")
        self.assertEqual(issues["single_pin_networks"][0]["other_endpoint_count"], 1)
        self.assertEqual(data["power_review"]["status"], "not_evaluated")
        self.assertEqual(len(data["power_review"]["items"]), 6)
        self.assertEqual(data["power_review"]["items"][-1]["id"], "simulation")

    def test_conflicting_logical_designator_makes_bom_partial(self) -> None:
        snapshot = copy.deepcopy(_snapshot())
        snapshot["components"][3]["value"] = "DIFFERENT"

        status, data, diagnostics = build_report(snapshot)

        self.assertEqual(status, "partial")
        self.assertFalse(data["bom"]["complete"])
        self.assertEqual(data["bom"]["unresolved_components"][0]["reason"], "conflicting_designator")
        self.assertIn("BOM_DESIGNATOR_CONFLICT", {item.code for item in diagnostics})

    def test_unavailable_annotations_are_not_reported_as_empty(self) -> None:
        snapshot = copy.deepcopy(_snapshot())
        snapshot["sheets"][1]["annotation_state"] = "unavailable"
        snapshot["diagnostics"] = [
            {
                "code": "ANNOTATION_PARSE_FAILED",
                "message": "annotation stream unavailable",
                "severity": "warning",
                "path": "Power.SchDoc",
            }
        ]

        status, data, diagnostics = build_report(snapshot)

        self.assertEqual(status, "partial")
        self.assertEqual(data["annotations"]["state"], "partial")
        self.assertEqual(data["annotations"]["count"], 1)
        self.assertIn("ANNOTATION_PARSE_FAILED", {item.code for item in diagnostics})

    def test_json_api_reads_persistent_v2_report_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "Main.SchDoc"
            source.write_bytes(b"synthetic-report-source")
            snapshot = _snapshot()
            snapshot.update(
                {
                    "schema": "ad-schematic-reader/snapshot/v2",
                    "input": {
                        "source_root": str(root),
                        "source_sha256": "synthetic-source",
                    },
                    "backend": {"name": "altium-monkey", "version": "test"},
                    "source_files": [
                        {
                            "relative_path": source.name,
                            "sha256": sha256_file(source),
                            "exists": True,
                        }
                    ],
                    "counts": {},
                }
            )
            output = root / "snapshot"
            write_snapshot(snapshot, output)

            response = api.dispatch(
                {"action": "report.generate", "snapshot_dir": str(output)}
            )
            verification = api.artifact_verify(output)

        self.assertEqual(response["status"], "pass")
        self.assertEqual(response["data"]["report_schema"], "ad-schematic-reader/report/v1")
        self.assertEqual(response["data"]["annotations"]["items"][0]["text"], "输入电压：24V")
        self.assertEqual(verification["data"]["state"], "current")


if __name__ == "__main__":
    unittest.main()
