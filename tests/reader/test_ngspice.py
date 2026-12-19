from __future__ import annotations

import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ad_schematic_reader import api
from ad_schematic_reader.diagnostics import ReaderError
from ad_schematic_reader.ngspice import run_ngspice
from ad_schematic_reader.util import sha256_file


class NgspiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.deck = self.root / "review.cir"
        self.output = self.root / "output"
        self.executable = self.root / "ngspice.exe"
        self.executable.write_bytes(b"test-double")
        self.deck.write_text(
            "* Independent review deck\nV1 in 0 1\nR1 in out 1k\nC1 out 0 1u\n.op\n.end\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.temporary.cleanup()

    @staticmethod
    def _completed(
        command: list[str],
        *,
        returncode: int = 0,
        stdout: bytes = b"",
        stderr: bytes = b"",
    ) -> subprocess.CompletedProcess[bytes]:
        return subprocess.CompletedProcess(command, returncode, stdout=stdout, stderr=stderr)

    def _process_success(self, log_text: str = "Operating point calculation completed\n"):
        def invoke(command: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
            if "--version" in command:
                return self._completed(command, stdout=b"ngspice-45.2\n")
            log_path = Path(command[command.index("-o") + 1])
            log_path.write_text(log_text, encoding="utf-8")
            return self._completed(command, stdout=b"batch mode complete\n")

        return invoke

    def test_success_records_hashes_logs_command_and_scope(self) -> None:
        model_dir = self.root / "models"
        model_dir.mkdir()
        nested = model_dir / "nested.inc"
        nested.write_text("* nested values\n", encoding="utf-8")
        model = model_dir / "review models.inc"
        model.write_text('.include "nested.inc"\n* reviewed model values\n', encoding="utf-8")
        self.deck.write_text(
            '* Review deck\n.include "models/review models.inc"\nV1 in 0 1\n'
            "R1 in out 1k\nC1 out 0 1u\n.op\n.end\n",
            encoding="utf-8",
        )

        with patch("ad_schematic_reader.ngspice.subprocess.run", side_effect=self._process_success()) as process:
            status, data, diagnostics = run_ngspice(
                self.deck,
                self.output,
                executable=str(self.executable),
                timeout_seconds=30,
            )

        self.assertEqual(status, "pass")
        self.assertEqual(diagnostics, [])
        self.assertEqual(data["simulation_schema"], "ad-schematic-reader/simulation/v1")
        self.assertEqual(data["design_review_status"], "not_evaluated")
        self.assertEqual(data["engine"]["version"], "ngspice-45.2")
        self.assertEqual(data["deck"]["sha256"], sha256_file(self.deck))
        self.assertEqual(data["execution"]["exit_code"], 0)
        self.assertFalse(data["execution"]["timed_out"])
        self.assertEqual(len(data["dependencies"]), 2)
        self.assertEqual(
            {item["sha256"] for item in data["dependencies"]},
            {sha256_file(model), sha256_file(nested)},
        )
        self.assertEqual(data["command"][1:3], ["-b", "-o"])
        self.assertEqual(
            Path(process.call_args_list[1].kwargs["cwd"]),
            self.root.resolve(),
        )
        report = Path(data["artifacts"]["report"])
        self.assertEqual(json.loads(report.read_text(encoding="utf-8"))["status"], "pass")
        self.assertIn("Operating point", Path(data["artifacts"]["log"]).read_text(encoding="utf-8"))
        self.assertIn("does not prove hardware correctness", data["scope_note"])

    def test_nonzero_exit_fails_even_without_known_failure_text(self) -> None:
        responses = [
            self._completed(["ngspice", "--version"], stdout=b"ngspice-45.2\n"),
            self._completed(["ngspice", "review.cir"], returncode=2, stderr=b"unable to create output\n"),
        ]
        with patch("ad_schematic_reader.ngspice.subprocess.run", side_effect=responses):
            status, data, diagnostics = run_ngspice(
                self.deck, self.output, executable=str(self.executable)
            )

        self.assertEqual(status, "fail")
        self.assertEqual(data["execution"]["exit_code"], 2)
        self.assertIn("NGSPICE_EXIT_NONZERO", {item.code for item in diagnostics})
        self.assertTrue(Path(data["artifacts"]["report"]).is_file())

    def test_numerical_failure_signatures_fail_despite_zero_exit(self) -> None:
        for signature in ("Singular matrix", "No convergence in transient analysis", "Timestep too small"):
            with self.subTest(signature=signature), tempfile.TemporaryDirectory() as temporary:
                output = Path(temporary) / "output"
                with patch(
                    "ad_schematic_reader.ngspice.subprocess.run",
                    side_effect=self._process_success(f"analysis stopped: {signature}\n"),
                ):
                    status, data, diagnostics = run_ngspice(
                        self.deck, output, executable=str(self.executable)
                    )

                self.assertEqual(status, "fail")
                self.assertEqual(data["execution"]["exit_code"], 0)
                failure = next(item for item in diagnostics if item.code == "NGSPICE_NUMERICAL_FAILURE")
                self.assertTrue(
                    any(item in signature.casefold() for item in failure.details["signatures"])
                )
                self.assertTrue(failure.details["excerpt"])

    def test_timeout_is_reported_and_process_output_is_preserved(self) -> None:
        def invoke(command: list[str], **_: object) -> subprocess.CompletedProcess[bytes]:
            if "--version" in command:
                return self._completed(command, stdout=b"ngspice-45.2\n")
            raise subprocess.TimeoutExpired(command, 0.01, output=b"partial stdout", stderr=b"partial stderr")

        with patch("ad_schematic_reader.ngspice.subprocess.run", side_effect=invoke):
            status, data, diagnostics = run_ngspice(
                self.deck,
                self.output,
                executable=str(self.executable),
                timeout_seconds=0.01,
            )

        self.assertEqual(status, "fail")
        self.assertTrue(data["execution"]["timed_out"])
        self.assertEqual(data["execution"]["state"], "timed_out")
        self.assertIn("NGSPICE_TIMEOUT", {item.code for item in diagnostics})
        self.assertEqual(Path(data["artifacts"]["stdout"]).read_bytes(), b"partial stdout")
        self.assertEqual(Path(data["artifacts"]["stderr"]).read_bytes(), b"partial stderr")

    def test_missing_engine_writes_failure_report_without_running(self) -> None:
        with patch("ad_schematic_reader.ngspice.subprocess.run") as process:
            status, data, diagnostics = run_ngspice(
                self.deck,
                self.output,
                executable=str(self.root / "missing-ngspice.exe"),
            )

        process.assert_not_called()
        self.assertEqual(status, "fail")
        self.assertFalse(data["execution"]["attempted"])
        self.assertIn("NGSPICE_NOT_FOUND", {item.code for item in diagnostics})
        self.assertTrue(Path(data["artifacts"]["report"]).is_file())

    def test_missing_include_stops_before_engine_execution(self) -> None:
        self.deck.write_text('.include "missing models.inc"\n.end\n', encoding="utf-8")

        with patch("ad_schematic_reader.ngspice.subprocess.run") as process:
            status, data, diagnostics = run_ngspice(
                self.deck, self.output, executable=str(self.executable)
            )

        process.assert_not_called()
        self.assertEqual(status, "fail")
        self.assertFalse(data["execution"]["attempted"])
        self.assertFalse(data["dependencies"][0]["exists"])
        self.assertIn("NGSPICE_DEPENDENCY_MISSING", {item.code for item in diagnostics})

    def test_missing_deck_writes_failure_report(self) -> None:
        self.deck.unlink()

        status, data, diagnostics = run_ngspice(
            self.deck, self.output, executable=str(self.executable)
        )

        self.assertEqual(status, "fail")
        self.assertIsNone(data["deck"]["sha256"])
        self.assertIn("NGSPICE_DECK_NOT_FOUND", {item.code for item in diagnostics})
        self.assertTrue(Path(data["artifacts"]["report"]).is_file())

    def test_output_cannot_overwrite_deck_or_dependency(self) -> None:
        protected_deck = self.root / "simulation.json"
        original = b"V1 in 0 1\nR1 in 0 1k\n.op\n.end\n"
        protected_deck.write_bytes(original)

        with self.assertRaises(ReaderError) as caught:
            run_ngspice(
                protected_deck,
                self.root,
                executable=str(self.executable),
            )

        self.assertEqual(caught.exception.diagnostic.code, "OUTPUT_PATH_INVALID")
        self.assertEqual(protected_deck.read_bytes(), original)

    def test_json_api_dispatches_simulation_and_marks_write_action(self) -> None:
        result = (
            "pass",
            {
                "simulation_schema": "ad-schematic-reader/simulation/v1",
                "execution": {"exit_code": 0},
            },
            [],
        )
        with patch("ad_schematic_reader.api.run_ngspice", return_value=result) as simulation:
            response = api.dispatch(
                {
                    "action": "simulation.run",
                    "request_id": "simulation-001",
                    "deck_path": "review.cir",
                    "output_dir": "simulation-output",
                    "ngspice_path": "tools/ngspice.exe",
                    "timeout_seconds": 30.5,
                }
            )

        self.assertEqual(response["status"], "pass")
        self.assertFalse(response["read_only"])
        self.assertEqual(response["meta"]["action"], "simulation.run")
        self.assertEqual(response["meta"]["request_id"], "simulation-001")
        simulation.assert_called_once_with(
            Path("review.cir"),
            Path("simulation-output"),
            executable="tools/ngspice.exe",
            timeout_seconds=30.5,
        )

    def test_json_api_rejects_non_positive_timeout(self) -> None:
        with self.assertRaises(ReaderError) as caught:
            api.dispatch(
                {
                    "action": "simulation.run",
                    "deck_path": "review.cir",
                    "output_dir": "simulation-output",
                    "timeout_seconds": 0,
                }
            )

        self.assertEqual(caught.exception.diagnostic.code, "REQUEST_FIELD_INVALID")


if __name__ == "__main__":
    unittest.main()
