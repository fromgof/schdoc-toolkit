from __future__ import annotations

import copy
import unittest

from ad_schematic_reader.queries import connection_query, get_component


def _component(
    component_id: str,
    designator: str,
    pin_number: str,
    net_id: str | None,
    *,
    inventory: str = "complete",
) -> dict:
    state = "connected" if net_id else "unconnected"
    return {
        "id": component_id,
        "designator": designator,
        "value": None,
        "footprint": None,
        "library_ref": None,
        "sheet": "Main.SchDoc",
        "source_file": "Main.SchDoc",
        "pin_inventory_state": inventory,
        "pins": [
            {
                "number": pin_number,
                "name": pin_number,
                "electrical_type": None,
                "connection_point": None,
                "connection_state": state,
                "net_id": net_id,
                "net_name": "SIG" if net_id else None,
                "evidence": {
                    "source_file": "Main.SchDoc",
                    "sheet": "Main.SchDoc",
                    "designator": designator,
                    "pin": pin_number,
                    "parser": "altium-monkey",
                },
            }
        ],
    }


def _snapshot() -> dict:
    first = _component("component:u1", "U1", "1", "net:sig")
    second = _component("component:u2", "U2", "2", "net:sig")
    return {
        "status": "pass",
        "verification": {
            "state": "pass",
            "confirmed": True,
            "blocking_diagnostic_codes": [],
        },
        "components": [first, second],
        "nets": [
            {
                "id": "net:sig",
                "name": "SIG",
                "aliases": [],
                "auto_named": False,
                "source_sheets": ["Main.SchDoc"],
                "endpoint_count": 2,
                "endpoints": [
                    {
                        "id": "endpoint:u1",
                        "role": "pin",
                        "component_id": "component:u1",
                        "designator": "U1",
                        "pin": "1",
                    },
                    {
                        "id": "endpoint:u2",
                        "role": "pin",
                        "component_id": "component:u2",
                        "designator": "U2",
                        "pin": "2",
                    },
                ],
            }
        ],
    }


class ConnectionQueryTests(unittest.TestCase):
    def test_same_compiled_net_is_confirmed_connected(self) -> None:
        status, data, diagnostics = connection_query(
            _snapshot(),
            designator="U1",
            pin="1",
            other_designator="U2",
            other_pin="2",
        )

        self.assertEqual(status, "pass")
        self.assertEqual(data["relation"], "connected")
        self.assertTrue(data["confirmed"])
        self.assertEqual(data["network"]["id"], "net:sig")
        self.assertEqual(diagnostics, [])

    def test_partial_snapshot_never_confirms_relation(self) -> None:
        snapshot = copy.deepcopy(_snapshot())
        snapshot["status"] = "partial"
        snapshot["verification"]["state"] = "partial"
        snapshot["verification"]["confirmed"] = False

        status, data, _ = connection_query(
            snapshot,
            designator="U1",
            pin="1",
            other_designator="U2",
            other_pin="2",
        )

        self.assertEqual(status, "partial")
        self.assertEqual(data["relation"], "unknown")
        self.assertFalse(data["confirmed"])

    def test_partial_pin_inventory_returns_unknown_for_absent_pin(self) -> None:
        snapshot = _snapshot()
        snapshot["components"][0]["pin_inventory_state"] = "partial"

        status, data, diagnostics = connection_query(
            snapshot, designator="U1", pin="999"
        )

        self.assertEqual(status, "partial")
        self.assertEqual(data["primary"]["state"], "unknown")
        self.assertFalse(data["confirmed"])
        self.assertEqual(diagnostics[0].code, "PIN_INVENTORY_UNAVAILABLE")

    def test_duplicate_designator_requires_sheet(self) -> None:
        snapshot = _snapshot()
        duplicate = copy.deepcopy(snapshot["components"][0])
        duplicate["id"] = "component:u1-copy"
        snapshot["components"].append(duplicate)

        status, data, diagnostics = get_component(snapshot, designator="U1")

        self.assertEqual(status, "partial")
        self.assertEqual(data["state"], "unknown")
        self.assertEqual(diagnostics[0].code, "AMBIGUOUS_COMPONENT")
