"""Deterministic BOM, annotation, connectivity-issue, and review reports."""

from __future__ import annotations

import re
from collections import defaultdict
from typing import Any

from ad_schematic_reader.diagnostics import Diagnostic
from ad_schematic_reader.util import normalize_name

_REPORT_SCHEMA = "ad-schematic-reader/report/v1"
_POWER_CHECKLIST = (
    ("connectivity", "Review unconnected pins and single-pin networks"),
    ("switching", "Verify blocking direction and back-to-back switch requirements"),
    ("gate_drive", "Verify driver input, output, clamp, and gate-resistor paths"),
    ("bom_consistency", "Review designators, values, symbol references, and footprints"),
    ("derating", "Verify voltage, current, thermal, and TVS derating from datasheets"),
    ("simulation", "Run reviewed ngspice decks for defined operating conditions and evaluate their results"),
)


def build_report(
    snapshot: dict[str, Any],
) -> tuple[str, dict[str, Any], list[Diagnostic]]:
    """Build a report without upgrading review findings into circuit conclusions."""

    bom, diagnostics = _build_bom(snapshot.get("components") or [])
    annotations = _annotation_report(snapshot)
    issues = _connectivity_issues(snapshot)
    annotation_complete = annotations["state"] == "complete"
    status = (
        "pass"
        if snapshot["status"] == "pass" and bom["complete"] and annotation_complete
        else "partial"
    )
    for item in snapshot.get("diagnostics") or []:
        if str(item.get("code") or "").startswith("ANNOTATION_"):
            diagnostics.append(
                Diagnostic(
                    str(item["code"]),
                    str(item.get("message") or "Annotation extraction is incomplete."),
                    severity=str(item.get("severity") or "warning"),
                    path=item.get("path"),
                    details=item.get("details") or {},
                )
            )
    data = {
        "report_schema": _REPORT_SCHEMA,
        "snapshot_id": snapshot["snapshot_id"],
        "verification": snapshot["verification"],
        "bom": bom,
        "annotations": annotations,
        "connectivity_issues": issues,
        "power_review": {
            "checklist_id": "power-review/v1",
            "reference": "references/power-review.md",
            "simulation_reference": "references/ngspice-review.md",
            "status": "not_evaluated",
            "items": [
                {"id": item_id, "title": title, "status": "not_evaluated"}
                for item_id, title in _POWER_CHECKLIST
            ],
            "note": "Checklist items require circuit requirements and datasheets; the runtime does not infer electrical correctness.",
        },
    }
    return status, data, diagnostics


def _build_bom(components: list[dict[str, Any]]) -> tuple[dict[str, Any], list[Diagnostic]]:
    by_designator: dict[str, list[dict[str, Any]]] = defaultdict(list)
    unresolved: list[dict[str, Any]] = []
    for component in components:
        designator = _designator(component)
        if not designator:
            unresolved.append(
                {
                    "reason": "missing_designator",
                    "component_id": component.get("id"),
                    "sheet": component.get("sheet"),
                    "source_file": component.get("source_file"),
                }
            )
            continue
        by_designator[normalize_name(designator)].append(component)

    logical_components: list[dict[str, Any]] = []
    conflict_designators: list[str] = []
    for designator_key, occurrences in sorted(by_designator.items()):
        identities = {_bom_identity(item) for item in occurrences}
        if len(identities) != 1:
            conflict_designators.append(_designator(occurrences[0]) or designator_key)
            unresolved.append(
                {
                    "reason": "conflicting_designator",
                    "designator": _designator(occurrences[0]),
                    "occurrences": [_occurrence(item) for item in occurrences],
                }
            )
            continue
        representative = occurrences[0]
        designator = _designator(representative)
        logical_components.append(
            {
                "designator": designator,
                "identity": next(iter(identities)),
                "value": representative.get("value"),
                "library_ref": representative.get("library_ref"),
                "footprint": representative.get("footprint"),
                "component_ids": sorted(str(item.get("id") or "") for item in occurrences),
                "sheets": sorted({str(item.get("sheet")) for item in occurrences if item.get("sheet")}),
                "source_files": sorted(
                    {str(item.get("source_file")) for item in occurrences if item.get("source_file")}
                ),
                "review_flags": ["UNANNOTATED_DESIGNATOR"] if designator and "?" in designator else [],
            }
        )

    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for component in logical_components:
        grouped[component["identity"]].append(component)
    groups: list[dict[str, Any]] = []
    for members in grouped.values():
        members.sort(key=lambda item: _designator_sort_key(item["designator"] or ""))
        first = members[0]
        groups.append(
            {
                "quantity": len(members),
                "designators": [item["designator"] for item in members],
                "value": first["value"],
                "library_ref": first["library_ref"],
                "footprint": first["footprint"],
                "component_ids": sorted({cid for item in members for cid in item["component_ids"]}),
                "sheets": sorted({sheet for item in members for sheet in item["sheets"]}),
                "source_files": sorted(
                    {path for item in members for path in item["source_files"]}
                ),
                "review_flags": sorted(
                    {flag for item in members for flag in item["review_flags"]}
                ),
            }
        )
    groups.sort(
        key=lambda item: (
            normalize_name(item["library_ref"]),
            normalize_name(item["value"]),
            normalize_name(item["footprint"]),
            [_designator_sort_key(value or "") for value in item["designators"]],
        )
    )
    for item_number, group in enumerate(groups, start=1):
        group["item"] = item_number

    diagnostics: list[Diagnostic] = []
    missing_count = sum(1 for item in unresolved if item["reason"] == "missing_designator")
    if missing_count:
        diagnostics.append(
            Diagnostic(
                "BOM_DESIGNATOR_MISSING",
                "Some components have no designator and are excluded from BOM quantities.",
                severity="warning",
                details={"count": missing_count},
            )
        )
    if conflict_designators:
        diagnostics.append(
            Diagnostic(
                "BOM_DESIGNATOR_CONFLICT",
                "Conflicting components share a designator and are excluded from BOM quantities.",
                severity="warning",
                details={"designators": sorted(conflict_designators, key=normalize_name)},
            )
        )
    return (
        {
            "complete": not unresolved,
            "component_occurrence_count": len(components),
            "logical_component_count": len(logical_components),
            "group_count": len(groups),
            "groups": groups,
            "unresolved_components": unresolved,
        },
        diagnostics,
    )


