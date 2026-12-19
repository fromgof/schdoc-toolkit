from __future__ import annotations

import unittest
from pathlib import Path

from ad_schematic_reader.backend.altium_monkey_backend import RawDesign
from ad_schematic_reader.diagnostics import Diagnostic
from ad_schematic_reader.normalization import build_snapshot


def _endpoint(object_id: str) -> dict:
    return {
        "endpoint_id": f"port:{object_id}",
        "role": "port",
        "element_id": object_id,
        "object_id": object_id,
        "name": "SIG",
        "source_sheet": "Main.SchDoc",
    }


def _net(uid: str | None, *object_ids: str) -> dict:
    return {
        "uid": uid,
        "name": "SIG",
        "auto_named": False,
        "aliases": [],
        "source_sheets": ["Main.SchDoc"],
        "terminals": [],
        "graphical": {"wires": ["WIRE_A"], "pins": []},
        "endpoints": [_endpoint(object_id) for object_id in object_ids],
    }


def _design(*nets: dict) -> RawDesign:
    root = Path("C:/fixture")
    return RawDesign(
        input_kind="sheet",
        input_path=root / "Main.SchDoc",
        source_root=root,
        source_files=[
            {
                "relative_path": "Main.SchDoc",
                "role": "schdoc",
                "exists": True,
                "size_bytes": 1,
                "sha256": "fixture",
            }
        ],
        sheets=[
            {
                "id": "sheet:main.schdoc",
                "filename": "Main.SchDoc",
                "relative_path": "Main.SchDoc",
                "sheet_number": None,
                "title": None,
                "is_top_level": True,
            }
        ],
        components=[],
        netlist={"nets": list(nets)},
        symbol_components={},
        backend={"name": "altium-monkey", "version": "test"},
    )


class NetIdentityTests(unittest.TestCase):
    def test_runtime_net_id_ignores_parser_local_uid(self) -> None:
        first = build_snapshot(_design(_net("random-a", "PORT_A", "PORT_B")))
        second = build_snapshot(_design(_net("random-b", "PORT_B", "PORT_A")))

        first_net = first["nets"][0]
        second_net = second["nets"][0]
        self.assertEqual(first["status"], "pass")
        self.assertEqual(second["status"], "pass")
        self.assertEqual(first_net["id"], second_net["id"])
        self.assertTrue(first_net["id"].startswith("net:v1:"))
        self.assertNotIn("parser_net_id", first_net)
        self.assertNotIn("parser_net_id", second_net)

    def test_same_display_name_does_not_merge_distinct_nets(self) -> None:
        snapshot = build_snapshot(
            _design(
                _net("random-a", "PORT_A"),
                _net("random-b", "PORT_B"),
            )
        )

        self.assertEqual(snapshot["status"], "pass")
        self.assertEqual(len(snapshot["nets"]), 2)
        self.assertEqual({net["name"] for net in snapshot["nets"]}, {"SIG"})
        self.assertEqual(len({net["id"] for net in snapshot["nets"]}), 2)

    def test_missing_parser_uid_does_not_discard_net(self) -> None:
        snapshot = build_snapshot(_design(_net(None, "PORT_A")))

        self.assertEqual(snapshot["status"], "pass")
        self.assertEqual(len(snapshot["nets"]), 1)
        self.assertNotIn("parser_net_id", snapshot["nets"][0])

    def test_annotations_are_included_in_v2_snapshot(self) -> None:
        design = _design(_net("random-a", "PORT_A"))
        design.sheets[0]["annotation_state"] = "complete"
        design.annotations = [
            {
                "id": "sheet:main.schdoc:annotation:4",
                "sheet": "Main.SchDoc",
                "source_file": "Main.SchDoc",
                "text": "电源输入",
                "location": None,
                "decode_state": "exact",
            }
        ]

        snapshot = build_snapshot(design)

        self.assertEqual(snapshot["schema"], "ad-schematic-reader/snapshot/v2")
        self.assertEqual(snapshot["annotations"][0]["text"], "电源输入")
        self.assertEqual(snapshot["counts"]["annotations"], 1)

    def test_annotation_warning_does_not_block_connectivity(self) -> None:
        design = _design(_net("random-a", "PORT_A"))
        design.sheets[0]["annotation_state"] = "unavailable"
        design.diagnostics.append(
            Diagnostic(
                "ANNOTATION_PARSE_FAILED",
                "annotation stream unavailable",
                severity="warning",
            )
        )

        snapshot = build_snapshot(design)

        self.assertEqual(snapshot["status"], "pass")
        self.assertEqual(snapshot["verification"]["blocking_diagnostic_codes"], [])

    def test_duplicate_normalized_identity_blocks_confirmation(self) -> None:
        snapshot = build_snapshot(
            _design(
                _net("random-a", "PORT_A"),
                _net("random-b", "PORT_A"),
            )
        )

        self.assertEqual(snapshot["status"], "partial")
        self.assertEqual(len(snapshot["nets"]), 1)
        self.assertIn(
            "NET_ID_DUPLICATE",
            {item["code"] for item in snapshot["diagnostics"]},
        )
