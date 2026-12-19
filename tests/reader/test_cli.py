from __future__ import annotations

import io
import json
import tomllib
import unittest
from contextlib import redirect_stdout
from pathlib import Path

from ad_schematic_reader.cli import build_parser, main
from ad_schematic_reader import __version__


class CliTests(unittest.TestCase):
    def test_manifest_emits_protocol_json(self) -> None:
        stream = io.StringIO()
        with redirect_stdout(stream):
            exit_code = main(["manifest"])
        payload = json.loads(stream.getvalue())

        self.assertEqual(exit_code, 0)
        self.assertEqual(payload["status"], "pass")
        self.assertEqual(payload["meta"]["action"], "runtime.describe")
        self.assertEqual(payload["meta"]["parser_backend"]["name"], "altium-monkey")
        self.assertIn("report.generate", payload["data"]["actions"])
        self.assertIn("simulation.run", payload["data"]["actions"])

    def test_invalid_usage_is_json(self) -> None:
        stream = io.StringIO()
        with redirect_stdout(stream):
            exit_code = main(["net"])
        payload = json.loads(stream.getvalue())

        self.assertEqual(exit_code, 2)
        self.assertEqual(payload["status"], "fail")
        self.assertEqual(payload["diagnostics"][0]["code"], "CLI_USAGE")

    def test_help_flag_cannot_bypass_json_protocol(self) -> None:
        stream = io.StringIO()
        with redirect_stdout(stream):
            exit_code = main(["--help"])
        payload = json.loads(stream.getvalue())

        self.assertEqual(exit_code, 2)
        self.assertEqual(payload["diagnostics"][0]["code"], "CLI_USAGE")

    def test_report_command_uses_report_action(self) -> None:
        args = build_parser().parse_args(["report", "snapshot-dir"])
        request = args.request_factory(args)
        self.assertEqual(request["action"], "report.generate")
        self.assertEqual(request["snapshot_dir"], "snapshot-dir")

    def test_simulate_command_uses_simulation_action(self) -> None:
        args = build_parser().parse_args(
            [
                "simulate",
                "review.cir",
                "--out",
                "simulation-output",
                "--ngspice",
                "tools/ngspice.exe",
                "--timeout",
                "30.5",
            ]
        )
        request = args.request_factory(args)
        self.assertEqual(request["action"], "simulation.run")
        self.assertEqual(request["deck_path"], "review.cir")
        self.assertEqual(request["output_dir"], "simulation-output")
        self.assertEqual(request["ngspice_path"], "tools/ngspice.exe")
        self.assertEqual(request["timeout_seconds"], 30.5)

    def test_protocol_schema_files_are_valid_json(self) -> None:
        schema_dir = (
            Path(__file__).resolve().parents[2]
            / "src"
            / "ad_schematic_reader"
            / "runtime"
            / "schemas"
            / "v1"
        )
        for schema in schema_dir.glob("*.json"):
            with self.subTest(schema=schema.name):
                payload = json.loads(schema.read_text(encoding="utf-8"))
                self.assertIn("$id", payload)

    def test_manifest_actions_match_request_schema(self) -> None:
        stream = io.StringIO()
        with redirect_stdout(stream):
            exit_code = main(["manifest"])
        payload = json.loads(stream.getvalue())
        schema_path = (
            Path(__file__).resolve().parents[2]
            / "src"
            / "ad_schematic_reader"
            / "runtime"
            / "schemas"
            / "v1"
            / "request.schema.json"
        )
        schema = json.loads(schema_path.read_text(encoding="utf-8"))
        self.assertEqual(exit_code, 0)
        self.assertEqual(
            set(payload["data"]["actions"]),
            set(schema["properties"]["action"]["enum"]),
        )

    def test_runtime_version_matches_project_metadata(self) -> None:
        project = Path(__file__).resolve().parents[2] / "pyproject.toml"
        with project.open("rb") as stream:
            metadata = tomllib.load(stream)

        self.assertEqual(__version__, metadata["project"]["version"])
