"""Command-line interface that emits exactly one JSON response on stdout."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Callable

from ad_schematic_reader import api
from ad_schematic_reader.diagnostics import Diagnostic, ReaderError


class CliUsageError(Exception):
    """An argparse error converted to the runtime JSON protocol."""


class JsonArgumentParser(argparse.ArgumentParser):
    """Prevent argparse from printing non-JSON usage errors."""

    def error(self, message: str) -> None:
        raise CliUsageError(message)


def build_parser() -> argparse.ArgumentParser:
    parser = JsonArgumentParser(
        prog="ad-schematic-reader-agent",
        description="Read verified Altium schematic connectivity as JSON.",
        add_help=False,
    )
    commands = parser.add_subparsers(dest="command", required=True)

    _command(commands, "manifest", _manifest_request)

    command = _command(commands, "inspect", _inspect_request)
    command.add_argument("input_path", type=Path)

    command = _command(commands, "snapshot", _snapshot_request)
    command.add_argument("input_path", type=Path)
    command.add_argument("--out", dest="output_dir", type=Path, required=True)

    command = _command(commands, "summary", _snapshot_only_request)
    command.add_argument("snapshot_dir", type=Path)

    command = _command(commands, "report", _snapshot_only_request)
    command.add_argument("snapshot_dir", type=Path)

    command = _command(commands, "simulate", _simulate_request)
    command.add_argument("deck_path", type=Path)
    command.add_argument("--out", dest="output_dir", type=Path, required=True)
    command.add_argument("--ngspice", dest="ngspice_path")
    command.add_argument("--timeout", dest="timeout_seconds", type=_positive_float, default=120.0)

    command = _command(commands, "components", _components_request)
    command.add_argument("snapshot_dir", type=Path)
    command.add_argument("--designator")
    command.add_argument("--sheet")
    _pagination_arguments(command)

    command = _command(commands, "component", _component_request)
    command.add_argument("snapshot_dir", type=Path)
    command.add_argument("--designator", required=True)
    command.add_argument("--sheet")

    command = _command(commands, "nets", _nets_request)
    command.add_argument("snapshot_dir", type=Path)
    command.add_argument("--contains")
    _pagination_arguments(command)

    command = _command(commands, "net", _net_request)
    command.add_argument("snapshot_dir", type=Path)
    selectors = command.add_mutually_exclusive_group(required=True)
    selectors.add_argument("--id", dest="net_id")
    selectors.add_argument("--name")

    command = _command(commands, "connection", _connection_request)
    command.add_argument("snapshot_dir", type=Path)
    command.add_argument("--designator", required=True)
    command.add_argument("--pin", required=True)
    command.add_argument("--sheet")
    command.add_argument("--other-designator")
    command.add_argument("--other-pin")
    command.add_argument("--other-sheet")

    command = _command(commands, "verify", _snapshot_only_request)
    command.add_argument("snapshot_dir", type=Path)

    command = _command(commands, "request", _request_payload)
    command.add_argument("--request-file", type=Path)

    return parser


def main(argv: list[str] | None = None) -> int:
    """Run the CLI and return a process status after writing protocol JSON."""

    _configure_stdio()
    response: dict[str, Any]
    pretty = False
    try:
        parser = build_parser()
        args = parser.parse_args(argv)
        pretty = bool(args.pretty)
        response = api.dispatch(args.request_factory(args))
    except CliUsageError as exc:
        response = api.error_response(
            Diagnostic("CLI_USAGE", str(exc)), action="runtime.cli"
        )
        return_code = 2
    except ReaderError as exc:
        response = api.error_response(exc.diagnostic)
        return_code = 1
    except Exception as exc:
        response = api.error_response(
            Diagnostic(
                "UNEXPECTED_ERROR",
                f"Unexpected runtime error: {type(exc).__name__}: {exc}",
            )
        )
        return_code = 1
    else:
        return_code = 0 if response["status"] == "pass" else 1
    _emit(response, pretty=pretty)
    return return_code


def _command(
    commands: argparse._SubParsersAction[argparse.ArgumentParser],
    name: str,
    request_factory: Callable[[argparse.Namespace], dict[str, Any]],
) -> argparse.ArgumentParser:
    command = commands.add_parser(name, add_help=False)
    command.add_argument("--pretty", action="store_true")
    command.set_defaults(request_factory=request_factory)
    return command


def _pagination_arguments(command: argparse.ArgumentParser) -> None:
    command.add_argument("--limit", type=_positive_int, default=100)
    command.add_argument("--offset", type=_non_negative_int, default=0)


def _manifest_request(_: argparse.Namespace) -> dict[str, Any]:
    return {"action": "runtime.describe"}


def _inspect_request(args: argparse.Namespace) -> dict[str, Any]:
    return {"action": "project.inspect", "input_path": str(args.input_path)}


def _snapshot_request(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "action": "project.snapshot",
        "input_path": str(args.input_path),
        "output_dir": str(args.output_dir),
    }


def _snapshot_only_request(args: argparse.Namespace) -> dict[str, Any]:
    actions = {
        "summary": "project.summary",
        "report": "report.generate",
        "verify": "artifact.verify",
    }
    return {"action": actions[args.command], "snapshot_dir": str(args.snapshot_dir)}


def _simulate_request(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "action": "simulation.run",
        "deck_path": str(args.deck_path),
        "output_dir": str(args.output_dir),
        "ngspice_path": args.ngspice_path,
        "timeout_seconds": args.timeout_seconds,
    }


def _components_request(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "action": "component.list",
        "snapshot_dir": str(args.snapshot_dir),
        "designator": args.designator,
        "sheet": args.sheet,
        "limit": args.limit,
        "offset": args.offset,
    }


def _component_request(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "action": "component.get",
        "snapshot_dir": str(args.snapshot_dir),
        "designator": args.designator,
        "sheet": args.sheet,
    }


def _nets_request(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "action": "net.list",
        "snapshot_dir": str(args.snapshot_dir),
        "contains": args.contains,
        "limit": args.limit,
        "offset": args.offset,
    }


def _net_request(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "action": "net.get",
        "snapshot_dir": str(args.snapshot_dir),
        "name": args.name,
        "net_id": args.net_id,
    }


def _connection_request(args: argparse.Namespace) -> dict[str, Any]:
    return {
        "action": "connection.query",
        "snapshot_dir": str(args.snapshot_dir),
        "designator": args.designator,
        "pin": args.pin,
        "sheet": args.sheet,
        "other_designator": args.other_designator,
        "other_pin": args.other_pin,
        "other_sheet": args.other_sheet,
    }


def _request_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.request_file:
        try:
            source = args.request_file.read_text(encoding="utf-8")
        except OSError as exc:
            raise ReaderError(
                Diagnostic(
                    "REQUEST_READ_FAILED",
                    f"Unable to read request JSON: {exc}",
                    path=str(args.request_file),
                )
            ) from exc
    else:
        source = sys.stdin.read()
    try:
        payload = json.loads(source)
    except json.JSONDecodeError as exc:
        raise ReaderError(
            Diagnostic(
                "REQUEST_JSON_INVALID",
                f"Request is not valid JSON: {exc.msg}",
            )
        ) from exc
    if not isinstance(payload, dict):
        raise ReaderError(
            Diagnostic("REQUEST_INVALID", "Request must be a JSON object.")
        )
    return payload


def _positive_int(value: str) -> int:
    result = _non_negative_int(value)
    if result < 1:
        raise argparse.ArgumentTypeError("must be at least 1")
    return result


def _positive_float(value: str) -> float:
    try:
        result = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be a number") from exc
    if not math.isfinite(result) or result <= 0:
        raise argparse.ArgumentTypeError("must be a finite number greater than zero")
    return result


def _non_negative_int(value: str) -> int:
    try:
        result = int(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("must be an integer") from exc
    if result < 0:
        raise argparse.ArgumentTypeError("must be non-negative")
    return result


def _emit(payload: dict[str, Any], *, pretty: bool) -> None:
    json.dump(
        payload,
        sys.stdout,
        ensure_ascii=False,
        indent=2 if pretty else None,
        separators=None if pretty else (",", ":"),
        sort_keys=True,
    )
    sys.stdout.write("\n")


def _configure_stdio() -> None:
    """Keep JSON protocol bytes UTF-8 on Windows consoles and pipes."""

    for stream in (sys.stdin, sys.stdout):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        try:
            reconfigure(encoding="utf-8", errors="strict")
        except (OSError, ValueError):
            # Test doubles and already-closed streams may not support this.
            continue
