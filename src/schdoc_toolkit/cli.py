"""Command-line interface for SchDoc Toolkit."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

from . import __version__
from .altium_bridge import AltiumBridge, BridgeError
from .contracts import validate_contract
from .simulation import run_simulation


def _json(path: str | Path) -> dict:
    value = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def _emit(command: str, status: str, data, pretty: bool = True) -> None:
    print(json.dumps({"schema": "schdoc-toolkit/response/v1", "command": command,
                      "status": status, "data": data}, ensure_ascii=False,
                     indent=2 if pretty else None))


def _altium_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--altium", help="Altium X2.EXE; otherwise ALTIUM_EXE/registry/common install paths")
    parser.add_argument("--exchange", help="Bridge exchange directory; default: SCHDOC_EXCHANGE_DIR or the public altium_mcp directory")
    parser.add_argument("--timeout", type=float, default=180.0)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="schdoc-toolkit", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    validate = commands.add_parser("validate", help="Validate a pin-level connection contract")
    validate.add_argument("contract")
    validate.add_argument("--snapshot", action="append", default=[], metavar="NAME=DIR",
                          help="Override a snapshot directory from the contract; repeatable")
    validate.add_argument("--no-verify-source", action="store_true",
                          help="Skip source freshness checks (integrity and contract checks still run)")
    validate.add_argument("--out", help="Also save the full report as JSON")

    simulate = commands.add_parser("simulate", help="Run an independent ngspice deck with numeric assertions")
    simulate.add_argument("deck")
    simulate.add_argument("--out", required=True)
    simulate.add_argument("--ngspice")
    simulate.add_argument("--assertions", help="schdoc-toolkit/simulation-assertions/v1 JSON")
    simulate.add_argument("--timeout", type=float, default=120.0)

    check = commands.add_parser("check", help="Check saved .SchDoc/.PrjPcb files for drafting problems")
    check.add_argument("path")
    check.add_argument("--out", help="Also save the report as JSON")

    render = commands.add_parser("render", help="Render a saved .SchDoc to PNG without starting Altium")
    render.add_argument("sheet")
    render.add_argument("--out", required=True)
    render.add_argument("--dpi", type=float, default=150.0)
    render.add_argument("--unit", choices=("mil", "mm"), default="mil")
    render.add_argument("--bbox", type=float, nargs=4, metavar=("X1", "Y1", "X2", "Y2"))

    pins = commands.add_parser("pins", help="Read live placed-pin connection points from Altium")
    pins.add_argument("sheet")
    pins.add_argument("--designator", action="append", default=[])
    _altium_options(pins)

    build = commands.add_parser("build", help="Build a new schematic from a JSON circuit specification")
    build.add_argument("spec")
    build.add_argument("--apply", action="store_true", help="Explicitly permit Altium to create a new sheet")
    _altium_options(build)

    edit = commands.add_parser("edit", help="Edit an existing .SchDoc after a mandatory backup")
    edit.add_argument("spec", help="JSON with sheet_path, operations and optional unit")
    edit.add_argument("--apply", action="store_true", help="Explicitly permit Altium modification")
    edit.add_argument("--save", action="store_true", help="Save after editing; otherwise review in Altium")
    edit.add_argument("--backup-dir", help="Required directory for the pre-edit saved-file backup")
    _altium_options(edit)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "validate":
            overrides = {}
            for item in args.snapshot:
                name, separator, path = item.partition("=")
                if not separator or not name or not path:
                    raise ValueError("--snapshot must be NAME=DIR")
                overrides[name] = path
            result = validate_contract(args.contract, overrides, verify_sources=not args.no_verify_source)
            if args.out:
                output = Path(args.out).expanduser().resolve()
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _emit(args.command, result["status"], result)
            return 0 if result["status"] == "pass" else 1

        if args.command == "simulate":
            result = run_simulation(args.deck, args.out, executable=args.ngspice,
                                    assertions=args.assertions, timeout=args.timeout)
            _emit(args.command, result["status"], result)
            return 0 if result["status"] == "pass" else 1

        if args.command == "check":
            from .vendor.altium_mcp.schematic_check import check_sheet, project_sheets
            source = Path(args.path).expanduser().resolve()
            if source.is_dir():
                paths = sorted(source.rglob("*.SchDoc")) + sorted(source.rglob("*.schdoc"))
            elif source.suffix.lower() == ".prjpcb":
                paths = project_sheets(source)
            else:
                paths = [source]
            if not paths:
                raise ValueError("No .SchDoc files found")
            reports = [check_sheet(path) for path in paths]
            issue_count = sum(len(report["issues"]) for report in reports)
            result = {"schema": "schdoc-toolkit/drafting-check/v1", "sheets": reports,
                      "issue_count": issue_count,
                      "scope": "Saved-file drafting checks only; not connectivity proof, ERC or electrical approval."}
            if args.out:
                Path(args.out).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            _emit(args.command, "pass" if issue_count == 0 else "fail", result)
            return 0 if issue_count == 0 else 1

        if args.command == "render":
            from .vendor.altium_mcp.pcb_geometry import unit_factor
            from .vendor.altium_mcp.render import render_sheet
            from .vendor.altium_mcp.schdoc_reader import read_schdoc
            sheet = Path(args.sheet).expanduser().resolve()
            if sheet.suffix.lower() != ".schdoc" or not sheet.is_file():
                raise ValueError(f"Not an existing .SchDoc: {sheet}")
            scale = unit_factor(args.unit) / unit_factor("mil")
            box = [value * scale for value in args.bbox] if args.bbox else None
            image, result = render_sheet(read_schdoc(sheet), box, args.dpi)
            output = Path(args.out).expanduser().resolve()
            output.parent.mkdir(parents=True, exist_ok=True)
            image.save(output, format="PNG")
            result["output"] = str(output)
            _emit(args.command, "pass", result)
            return 0

        if args.command in {"build", "edit"} and not args.apply:
            raise BridgeError(f"{args.command} requires --apply; no Altium command was sent")
        bridge = AltiumBridge(args.altium, args.exchange, args.timeout)
        if args.command == "pins":
            result = bridge.pins(args.sheet, args.designator)
        elif args.command == "build":
            result = bridge.build(_json(args.spec), apply=args.apply)
        elif args.command == "edit":
            result = bridge.edit(_json(args.spec), apply=args.apply, save=args.save, backup_dir=args.backup_dir)
        else:
            raise ValueError(f"Unknown command: {args.command}")
        _emit(args.command, "pass", result)
        return 0
    except BridgeError as exc:
        _emit(args.command, "fail", {"error": str(exc), **exc.data})
        return 3 if exc.data.get("outcome") == "unknown" else 2
    except Exception as exc:
        _emit(args.command, "fail", {"error": f"{type(exc).__name__}: {exc}"})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
