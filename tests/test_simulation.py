from __future__ import annotations

import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from schdoc_toolkit.simulation import evaluate, extract_measurements, run_simulation


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.deck = self.root / "review.cir"
        self.deck.write_text("* synthetic\nV1 in 0 1\nR1 in out 1k\nC1 out 0 1u\n.op\n.end\n")
        self.engine = self.root / "ngspice.exe"
        self.engine.write_bytes(b"test double")
        self.assertions = self.root / "assertions.json"
        self.assertions.write_text(json.dumps({
            "schema": "schdoc-toolkit/simulation-assertions/v1",
            "measurements": {"vout": {"min": 0.89, "max": 0.91},
                             "trip": {"target": 10, "tolerance": 0.1}}}))

    def tearDown(self):
        self.temporary.cleanup()

    def completed(self, command, stdout=b"", returncode=0):
        return subprocess.CompletedProcess(command, returncode, stdout, b"")

    def fake_success(self, log="vout = 9.000000e-01\ntrip = 10.02\n"):
        def invoke(command, **kwargs):
            if "--version" in command:
                return self.completed(command, b"ngspice-test\n")
            Path(command[command.index("-o") + 1]).write_text(log)
            return self.completed(command)
        return invoke

    def test_extract_and_evaluate(self):
        values = extract_measurements("vout = 9.000000e-01\ntrip = 10.02\nbad = nan\n")
        self.assertAlmostEqual(values["vout"], 0.9)
        checks = evaluate(values, {"measurements": {"vout": {"target": 0.9, "tolerance": 0.01}}})
        self.assertTrue(checks[0]["pass"])

    def test_success_requires_numeric_assertions(self):
        with patch("schdoc_toolkit.simulation.subprocess.run", side_effect=self.fake_success()):
            report = run_simulation(self.deck, self.root / "out", executable=str(self.engine), assertions=self.assertions)
        self.assertEqual(report["status"], "pass")
        self.assertEqual(len(report["checks"]), 2)
        self.assertTrue((self.root / "out/simulation.json").is_file())

    def test_execution_only_is_not_a_pass(self):
        with patch("schdoc_toolkit.simulation.subprocess.run", side_effect=self.fake_success()):
            report = run_simulation(self.deck, self.root / "out", executable=str(self.engine))
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["diagnostics"][0]["code"], "NO_NUMERIC_ASSERTIONS")

    def test_convergence_signature_fails(self):
        with patch("schdoc_toolkit.simulation.subprocess.run",
                   side_effect=self.fake_success("vout = 0.9\ntrip = 10\nsingular matrix\n")):
            report = run_simulation(self.deck, self.root / "out", executable=str(self.engine), assertions=self.assertions)
        self.assertEqual(report["status"], "fail")
        self.assertTrue(report["fatal_patterns"])

    def test_timeout_is_failure(self):
        with patch("schdoc_toolkit.simulation.subprocess.run", side_effect=subprocess.TimeoutExpired("ngspice", 1)):
            report = run_simulation(self.deck, self.root / "out", executable=str(self.engine), timeout=1)
        self.assertEqual(report["status"], "fail")
        self.assertEqual(report["diagnostics"][0]["code"], "NGSPICE_TIMEOUT")


if __name__ == "__main__":
    unittest.main()
