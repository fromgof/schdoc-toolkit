"""Versioned, JSON-first API for the schematic-reader runtime."""

from __future__ import annotations

import importlib.metadata
import math
import sys
import uuid
from pathlib import Path
from typing import Any, Callable

from ad_schematic_reader import __version__
from ad_schematic_reader.backend.altium_monkey_backend import load_design
from ad_schematic_reader.diagnostics import Diagnostic, ReaderError
from ad_schematic_reader.ngspice import DEFAULT_TIMEOUT_SECONDS, run_ngspice
from ad_schematic_reader.normalization import build_snapshot
from ad_schematic_reader.queries import (
    connection_query,
    get_component,
    get_net,
    list_components,
    list_nets,
    summary,
)
from ad_schematic_reader.reporting import build_report
from ad_schematic_reader.snapshot import load_snapshot, verify_snapshot, write_snapshot

API_VERSION = "v1"
RUNTIME_NAME = "ad-schematic-reader"


def runtime_describe(*, request_id: str | None = None) -> dict[str, Any]:
    """Return runtime protocol and parser metadata without reading a design."""

    return _response(
        "runtime.describe",
        "pass",
        {
            "runtime_name": RUNTIME_NAME,
            "runtime_version": __version__,
            "api_version": API_VERSION,
            "parser_backend": _parser_backend_metadata(),
            "supported_inputs": [".PrjPcb", ".SchDoc"],
            "actions": [
                "runtime.describe",
                "project.inspect",
                "project.snapshot",
                "project.summary",
                "component.list",
                "component.get",
                "net.list",
                "net.get",
                "connection.query",
                "report.generate",
                "simulation.run",
                "artifact.verify",
            ],
            "simulation_backend": {
                "name": "ngspice",
                "bundled": False,
                "requires_independent_deck": True,
            },
            "schemas": [
                "runtime/schemas/v1/request.schema.json",
                "runtime/schemas/v1/response.schema.json",
                "runtime/schemas/v1/snapshot.schema.json",
            ],
            "read_only_by_default": True,
        },
        request_id=request_id,
    )


def inspect_project(input_path: Path, *, request_id: str | None = None) -> dict[str, Any]:
    """Parse an input and return its verified file closure and compact summary."""

    snapshot = _build_snapshot(input_path)
    return _response(
        "project.inspect",
        snapshot["status"],
        {
            "snapshot_id": snapshot["snapshot_id"],
            "input": snapshot["input"],
            "backend": snapshot["backend"],
            "verification": snapshot["verification"],
            "source_files": snapshot["source_files"],
            "sheets": snapshot["sheets"],
            "counts": snapshot["counts"],
        },
        snapshot["diagnostics"],
        request_id=request_id,
        source_sha256=snapshot["input"]["source_sha256"],
    )


def create_snapshot(
    input_path: Path, output_dir: Path, *, request_id: str | None = None
) -> dict[str, Any]:
    """Parse an input and persist the normalized snapshot to an explicit directory."""

    snapshot = _build_snapshot(input_path)
    _validate_output_dir(snapshot, output_dir)
    artifact = write_snapshot(snapshot, output_dir)
    return _response(
        "project.snapshot",
        snapshot["status"],
        {"artifact": artifact, "verification": snapshot["verification"]},
        snapshot["diagnostics"],
        request_id=request_id,
        source_sha256=snapshot["input"]["source_sha256"],
    )


def project_summary(snapshot_dir: Path, *, request_id: str | None = None) -> dict[str, Any]:
    return _run_snapshot_query("project.summary", snapshot_dir, summary, request_id=request_id)


def generate_report(snapshot_dir: Path, *, request_id: str | None = None) -> dict[str, Any]:
    return _run_snapshot_query("report.generate", snapshot_dir, build_report, request_id=request_id)


def run_simulation(
    deck_path: Path,
    output_dir: Path,
    *,
    ngspice_path: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
    request_id: str | None = None,
) -> dict[str, Any]:
    """Run an independent SPICE deck; do not infer a deck from schematic connectivity."""

    status, data, diagnostics = run_ngspice(
        deck_path,
        output_dir,
        executable=ngspice_path,
        timeout_seconds=timeout_seconds,
    )
    return _response(
        "simulation.run", status, data, diagnostics, request_id=request_id
    )


def component_list(
    snapshot_dir: Path,
    *,
    designator: str | None = None,
    sheet: str | None = None,
    limit: int = 100,
    offset: int = 0,
    request_id: str | None = None,
) -> dict[str, Any]:
    return _run_snapshot_query(
        "component.list",
        snapshot_dir,
        lambda snapshot: list_components(
            snapshot,
            designator=designator,
            sheet=sheet,
            limit=limit,
            offset=offset,
        ),
        request_id=request_id,
    )


