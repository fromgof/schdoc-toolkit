#!/usr/bin/env python3
"""Regression tests for the skill's standard-library validation scripts."""

import copy
import json
from pathlib import Path
import tempfile
import unittest

import audit_svg
import connectivity_signature as connectivity
import probe_backends


BASE = {
    "schema": "draw-clear-schematics/connectivity-v1",
    "ports": [
        {"name": "VIN", "direction": "input", "net": "VIN"},
        {"name": "VOUT", "direction": "output", "net": "VOUT"},
    ],
    "connections": [
        {"instance": "R1", "pin": "1", "net": "VIN"},
        {"instance": "R1", "pin": "2", "net": "VOUT"},
        {"instance": "C1", "pin": "1", "net": "VOUT"},
        {"instance": "C1", "pin": "2", "net": "GND"},
    ],
}


class ConnectivityTests(unittest.TestCase):
    def test_signature_is_order_independent(self):
        reordered = copy.deepcopy(BASE)
        reordered["ports"].reverse()
        reordered["connections"].reverse()
        self.assertEqual(connectivity.signature(BASE), connectivity.signature(reordered))

    def test_network_change_changes_signature(self):
        changed = copy.deepcopy(BASE)
        changed["connections"][1]["net"] = "SW"
        self.assertNotEqual(connectivity.signature(BASE), connectivity.signature(changed))

    def test_duplicate_port_is_rejected(self):
        changed = copy.deepcopy(BASE)
        changed["ports"].append(copy.deepcopy(changed["ports"][0]))
        with self.assertRaises(connectivity.ContractError):
            connectivity.validate_contract(changed)

    def test_duplicate_instance_pin_is_rejected(self):
        changed = copy.deepcopy(BASE)
        changed["connections"].append(copy.deepcopy(changed["connections"][0]))
        with self.assertRaises(connectivity.ContractError):
            connectivity.validate_contract(changed)

    def test_compare_exit_codes(self):
        with tempfile.TemporaryDirectory() as directory:
            before = Path(directory) / "before.json"
            after = Path(directory) / "after.json"
            before.write_text(json.dumps(BASE), encoding="utf-8")
            after.write_text(json.dumps(BASE), encoding="utf-8")
            self.assertEqual(connectivity.main([str(before), "--compare", str(after)]), 0)
            changed = copy.deepcopy(BASE)
            changed["connections"][0]["net"] = "INPUT"
            after.write_text(json.dumps(changed), encoding="utf-8")
            self.assertEqual(connectivity.main([str(before), "--compare", str(after)]), 1)


class SvgAuditTests(unittest.TestCase):
    def write_svg(self, directory, body):
        path = Path(directory) / "test.svg"
        path.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 100">' + body + "</svg>",
            encoding="utf-8",
        )
        return path

    def test_missing_text_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_svg(directory, '<text x="10" y="20">R1</text>')
            report = audit_svg.audit_file(path, ["R1", "C1"])
            self.assertFalse(report["passed"])
            self.assertIn("missing-text", {item["code"] for item in report["findings"]})

    def test_marked_long_diagonal_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_svg(directory, '<path class="wire power" d="M0 0 L100 100"/>')
            report = audit_svg.audit_file(path, diagonal_min_length=40)
            self.assertIn("diagonal-wire", {item["code"] for item in report["findings"]})

    def test_out_of_bounds_text_is_an_error(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_svg(directory, '<text x="195" y="20">LONG LABEL</text>')
            report = audit_svg.audit_file(path)
            self.assertFalse(report["passed"])
            self.assertIn("text-out-of-bounds", {item["code"] for item in report["findings"]})

    def test_outlined_text_cannot_pass_expected_text_check(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_svg(directory, '<path d="M0 0 L10 0"/>')
            report = audit_svg.audit_file(path, ["R1"])
            codes = {item["code"] for item in report["findings"]}
            self.assertIn("text-as-path-possible", codes)
            self.assertFalse(report["passed"])

    def test_multiline_tspans_keep_independent_positions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = self.write_svg(
                directory,
                '<text x="100" y="40" font-size="14" text-anchor="middle">'
                '<tspan x="100" dy="14">R1</tspan>'
                '<tspan x="100" dy="14">1 kΩ</tspan></text>',
            )
            report = audit_svg.audit_file(path, ["R1", "1 kΩ"])
            self.assertTrue(report["passed"], report["findings"])
            self.assertEqual([item["text"] for item in report["texts"]], ["R1", "1 kΩ"])
            self.assertNotEqual(report["texts"][0]["y"], report["texts"][1]["y"])


class ProbeTests(unittest.TestCase):
    def test_probe_has_expected_shape(self):
        report = probe_backends.probe_environment()
        self.assertIn("schemdraw", report["modules"])
        self.assertIn("kicad-cli", report["commands"])
        self.assertIsInstance(report["recommendations"], list)
        self.assertTrue(report["recommendations"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
