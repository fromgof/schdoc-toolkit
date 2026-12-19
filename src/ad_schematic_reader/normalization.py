"""Build deterministic, evidence-carrying connectivity snapshots."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any

from ad_schematic_reader.backend.altium_monkey_backend import RawDesign
from ad_schematic_reader.diagnostics import Diagnostic
from ad_schematic_reader.util import canonical_digest, canonical_json, normalize_name

SNAPSHOT_SCHEMA = "ad-schematic-reader/snapshot/v2"
NET_ID_SCHEMA = "ad-schematic-reader/net-id/v1"

# These conditions mean that the runtime cannot make a project-wide confirmed
# connectivity statement. Individual parser observations remain in the snapshot,
# but every query is surfaced with status=partial.
CONNECTIVITY_BLOCKING_DIAGNOSTICS = frozenset(
    {
        "PROJECT_HIERARCHY_UNAVAILABLE",
        "PROJECT_SHEETS_NOT_LISTED",
        "SYMBOL_PIN_PARSE_FAILED",
        "SYMBOL_PIN_MAP_MISSING",
        "NET_ID_DUPLICATE",
        "ENDPOINT_COMPONENT_AMBIGUOUS",
        "ENDPOINT_COMPONENT_UNRESOLVED",
        "ENDPOINT_SHEET_UNRESOLVED",
        "PIN_MULTI_NET",
        "NETLIST_PIN_NOT_ON_SYMBOL",
    }
)


def build_snapshot(raw: RawDesign) -> dict[str, Any]:
    """Convert parser output into the only model consumed by queries and agents."""

    diagnostics = list(raw.diagnostics)
    sheets = sorted(raw.sheets, key=lambda item: normalize_name(item["filename"]))
    sheet_by_name = {normalize_name(item["filename"]): item for item in sheets}
    known_filenames = [item["filename"] for item in sheets]
    designator_sheets: dict[str, set[str]] = defaultdict(set)
    for (sheet_key, _), symbol in raw.symbol_components.items():
        designator = _optional_text(symbol.get("designator"))
        if designator:
            designator_sheets[normalize_name(designator)].add(sheet_key)
    multi_sheet_designators = {
        designator
        for designator, source_sheets in designator_sheets.items()
        if len(source_sheets) > 1
    }

    components: list[dict[str, Any]] = []
    by_sheet_designator: dict[tuple[str, str], list[str]] = defaultdict(list)
    by_sheet_source_id: dict[tuple[str, str], list[str]] = defaultdict(list)
    by_sheet_pin_point: dict[tuple[str, str, str, int, int, str], list[str]] = (
        defaultdict(list)
    )
    raw_components = sorted(
        raw.components,
        key=lambda item: (
            normalize_name(_component_sheet(item)),
            normalize_name(item.get("designator")),
            str(item.get("compiled_component_id") or item.get("source_unique_id") or ""),
        ),
    )
    for raw_component in raw_components:
        sheet_filename = _component_sheet(raw_component)
        sheet = sheet_by_name.get(normalize_name(sheet_filename))
        source_unique_id = str(raw_component.get("source_unique_id") or "")
        symbol = raw.symbol_components.get(
            (normalize_name(sheet_filename), source_unique_id)
        )
        component_id = str(
            raw_component.get("compiled_component_id")
            or f"{sheet['id'] if sheet else 'sheet:unknown'}:component:{source_unique_id}"
        )
        designator = _optional_text(raw_component.get("designator"))
        pin_count = int((raw_component.get("classification") or {}).get("pin_count") or 0)
        pin_inventory_state = (
            "partial"
            if designator and normalize_name(designator) in multi_sheet_designators
            else "complete"
            if symbol is not None or pin_count == 0
            else "unknown"
        )
        component = {
            "id": component_id,
            "designator": designator,
            "logical_designator": _optional_text(
                raw_component.get("logical_designator")
            ),
            "physical_designator": _optional_text(
                raw_component.get("physical_designator")
            ),
            "source_unique_id": source_unique_id or None,
            "sheet_id": sheet["id"] if sheet else None,
            "sheet": sheet_filename or None,
            "source_file": sheet["relative_path"] if sheet else None,
            "value": _optional_text(raw_component.get("value")),
            "footprint": _optional_text(raw_component.get("footprint")),
            "library_ref": _optional_text(raw_component.get("library_ref")),
            "description": _optional_text(raw_component.get("description")),
            "classification": raw_component.get("classification") or {},
            "parameters": raw_component.get("parameters") or {},
            "component_origin": "compiled_project",
            "pin_inventory_state": pin_inventory_state,
            "pins": [],
            "_symbol_pins": (symbol or {}).get("pins", []),
        }
        if pin_inventory_state == "unknown":
            diagnostics.append(
                Diagnostic(
                    "SYMBOL_PIN_MAP_MISSING",
                    "Project component could not be matched to its source symbol pins.",
                    severity="warning",
                    path=sheet_filename or str(raw.input_path),
                    details={
                        "designator": designator,
                        "source_unique_id": source_unique_id or None,
                    },
                )
            )
        components.append(component)
        _index_component(
            component,
            by_sheet_designator,
            by_sheet_source_id,
            by_sheet_pin_point,
        )

    _append_source_only_components(
        raw,
        sheet_by_name,
        components,
        by_sheet_designator,
        by_sheet_source_id,
        by_sheet_pin_point,
        multi_sheet_designators,
    )

    nets: list[dict[str, Any]] = []
    connected_net_ids: dict[tuple[str, str], set[str]] = defaultdict(set)
    pin_endpoint_details: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    seen_net_ids: set[str] = set()
    raw_nets = [
        (
            _runtime_net_id(item),
            item,
        )
        for item in raw.netlist.get("nets", [])
    ]
    for net_id, raw_net in sorted(raw_nets, key=lambda item: item[0]):
        if net_id in seen_net_ids:
            diagnostics.append(
                Diagnostic(
                    "NET_ID_DUPLICATE",
                    "Distinct parser nets produced the same normalized net identity.",
                    severity="warning",
                    path=str(raw.input_path),
                    details={
                        "net_id": net_id,
                        "name": raw_net.get("name"),
                    },
                )
            )
            continue
        seen_net_ids.add(net_id)
        source_sheets = _resolve_source_sheets(
            raw_net.get("source_sheets") or [], known_filenames
        )
        endpoints = []
        for endpoint_index, raw_endpoint in enumerate(raw_net.get("endpoints") or []):
            endpoint, endpoint_diagnostics = _normalize_endpoint(
                raw_endpoint,
                net_id=net_id,
                endpoint_index=endpoint_index,
                source_sheets=source_sheets,
                known_filenames=known_filenames,
                sheet_by_name=sheet_by_name,
                by_sheet_designator=by_sheet_designator,
                by_sheet_source_id=by_sheet_source_id,
                by_sheet_pin_point=by_sheet_pin_point,
            )
            diagnostics.extend(endpoint_diagnostics)
            endpoints.append(endpoint)
            if (
                endpoint["role"] == "pin"
                and endpoint.get("component_id")
                and endpoint.get("pin") is not None
            ):
                connected_net_ids[
                    (endpoint["component_id"], str(endpoint["pin"]))
                ].add(net_id)
                pin_endpoint_details[
                    (endpoint["component_id"], str(endpoint["pin"]))
                ].append(endpoint)
        endpoints.sort(key=lambda item: item["id"])
        nets.append(
            {
                "id": net_id,
                "name": _optional_text(raw_net.get("name")),
                "auto_named": bool(raw_net.get("auto_named")),
                "aliases": sorted(
                    {_optional_text(value) for value in raw_net.get("aliases") or []}
                    - {None}
                ),
                "source_sheets": source_sheets,
                "terminal_count": len(raw_net.get("terminals") or []),
                "endpoint_count": len(endpoints),
                "endpoints": endpoints,
            }
        )

    net_by_id = {item["id"]: item for item in nets}
    component_by_id = {item["id"]: item for item in components}
    for component in components:
        symbol_pins = component.pop("_symbol_pins", [])
        if component["pin_inventory_state"] == "unknown":
            continue
        if component["pin_inventory_state"] == "partial":
            component["pins"] = _partial_inventory_pin_rows(
                component,
                connected_net_ids,
                pin_endpoint_details,
                net_by_id,
                diagnostics,
                raw.backend["name"],
            )
            continue
        pin_rows = []
        for symbol_pin in symbol_pins:
            number = str(symbol_pin["number"])
            net_ids = sorted(connected_net_ids.get((component["id"], number), set()))
            if len(net_ids) == 1:
                net = net_by_id[net_ids[0]]
                connection_state = "connected"
                net_id = net["id"]
                net_name = net["name"]
            elif len(net_ids) == 0:
                connection_state = "unconnected"
                net_id = None
                net_name = None
            else:
                connection_state = "unknown"
                net_id = None
                net_name = None
                diagnostics.append(
                    Diagnostic(
                        "PIN_MULTI_NET",
                        "One symbol pin maps to multiple compiled nets.",
                        severity="warning",
                        path=component.get("source_file"),
                        details={
                            "designator": component.get("designator"),
                            "pin": number,
                            "net_ids": net_ids,
                        },
                    )
                )
            pin_rows.append(
                {
                    "number": number,
                    "name": symbol_pin.get("name"),
                    "electrical_type": symbol_pin.get("electrical_type"),
                    "connection_point": symbol_pin.get("connection_point"),
                    "connection_state": connection_state,
                    "net_id": net_id,
                    "net_name": net_name,
                    "evidence": {
                        "source_file": component.get("source_file"),
                        "sheet": component.get("sheet"),
                        "designator": component.get("designator"),
                        "pin": number,
                        "parser": raw.backend["name"],
                    },
                }
            )
        pin_rows.sort(key=lambda item: _pin_sort_key(item["number"]))
        component["pins"] = pin_rows

    _check_component_endpoint_coverage(components, nets, component_by_id, diagnostics)
    source_summary = [
        {
            "relative_path": item["relative_path"],
            "sha256": item.get("sha256"),
            "exists": item["exists"],
        }
        for item in sorted(raw.source_files, key=lambda item: item["relative_path"])
    ]
    source_sha256 = canonical_digest(source_summary)
    snapshot_id = canonical_digest(
        {
            "schema": SNAPSHOT_SCHEMA,
            "input_kind": raw.input_kind,
            "backend": raw.backend,
            "source_files": source_summary,
        }
    )[:32]
    blocking_codes = sorted(
        {
            diagnostic.code
            for diagnostic in diagnostics
            if diagnostic.code in CONNECTIVITY_BLOCKING_DIAGNOSTICS
            or diagnostic.severity == "error"
        }
    )
    status = "partial" if blocking_codes else "pass"
    diagnostics_json = sorted(
        (item.to_dict() for item in diagnostics),
        key=lambda item: (
            item["severity"],
            item["code"],
            item.get("path") or "",
            str(item.get("details") or ""),
        ),
    )
    return {
        "schema": SNAPSHOT_SCHEMA,
        "snapshot_id": snapshot_id,
        "status": status,
        "verification": {
            "state": status,
            "confirmed": status == "pass",
            "blocking_diagnostic_codes": blocking_codes,
        },
        "input": {
            "kind": raw.input_kind,
            "entry_file": raw.input_path.name,
            "source_root": str(raw.source_root),
            "input_path": str(raw.input_path),
            "source_sha256": source_sha256,
        },
        "backend": raw.backend,
        "source_files": sorted(
            raw.source_files, key=lambda item: item["relative_path"]
        ),
        "sheets": sheets,
        "components": sorted(components, key=lambda item: item["id"]),
        "nets": sorted(nets, key=lambda item: item["id"]),
        "annotations": sorted(
            raw.annotations,
            key=lambda item: (normalize_name(item.get("sheet")), str(item.get("id"))),
        ),
        "counts": {
            "sheets": len(sheets),
            "components": len(components),
            "nets": len(nets),
            "annotations": len(raw.annotations),
            "connected_symbol_pins": sum(
                1
                for component in components
                for pin in component["pins"]
                if pin["connection_state"] == "connected"
            ),
            "unconnected_symbol_pins": sum(
                1
                for component in components
                for pin in component["pins"]
                if pin["connection_state"] == "unconnected"
            ),
            "unknown_symbol_pins": sum(
                1
                for component in components
                for pin in component["pins"]
                if pin["connection_state"] == "unknown"
            ),
            "unknown_pin_inventory_components": sum(
                1
                for component in components
                if component["pin_inventory_state"] != "complete"
            ),
        },
        "diagnostics": diagnostics_json,
    }


def _runtime_net_id(raw_net: dict[str, Any]) -> str:
    """Derive a stable runtime net identity without exposing parser-local UIDs."""

    identity = {
        "schema": NET_ID_SCHEMA,
        "name": _optional_text(raw_net.get("name")),
        "auto_named": bool(raw_net.get("auto_named")),
        "aliases": _canonical_identity_value(raw_net.get("aliases") or []),
        "source_sheets": _canonical_identity_value(
            raw_net.get("source_sheets") or []
        ),
        "terminals": _canonical_identity_value(raw_net.get("terminals") or []),
        "endpoints": _canonical_identity_value(raw_net.get("endpoints") or []),
        "graphical": _canonical_identity_value(raw_net.get("graphical") or {}),
    }
    return f"net:v1:{canonical_digest(identity)}"


def _canonical_identity_value(value: Any) -> Any:
    """Normalize parser evidence so list ordering cannot alter a net identity."""

    if isinstance(value, dict):
        return {
            str(key): _canonical_identity_value(item)
            for key, item in sorted(value.items(), key=lambda item: str(item[0]))
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        normalized = [_canonical_identity_value(item) for item in value]
        return sorted(normalized, key=canonical_json)
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _append_source_only_components(
    raw: RawDesign,
    sheet_by_name: dict[str, dict[str, Any]],
    components: list[dict[str, Any]],
    by_sheet_designator: dict[tuple[str, str], list[str]],
    by_sheet_source_id: dict[tuple[str, str], list[str]],
    by_sheet_pin_point: dict[tuple[str, str, str, int, int, str], list[str]],
    multi_sheet_designators: set[str],
) -> None:
    """Expose source symbols omitted by the project component list.

    Some multi-part source symbols are represented in the compiled netlist but
    omitted from ``AltiumDesign.to_json().components``. They remain valid source
    evidence, so retain them as distinct source-symbol components rather than
    dropping their endpoints or assigning them by a display-name guess.
    """

    compiled_logical_keys = {
        (normalize_name(component.get("sheet")), normalize_name(component.get("designator")))
        for component in components
        if component.get("sheet") and component.get("designator")
    }
    grouped_symbols: dict[tuple[str, str], list[tuple[str, dict[str, Any]]]] = defaultdict(list)
    for (sheet_key, source_unique_id), symbol in raw.symbol_components.items():
        designator = _optional_text(symbol.get("designator"))
        if not designator:
            continue
        logical_key = (sheet_key, normalize_name(designator))
        if logical_key in compiled_logical_keys:
            continue
        grouped_symbols[logical_key].append((source_unique_id, symbol))

    for (sheet_key, designator_key), members in sorted(grouped_symbols.items()):
        sheet = sheet_by_name.get(sheet_key)
        if sheet is None:
            continue
        source_unique_ids = sorted(source_unique_id for source_unique_id, _ in members)
        symbols = [symbol for _, symbol in members]
        exemplar = symbols[0]
        symbol_pins, pin_inventory_state = _group_symbol_pins(symbols)
        designator = _optional_text(exemplar.get("designator"))
        if designator and normalize_name(designator) in multi_sheet_designators:
            pin_inventory_state = "partial"
        component = {
            "id": f"{sheet['id']}:source-component:{designator_key}",
            "designator": designator,
            "logical_designator": designator,
            "physical_designator": designator,
            "source_unique_id": source_unique_ids[0] if len(source_unique_ids) == 1 else None,
            "source_unique_ids": source_unique_ids,
            "sheet_id": sheet["id"],
            "sheet": sheet["filename"],
            "source_file": sheet["relative_path"],
            "value": _optional_text(exemplar.get("value")),
            "footprint": _optional_text(exemplar.get("footprint")),
            "library_ref": _optional_text(exemplar.get("library_ref")),
            "description": _optional_text(exemplar.get("description")),
            "classification": {
                "pin_count": len(symbol_pins),
                "source_symbol_only": True,
            },
            "parameters": exemplar.get("parameters") or {},
            "component_origin": "source_symbol_group",
            "pin_inventory_state": pin_inventory_state,
            "pins": [],
            "_symbol_pins": symbol_pins,
        }
        components.append(component)
        _index_component(
            component,
            by_sheet_designator,
            by_sheet_source_id,
            by_sheet_pin_point,
        )


def _group_symbol_pins(
    symbols: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], str]:
    """Return a single pin inventory for graphical parts of one logical symbol."""

    pin_maps = [
        {str(pin["number"]): pin for pin in symbol.get("pins") or []}
        for symbol in symbols
    ]
    if not pin_maps:
        return [], "unknown"
    expected_numbers = set(pin_maps[0])
    if any(set(pin_map) != expected_numbers for pin_map in pin_maps[1:]):
        return [], "partial"
    output: list[dict[str, Any]] = []
    for number in sorted(expected_numbers, key=_pin_sort_key):
        candidates = [pin_map[number] for pin_map in pin_maps]
        names = {_optional_text(pin.get("name")) for pin in candidates}
        electrical_types = {
            _optional_text(pin.get("electrical_type")) for pin in candidates
        }
        if len(names) != 1 or len(electrical_types) != 1:
            return [], "partial"
        output.append(
            {
                "number": number,
                "name": next(iter(names)),
                "electrical_type": next(iter(electrical_types)),
                # A multi-part symbol has several graphical connection points for
                # the same logical pin inventory. Endpoint records retain the
                # exact point selected by the compiled netlist.
                "connection_point": candidates[0].get("connection_point")
                if len(candidates) == 1
                else None,
            }
        )
    return output, "complete"


def _partial_inventory_pin_rows(
    component: dict[str, Any],
    connected_net_ids: dict[tuple[str, str], set[str]],
    pin_endpoint_details: dict[tuple[str, str], list[dict[str, Any]]],
    net_by_id: dict[str, dict[str, Any]],
    diagnostics: list[Diagnostic],
    parser_name: str,
) -> list[dict[str, Any]]:
    """Retain only parser-proven pins for multi-sheet symbol occurrences.

    A multi-sheet Altium symbol can expose the complete library pin table from
    every graphical part. Missing pins from one occurrence are therefore not
    evidence of disconnection. Include only compiled endpoint pins here; a
    query for any omitted pin becomes unknown instead of false unconnected.
    """

    component_id = str(component["id"])
    output: list[dict[str, Any]] = []
    pin_numbers = sorted(
        {
            pin
            for candidate_component_id, pin in pin_endpoint_details
            if candidate_component_id == component_id
        },
        key=_pin_sort_key,
    )
    for number in pin_numbers:
        net_ids = sorted(connected_net_ids[(component_id, number)])
        endpoints = sorted(
            pin_endpoint_details[(component_id, number)], key=lambda item: item["id"]
        )
        endpoint = endpoints[0]
        if len(net_ids) == 1:
            net = net_by_id[net_ids[0]]
            connection_state = "connected"
            net_id = net["id"]
            net_name = net["name"]
        else:
            connection_state = "unknown"
            net_id = None
            net_name = None
            diagnostics.append(
                Diagnostic(
                    "PIN_MULTI_NET",
                    "One symbol pin maps to multiple compiled nets.",
                    severity="warning",
                    path=component.get("source_file"),
                    details={
                        "designator": component.get("designator"),
                        "pin": number,
                        "net_ids": net_ids,
                    },
                )
            )
        output.append(
            {
                "number": number,
                "name": endpoint.get("pin_name"),
                "electrical_type": endpoint.get("pin_type"),
                "connection_point": endpoint.get("connection_point"),
                "connection_state": connection_state,
                "net_id": net_id,
                "net_name": net_name,
                "evidence": {
                    "source_file": component.get("source_file"),
                    "sheet": component.get("sheet"),
                    "designator": component.get("designator"),
                    "pin": number,
                    "parser": parser_name,
                },
            }
        )
    return output


def _index_component(
    component: dict[str, Any],
    by_sheet_designator: dict[tuple[str, str], list[str]],
    by_sheet_source_id: dict[tuple[str, str], list[str]],
    by_sheet_pin_point: dict[tuple[str, str, str, int, int, str], list[str]],
) -> None:
    sheet = _optional_text(component.get("sheet"))
    designator = _optional_text(component.get("designator"))
    source_unique_ids = [
        source_unique_id
        for source_unique_id in [
            _optional_text(component.get("source_unique_id")),
            *[
                _optional_text(value)
                for value in component.get("source_unique_ids") or []
            ],
        ]
        if source_unique_id
    ]
    component_id = str(component["id"])
    if sheet and designator:
        by_sheet_designator[(normalize_name(sheet), normalize_name(designator))].append(
            component_id
        )
    if sheet:
        for source_unique_id in sorted(set(source_unique_ids)):
            by_sheet_source_id[
                (normalize_name(sheet), normalize_name(source_unique_id))
            ].append(component_id)
    if not sheet or not designator:
        return
    for pin in component.get("_symbol_pins") or []:
        key = _pin_location_key(
            sheet,
            designator,
            _optional_text(pin.get("number")),
            pin.get("connection_point"),
        )
        if key:
            by_sheet_pin_point[key].append(component_id)


def _normalize_endpoint(
    raw_endpoint: dict[str, Any],
    *,
    net_id: str,
    endpoint_index: int,
    source_sheets: list[str],
    known_filenames: list[str],
    sheet_by_name: dict[str, dict[str, Any]],
    by_sheet_designator: dict[tuple[str, str], list[str]],
    by_sheet_source_id: dict[tuple[str, str], list[str]],
    by_sheet_pin_point: dict[tuple[str, str, str, int, int, str], list[str]],
) -> tuple[dict[str, Any], list[Diagnostic]]:
    diagnostics: list[Diagnostic] = []
    sheet_filename, sheet_resolution = _resolve_endpoint_sheet(
        raw_endpoint, source_sheets, known_filenames
    )
    role = _optional_text(raw_endpoint.get("role")) or "unknown"
    designator = _optional_text(raw_endpoint.get("designator"))
    component_id: str | None = None
    mapping_state = "not_applicable"
    if role == "pin":
        if not sheet_filename:
            mapping_state = "unresolved"
            diagnostics.append(
                Diagnostic(
                    "ENDPOINT_SHEET_UNRESOLVED",
                    "Compiled pin endpoint could not be assigned to a source sheet.",
                    severity="warning",
                    details={
                        "net_id": net_id,
                        "endpoint_id": raw_endpoint.get("endpoint_id"),
                        "designator": designator,
                    },
                )
            )
        else:
            sheet_key = normalize_name(sheet_filename)
            source_ids = [
                value
                for value in (
                    _optional_text(raw_endpoint.get("element_id")),
                    _optional_text(raw_endpoint.get("object_id")),
                )
                if value
            ]
            source_candidates = {
                candidate
                for source_id in source_ids
                for candidate in by_sheet_source_id.get(
                    (sheet_key, normalize_name(source_id)), []
                )
            }
            if len(source_candidates) == 1:
                component_id = next(iter(source_candidates))
                mapping_state = "mapped_by_source_id"
            elif len(source_candidates) > 1:
                mapping_state = "ambiguous"
                diagnostics.append(
                    _endpoint_mapping_diagnostic(
                        "ENDPOINT_COMPONENT_AMBIGUOUS",
                        "Compiled pin endpoint maps to more than one source component.",
                        net_id,
                        raw_endpoint,
                        sheet_filename,
                        sorted(source_candidates),
                    )
                )
            else:
                location_key = _pin_location_key(
                    sheet_filename,
                    designator,
                    _optional_text(raw_endpoint.get("pin")),
                    raw_endpoint.get("connection_point"),
                )
                point_candidates = (
                    by_sheet_pin_point.get(location_key, []) if location_key else []
                )
                if len(point_candidates) == 1:
                    component_id = point_candidates[0]
                    mapping_state = "mapped_by_pin_location"
                elif len(point_candidates) > 1:
                    mapping_state = "ambiguous"
                    diagnostics.append(
                        _endpoint_mapping_diagnostic(
                            "ENDPOINT_COMPONENT_AMBIGUOUS",
                            "Compiled pin endpoint maps to more than one source pin location.",
                            net_id,
                            raw_endpoint,
                            sheet_filename,
                            point_candidates,
                        )
                    )
                elif designator:
                    designator_candidates = by_sheet_designator.get(
                        (sheet_key, normalize_name(designator)), []
                    )
                    if len(designator_candidates) == 1:
                        component_id = designator_candidates[0]
                        mapping_state = "mapped_by_designator"
                    elif len(designator_candidates) > 1:
                        mapping_state = "ambiguous"
                        diagnostics.append(
                            _endpoint_mapping_diagnostic(
                                "ENDPOINT_COMPONENT_AMBIGUOUS",
                                "Compiled pin endpoint maps to more than one component with the same designator.",
                                net_id,
                                raw_endpoint,
                                sheet_filename,
                                designator_candidates,
                            )
                        )
                    else:
                        mapping_state = "unresolved"
                        diagnostics.append(
                            _endpoint_mapping_diagnostic(
                                "ENDPOINT_COMPONENT_UNRESOLVED",
                                "Compiled pin endpoint could not be matched to a source component.",
                                net_id,
                                raw_endpoint,
                                sheet_filename,
                                [],
                            )
                        )
                else:
                    mapping_state = "unresolved"
                    diagnostics.append(
                        _endpoint_mapping_diagnostic(
                            "ENDPOINT_COMPONENT_UNRESOLVED",
                            "Compiled pin endpoint does not contain a usable component identity.",
                            net_id,
                            raw_endpoint,
                            sheet_filename,
                            [],
                        )
                    )
    parser_endpoint_id = _optional_text(raw_endpoint.get("endpoint_id"))
    endpoint_id = parser_endpoint_id or f"{net_id}:endpoint:{endpoint_index}"
    return (
        {
            "id": endpoint_id,
            "parser_endpoint_id": parser_endpoint_id,
            "role": role,
            "name": _optional_text(raw_endpoint.get("name")),
            "element_id": _optional_text(raw_endpoint.get("element_id")),
            "object_id": _optional_text(raw_endpoint.get("object_id")),
            "component_id": component_id,
            "component_mapping_state": mapping_state,
            "designator": designator,
            "pin": _optional_text(raw_endpoint.get("pin")),
            "pin_name": _optional_text(raw_endpoint.get("pin_name")),
            "pin_type": _optional_text(raw_endpoint.get("pin_type")),
            "sheet_resolution": sheet_resolution,
            "sheet_id": sheet_by_name.get(normalize_name(sheet_filename), {}).get("id")
            if sheet_filename
            else None,
            "sheet": sheet_filename,
            "source_file": sheet_by_name.get(normalize_name(sheet_filename), {}).get(
                "relative_path"
            )
            if sheet_filename
            else None,
            "connection_point": raw_endpoint.get("connection_point"),
        },
        diagnostics,
    )


def _endpoint_mapping_diagnostic(
    code: str,
    message: str,
    net_id: str,
    raw_endpoint: dict[str, Any],
    sheet_filename: str,
    candidates: list[str],
) -> Diagnostic:
    return Diagnostic(
        code,
        message,
        severity="warning",
        path=sheet_filename,
        details={
            "net_id": net_id,
            "endpoint_id": raw_endpoint.get("endpoint_id"),
            "designator": raw_endpoint.get("designator"),
            "pin": raw_endpoint.get("pin"),
            "candidates": candidates,
        },
    )


def _pin_location_key(
    sheet: str | None,
    designator: str | None,
    pin: str | None,
    point: object | None,
) -> tuple[str, str, str, int, int, str] | None:
    if not sheet or not designator or not pin or not isinstance(point, dict):
        return None
    try:
        x = int(point["x"])
        y = int(point["y"])
    except (KeyError, TypeError, ValueError):
        return None
    return (
        normalize_name(sheet),
        normalize_name(designator),
        str(pin),
        x,
        y,
        str(point.get("units") or "altium_coord"),
    )


def _resolve_source_sheets(
    raw_values: list[object], known_filenames: list[str]
) -> list[str]:
    resolved = {
        value
        for raw_value in raw_values
        if (value := _resolve_sheet_text(str(raw_value), known_filenames))
    }
    return sorted(resolved, key=normalize_name)


def _resolve_endpoint_sheet(
    endpoint: dict[str, Any],
    source_sheets: list[str],
    known_filenames: list[str],
) -> tuple[str | None, str]:
    explicit = str(endpoint.get("source_sheet") or "")
    resolved = _resolve_sheet_text(explicit, known_filenames)
    if resolved:
        return resolved, "parser_source_sheet"
    resolved = _resolve_sheet_text(
        str(endpoint.get("endpoint_id") or ""), known_filenames
    )
    if resolved:
        return resolved, "parser_endpoint_id"
    if len(source_sheets) == 1:
        return source_sheets[0], "single_net_source_sheet"
    return None, "unresolved"


def _resolve_sheet_text(text: str, known_filenames: list[str]) -> str | None:
    normalized = text.casefold()
    for filename in sorted(known_filenames, key=len, reverse=True):
        if filename.casefold() in normalized:
            return filename
    return None


def _component_sheet(component: dict[str, Any]) -> str:
    hierarchy = component.get("hierarchy") or {}
    value = hierarchy.get("sheet")
    if value:
        return Path(str(value)).name
    physical_sheet = str(component.get("physical_sheet_id") or "")
    return _search_sheet(physical_sheet) or ""


def _search_sheet(value: str) -> str | None:
    import re

    match = re.search(r"([^:]+\.SchDoc)", value, re.IGNORECASE)
    return match.group(1) if match else None


def _check_component_endpoint_coverage(
    components: list[dict[str, Any]],
    nets: list[dict[str, Any]],
    component_by_id: dict[str, dict[str, Any]],
    diagnostics: list[Diagnostic],
) -> None:
    known_symbol_pins = {
        (component["id"], pin["number"])
        for component in components
        for pin in component["pins"]
    }
    for net in nets:
        for endpoint in net["endpoints"]:
            if endpoint["role"] != "pin" or not endpoint.get("component_id"):
                continue
            key = (endpoint["component_id"], str(endpoint.get("pin") or ""))
            if key not in known_symbol_pins:
                component = component_by_id.get(endpoint["component_id"], {})
                diagnostics.append(
                    Diagnostic(
                        "NETLIST_PIN_NOT_ON_SYMBOL",
                        "Compiled netlist endpoint is not present in the matched symbol pin list.",
                        severity="warning",
                        path=component.get("source_file"),
                        details={
                            "net_id": net["id"],
                            "designator": endpoint.get("designator"),
                            "pin": endpoint.get("pin"),
                        },
                    )
                )


def _optional_text(value: object | None) -> str | None:
    text = str(value or "").strip()
    return text or None


def _pin_sort_key(value: str) -> tuple[int, int | str, str]:
    try:
        return (0, int(value), value)
    except ValueError:
        return (1, value.casefold(), value)