def component_get(
    snapshot_dir: Path,
    *,
    designator: str,
    sheet: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    return _run_snapshot_query(
        "component.get",
        snapshot_dir,
        lambda snapshot: get_component(snapshot, designator=designator, sheet=sheet),
        request_id=request_id,
    )


def net_list(
    snapshot_dir: Path,
    *,
    contains: str | None = None,
    limit: int = 100,
    offset: int = 0,
    request_id: str | None = None,
) -> dict[str, Any]:
    return _run_snapshot_query(
        "net.list",
        snapshot_dir,
        lambda snapshot: list_nets(
            snapshot, contains=contains, limit=limit, offset=offset
        ),
        request_id=request_id,
    )


def net_get(
    snapshot_dir: Path,
    *,
    name: str | None = None,
    net_id: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    return _run_snapshot_query(
        "net.get",
        snapshot_dir,
        lambda snapshot: get_net(snapshot, name=name, net_id=net_id),
        request_id=request_id,
    )


def query_connection(
    snapshot_dir: Path,
    *,
    designator: str,
    pin: str,
    sheet: str | None = None,
    other_designator: str | None = None,
    other_pin: str | None = None,
    other_sheet: str | None = None,
    request_id: str | None = None,
) -> dict[str, Any]:
    return _run_snapshot_query(
        "connection.query",
        snapshot_dir,
        lambda snapshot: connection_query(
            snapshot,
            designator=designator,
            pin=pin,
            sheet=sheet,
            other_designator=other_designator,
            other_pin=other_pin,
            other_sheet=other_sheet,
        ),
        request_id=request_id,
    )


def artifact_verify(snapshot_dir: Path, *, request_id: str | None = None) -> dict[str, Any]:
    result = verify_snapshot(snapshot_dir)
    diagnostics: list[Diagnostic] = []
    status = "pass"
    if result["state"] != "current":
        status = "partial"
        diagnostics.append(
            Diagnostic(
                "SNAPSHOT_STALE",
                "One or more source files no longer match this snapshot.",
                severity="warning",
                path=str(snapshot_dir.expanduser().resolve()),
                details={"changed_source_count": len(result["changed_sources"])},
            )
        )
    return _response(
        "artifact.verify", status, result, diagnostics, request_id=request_id
    )


def dispatch(request: dict[str, Any]) -> dict[str, Any]:
    """Dispatch a JSON request through the public versioned action set."""

    if not isinstance(request, dict):
        raise ReaderError(
            Diagnostic("REQUEST_INVALID", "Request must be a JSON object.")
        )
    action = _required_text(request, "action")
    request_id = _optional_text(request.get("request_id"))
    if action == "net.get":
        _exactly_one_text(request, "name", "net_id")
    handlers: dict[str, Callable[[], dict[str, Any]]] = {
        "runtime.describe": lambda: runtime_describe(request_id=request_id),
        "project.inspect": lambda: inspect_project(
            Path(_required_text(request, "input_path")), request_id=request_id
        ),
        "project.snapshot": lambda: create_snapshot(
            Path(_required_text(request, "input_path")),
            Path(_required_text(request, "output_dir")),
            request_id=request_id,
        ),
        "project.summary": lambda: project_summary(
            Path(_required_text(request, "snapshot_dir")), request_id=request_id
        ),
        "component.list": lambda: component_list(
            Path(_required_text(request, "snapshot_dir")),
            designator=_optional_text(request.get("designator")),
            sheet=_optional_text(request.get("sheet")),
            limit=_non_negative_int(request.get("limit", 100), "limit", minimum=1),
            offset=_non_negative_int(request.get("offset", 0), "offset"),
            request_id=request_id,
        ),
        "component.get": lambda: component_get(
            Path(_required_text(request, "snapshot_dir")),
            designator=_required_text(request, "designator"),
            sheet=_optional_text(request.get("sheet")),
            request_id=request_id,
        ),
        "net.list": lambda: net_list(
            Path(_required_text(request, "snapshot_dir")),
            contains=_optional_text(request.get("contains")),
            limit=_non_negative_int(request.get("limit", 100), "limit", minimum=1),
            offset=_non_negative_int(request.get("offset", 0), "offset"),
            request_id=request_id,
        ),
        "net.get": lambda: net_get(
            Path(_required_text(request, "snapshot_dir")),
            name=_optional_text(request.get("name")),
            net_id=_optional_text(request.get("net_id")),
            request_id=request_id,
        ),
        "connection.query": lambda: query_connection(
            Path(_required_text(request, "snapshot_dir")),
            designator=_required_text(request, "designator"),
            pin=_required_text(request, "pin"),
            sheet=_optional_text(request.get("sheet")),
            other_designator=_optional_text(request.get("other_designator")),
            other_pin=_optional_text(request.get("other_pin")),
            other_sheet=_optional_text(request.get("other_sheet")),
            request_id=request_id,
        ),
        "report.generate": lambda: generate_report(
            Path(_required_text(request, "snapshot_dir")), request_id=request_id
        ),
        "simulation.run": lambda: run_simulation(
            Path(_required_text(request, "deck_path")),
            Path(_required_text(request, "output_dir")),
            ngspice_path=_optional_text(request.get("ngspice_path")),
            timeout_seconds=_positive_number(
                request.get("timeout_seconds", DEFAULT_TIMEOUT_SECONDS),
                "timeout_seconds",
            ),
            request_id=request_id,
        ),
        "artifact.verify": lambda: artifact_verify(
            Path(_required_text(request, "snapshot_dir")), request_id=request_id
        ),
    }
    if action not in handlers:
        raise ReaderError(
            Diagnostic(
                "ACTION_UNSUPPORTED",
                "Request action is not supported by this runtime.",
                details={"action": action},
            )
        )
    return handlers[action]()


def error_response(
    diagnostic: Diagnostic, *, action: str = "runtime.error", request_id: str | None = None
) -> dict[str, Any]:
    """Create a protocol-compliant failure response for CLI exception handling."""

    return _response(action, "fail", {}, [diagnostic], request_id=request_id)


def _build_snapshot(input_path: Path) -> dict[str, Any]:
    return build_snapshot(load_design(input_path))


def _run_snapshot_query(
    action: str,
    snapshot_dir: Path,
    query: Callable[[dict[str, Any]], tuple[str, dict[str, Any], list[Diagnostic]]],
    *,
    request_id: str | None,
) -> dict[str, Any]:
    snapshot = load_snapshot(snapshot_dir)
    status, data, diagnostics = query(snapshot)
    return _response(
        action,
        status,
        data,
        diagnostics,
        request_id=request_id,
        source_sha256=snapshot["input"].get("source_sha256"),
    )


def _validate_output_dir(snapshot: dict[str, Any], output_dir: Path) -> None:
    destination = output_dir.expanduser().resolve()
    source_root = Path(snapshot["input"]["source_root"]).resolve()
    try:
        destination.relative_to(source_root)
    except ValueError:
        return
    raise ReaderError(
        Diagnostic(
            "OUTPUT_PATH_INVALID",
            "Snapshot output directory must be outside the source project directory.",
            path=str(destination),
            details={"source_root": str(source_root)},
        )
    )


def _response(
    action: str,
    status: str,
    data: dict[str, Any],
    diagnostics: list[Diagnostic] | list[dict[str, Any]] | None = None,
    *,
    request_id: str | None = None,
    source_sha256: str | None = None,
) -> dict[str, Any]:
    serialized_diagnostics = [
        item.to_dict() if isinstance(item, Diagnostic) else item
        for item in (diagnostics or [])
    ]
    meta: dict[str, Any] = {
        "request_id": request_id or uuid.uuid4().hex,
        "action": action,
        "runtime_version": __version__,
        "runtime_mode": _runtime_mode(),
        "parser_backend": _parser_backend_metadata(),
    }
    if source_sha256:
        meta["source_sha256"] = source_sha256
    return {
        "api_version": API_VERSION,
        "status": status,
        "ok": status == "pass",
        "read_only": action not in {"project.snapshot", "simulation.run"},
        "data": data,
        "diagnostics": serialized_diagnostics,
        "meta": meta,
    }


def _parser_backend_metadata() -> dict[str, str | None]:
    try:
        version = importlib.metadata.version("altium-monkey")
    except importlib.metadata.PackageNotFoundError:
        version = None
    return {"name": "altium-monkey", "version": version}


def _runtime_mode() -> str:
    """Identify the bundled executable across supported Windows packagers."""

    if getattr(sys, "frozen", False) or getattr(sys, "__compiled__", False):
        return "packaged"
    if any(
        Path(value).name.casefold() == "ad-schematic-reader-agent.exe"
        for value in (sys.executable, sys.argv[0])
    ):
        return "packaged"
    return "python"


def _required_text(request: dict[str, Any], field: str) -> str:
    value = _optional_text(request.get(field))
    if value:
        return value
    raise ReaderError(
        Diagnostic(
            "REQUEST_FIELD_MISSING",
            "Request is missing a required non-empty field.",
            details={"field": field},
        )
    )


def _optional_text(value: object | None) -> str | None:
    text = str(value or "").strip()
    return text or None


def _non_negative_int(value: object, field: str, *, minimum: int = 0) -> int:
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise ReaderError(
            Diagnostic(
                "REQUEST_FIELD_INVALID",
                "Request field must be an integer.",
                details={"field": field, "value": value},
            )
        ) from exc
    if result < minimum:
        raise ReaderError(
            Diagnostic(
                "REQUEST_FIELD_INVALID",
                "Request integer field is below its minimum value.",
                details={"field": field, "minimum": minimum, "value": result},
            )
        )
    return result


def _positive_number(value: object, field: str) -> float:
    try:
        result = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError) as exc:
        raise ReaderError(
            Diagnostic(
                "REQUEST_FIELD_INVALID",
                "Request field must be a number.",
                details={"field": field, "value": value},
            )
        ) from exc
    if not math.isfinite(result) or result <= 0:
        raise ReaderError(
            Diagnostic(
                "REQUEST_FIELD_INVALID",
                "Request numeric field must be finite and greater than zero.",
                details={"field": field, "value": value},
            )
        )
    return result


def _exactly_one_text(request: dict[str, Any], first: str, second: str) -> None:
    if bool(_optional_text(request.get(first))) != bool(_optional_text(request.get(second))):
        return
    raise ReaderError(
        Diagnostic(
            "REQUEST_FIELD_INVALID",
            "Exactly one selector field must be supplied.",
            details={"fields": [first, second]},
        )
    )