def _annotation_report(snapshot: dict[str, Any]) -> dict[str, Any]:
    items = []
    replacement_count = 0
    for item in snapshot.get("annotations") or []:
        if item.get("decode_state") == "replacement":
            replacement_count += 1
        items.append(
            {
                "id": item.get("id"),
                "sheet": item.get("sheet"),
                "source_file": item.get("source_file"),
                "text": item.get("text"),
                "location": item.get("location"),
                "decode_state": item.get("decode_state", "unknown"),
            }
        )
    items.sort(key=lambda item: (normalize_name(item["sheet"]), str(item["id"])))
    sheets = [
        {
            "sheet": sheet.get("filename"),
            "source_file": sheet.get("relative_path"),
            "state": sheet.get("annotation_state", "unknown"),
        }
        for sheet in snapshot.get("sheets") or []
    ]
    complete = bool(sheets) and all(item["state"] == "complete" for item in sheets)
    if replacement_count:
        complete = False
    return {
        "state": "complete" if complete else "partial",
        "count": len(items),
        "sheets": sheets,
        "items": items,
    }


def _connectivity_issues(snapshot: dict[str, Any]) -> dict[str, Any]:
    unconnected: list[dict[str, Any]] = []
    unknown_count = 0
    for component in snapshot.get("components") or []:
        for pin in component.get("pins") or []:
            state = pin.get("connection_state")
            if state == "unknown":
                unknown_count += 1
            if state != "unconnected":
                continue
            unconnected.append(
                {
                    "designator": component.get("designator"),
                    "pin": pin.get("number"),
                    "pin_name": pin.get("name"),
                    "sheet": component.get("sheet"),
                    "source_file": component.get("source_file"),
                    "component_id": component.get("id"),
                    "evidence": pin.get("evidence"),
                }
            )
    unconnected.sort(
        key=lambda item: (
            _designator_sort_key(item["designator"] or ""),
            _designator_sort_key(str(item["pin"] or "")),
            normalize_name(item["sheet"]),
        )
    )

    single_pin_networks: list[dict[str, Any]] = []
    for net in snapshot.get("nets") or []:
        pin_endpoints = [
            endpoint for endpoint in net.get("endpoints") or [] if endpoint.get("role") == "pin"
        ]
        if len(pin_endpoints) != 1:
            continue
        endpoint = pin_endpoints[0]
        single_pin_networks.append(
            {
                "net_id": net.get("id"),
                "net_name": net.get("name"),
                "auto_named": net.get("auto_named"),
                "source_sheets": net.get("source_sheets") or [],
                "designator": endpoint.get("designator"),
                "pin": endpoint.get("pin"),
                "pin_name": endpoint.get("pin_name"),
                "sheet": endpoint.get("sheet"),
                "source_file": endpoint.get("source_file"),
                "component_id": endpoint.get("component_id"),
                "other_endpoint_count": len(net.get("endpoints") or []) - 1,
                "review_state": "possible_stub",
            }
        )
    single_pin_networks.sort(key=lambda item: str(item["net_id"]))
    confirmed = snapshot["status"] == "pass" and bool(
        (snapshot.get("verification") or {}).get("confirmed")
    )
    return {
        "confirmation": "confirmed" if confirmed else "not_confirmed",
        "note": "Single-pin networks are review candidates, not proven drawing errors; ports and intentional off-sheet connections may be valid.",
        "counts": {
            "unconnected_pins": len(unconnected),
            "unknown_pins": unknown_count,
            "single_pin_networks": len(single_pin_networks),
        },
        "unconnected_pins": unconnected,
        "single_pin_networks": single_pin_networks,
    }


def _designator(component: dict[str, Any]) -> str | None:
    value = (
        component.get("physical_designator")
        or component.get("logical_designator")
        or component.get("designator")
    )
    text = str(value or "").strip()
    return text or None


def _bom_identity(component: dict[str, Any]) -> tuple[str, str, str]:
    return (
        normalize_name(component.get("value")),
        normalize_name(component.get("library_ref")),
        normalize_name(component.get("footprint")),
    )


def _occurrence(component: dict[str, Any]) -> dict[str, Any]:
    return {
        "component_id": component.get("id"),
        "designator": _designator(component),
        "value": component.get("value"),
        "library_ref": component.get("library_ref"),
        "footprint": component.get("footprint"),
        "sheet": component.get("sheet"),
        "source_file": component.get("source_file"),
    }


def _designator_sort_key(value: str) -> tuple[Any, ...]:
    return tuple(int(part) if part.isdigit() else part.casefold() for part in re.split(r"(\d+)", value))
