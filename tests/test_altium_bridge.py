from __future__ import annotations

from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from schdoc_toolkit.altium_bridge import AltiumBridge, BridgeError, VENDOR, encode_build, make_bundle
from schdoc_toolkit.cli import main


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.exchange = self.root / "exchange"
        self.exchange.mkdir()
        self.engine = self.root / "X2.EXE"
        self.engine.write_bytes(b"test double")

    def tearDown(self):
        self.temporary.cleanup()

    def bridge(self):
        value = object.__new__(AltiumBridge)
        value.executable = self.engine
        value.exchange = self.exchange
        value.timeout = 1.0
        value.vendor = VENDOR
        return value

    def test_build_encoding_uses_existing_library_and_exact_coordinates(self):
        library = self.root / "parts.SchLib"
        library.write_bytes(b"synthetic library placeholder")
        lines = encode_build({"parts": [{"designator": "R1", "symbol_library": str(library),
                                         "symbol": "R", "x": 1.25, "y": 2.5}],
                              "wires": [[0, 0, 10, 0]],
                              "net_labels": [{"x": 10, "y": 0, "text": "SENSE"}]})
        self.assertIn("R1", lines[0])
        self.assertEqual(lines[1], "WIRE|0|0|100000|0")
        self.assertEqual(lines[2], "NETLABEL|100000|0|0|SENSE")
        with self.assertRaisesRegex(ValueError, "cannot carry"):
            encode_build({"parts": [{"designator": "R1", "symbol_library": str(library),
                                     "symbol": "R", "x": 0, "y": 0, "comment": "bad|field"}]})

    def test_bundle_replaces_machine_exchange_path(self):
        bundle = make_bundle(VENDOR, self.exchange)
        text = bundle.read_text(encoding="latin-1")
        self.assertIn(str(self.exchange.resolve()), text)
        self.assertNotIn("C:\\Users\\Public\\altium_mcp\\", text)
        self.assertNotIn("Documents\\kimi\\tasks", text)

    def test_mutation_requires_consent_before_any_command(self):
        bridge = self.bridge()
        with self.assertRaisesRegex(BridgeError, "requires --apply"):
            bridge.build({}, apply=False)
        with self.assertRaisesRegex(BridgeError, "requires --apply"):
            bridge.edit({}, apply=False)

    def test_cli_rejects_unconfirmed_build_without_altium(self):
        output = io.StringIO()
        with redirect_stdout(output):
            code = main(["build", "does-not-need-to-exist.json"])
        self.assertEqual(code, 2)
        self.assertIn("requires --apply", output.getvalue())

    def test_edit_backs_up_and_resolves_real_pin(self):
        sheet = self.root / "board.SchDoc"
        sheet.write_bytes(b"saved source")
        bridge = self.bridge()
        replies = [
            {"success": True, "request_id": "pins", "result": {"pins": [
                {"designator": "R1", "pin": "1", "name": "1", "x": 10000, "y": 20000}]}},
            {"success": True, "request_id": "edit", "result": {"applied": 1, "errors": []}},
        ]
        spec = {"sheet_path": str(sheet), "operations": [
            {"op": "add_wire", "points": ["R1.1", [100, 100]]}]}
        with patch("schdoc_toolkit.altium_bridge.ExchangeLock"), \
             patch.object(bridge, "_execute_locked", side_effect=replies) as execute:
            result = bridge.edit(spec, apply=True, save=False, backup_dir=self.root / "backup")
        self.assertEqual(execute.call_count, 2)
        self.assertEqual(Path(result["backup"]).read_bytes(), sheet.read_bytes())
        self.assertIsNone(result["after_saved_sha256"])
        self.assertIn("WIRE|10000|20000|1000000|1000000",
                      (self.exchange / "sch_edit_spec.txt").read_text(encoding="utf-8-sig"))

    def test_mutating_timeout_is_unknown_and_never_retried(self):
        bridge = self.bridge()
        with patch("schdoc_toolkit.altium_bridge.make_bundle", return_value=self.root / "bundle.pas"), \
             patch("schdoc_toolkit.altium_bridge.subprocess.Popen") as launch, \
             patch("schdoc_toolkit.altium_bridge.time.monotonic", side_effect=[0.0, 2.0]):
            with self.assertRaises(BridgeError) as captured:
                bridge._execute_locked("edit_schematic", {}, mutating=True)
        self.assertEqual(captured.exception.data["outcome"], "unknown")
        self.assertEqual(launch.call_count, 1)

    def test_response_must_carry_the_same_request_id(self):
        bridge = self.bridge()

        def respond(command):
            request = json.loads((self.exchange / "request.json").read_text())
            (self.exchange / "response.json").write_text(json.dumps({
                "success": True, "request_id": request["request_id"], "result": {"pins": []}}), encoding="utf-8-sig")

        with patch("schdoc_toolkit.altium_bridge.make_bundle", return_value=self.root / "bundle.pas"), \
             patch("schdoc_toolkit.altium_bridge.subprocess.Popen", side_effect=respond):
            result = bridge._execute_locked("get_schematic_pins", {}, mutating=False)
        self.assertEqual(result["result"]["pins"], [])


if __name__ == "__main__":
    unittest.main()
