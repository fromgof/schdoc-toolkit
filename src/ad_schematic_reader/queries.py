"""Strict snapshot queries used by the JSON runtime."""

from __future__ import annotations

from typing import Any

from ad_schematic_reader.diagnostics import Diagnostic
from ad_schematic_reader.util import normalize_name


def summary(snapshot: dict[str, Any]) -> tuple[str, dict[str, Any], list[Diagnostic]]:
    return (
        snapshot["status"],
        {
            "snapshot_id": snapshot["snapshot_id"],
            "input": snapshot["input"],
            "backend": snapshot["backend"],
            "verification": snapshot["verification"],
            "counts": snapshot["counts"],
            "sheets": snapshot["sheets"],
        },
        [],
    )


def list_components(
    snapshot: dict[str, Any],
    *,
    designator: str | None = None,
    sheet: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[str, dict[str, Any], list[Diagnostic]]:
    matches = [
        item
        for item in snapshot["components"]
        if _matches_component(item, designator=designator, sheet=sheet)
    ]
    return (
        _query_status(snapshot),
        {
            "count": len(matches),
            "offset": offset,
            "limit": limit,
            "components": [
                _component_brief(item) for item in matches[offset : offset + limit]
            ],
        },
        [],
    )


def get_component(
    snapshot: dict[str, Any], *, designator: str, sheet: str | None = None
) -> tuple[str, dict[str, Any], list[Diagnostic]]:
    matches = [
        item
        for item in snapshot["components"]
        if _matches_component(item, designator=designator, sheet=sheet)
    ]
    if not matches:
        return (
            _query_status(snapshot),
            {
                "state": "not_in_source",
                "designator": designator,
                "sheet": sheet,
                "component": None,
            },
            [],
        )
    if len(matches) > 1:
        return (
            "partial",
            {
                "state": "unknown",
                "designator": designator,
                "sheet": sheet,
                "candidates": [_component_brief(item) for item in matches],
            },
            [
                Diagnostic(
                    "AMBIGUOUS_COMPONENT",
                    "More than one component matches this designator. Supply --sheet.",
                    severity="warning",
                    details={
                        "designator": designator,
                        "candidate_count": len(matches),
                    },
                )
            ],
        )
    return (_query_status(snapshot), {"state": "found", "component": matches[0]}, [])


def list_nets(
    snapshot: dict[str, Any],
    *,
    contains: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> tuple[str, dict[str, Any], list[Diagnostic]]:
    needle = normalize_name(contains)
    matches = [
        item
        for item in snapshot["nets"]
        if not needle or needle in normalize_name(item.get("name"))
    ]
    return (
        _query_status(snapshot),
        {
            "count": len(matches),
            "offset": offset,
            "limit": limit,
            "nets": [
                {
                    "id": item["id"],
                    "name": item["name"],
                    "aliases": item["aliases"],
                    "auto_named": item["auto_named"],
                    "source_sheets": item["source_sheets"],
                    "endpoint_count": item["endpoint_count"],
                }
                for item in matches[offset : offset + limit]
            ],
        },
        [],
    )


def get_net(
    snapshot: dict[str, Any],
    *,
    name: str | None = None,
    net_id: str | None = None,
) -> tuple[str, dict[str, Any], list[Diagnostic]]:
    if net_id:
        matches = [item for item in snapshot["nets"] if item["id"] == net_id]
    elif name:
        matches = [
            item
            for item in snapshot["nets"]
            if normalize_name(item.get("name")) == normalize_name(name)
        ]
    else:
        return (
            "fail",
            {},
            [
                Diagnostic(
                    "NET_QUERY_MISSING_SELECTOR",
                    "Provide either net_id or name.",
                )
            ],
        )
    if not matches:
        return (
            _query_status(snapshot),
            {"state": "not_in_source", "name": name, "net_id": net_id, "net": None},
            [],
        )
    if len(matches) > 1:
        return (
            "partial",
            {
                "state": "unknown",
                "name": name,
                "candidates": [
                    {
                        "id": item["id"],
                        "name": item["name"],
                        "source_sheets": item["source_sheets"],
                    }
                    for item in matches
                ],
            },
            [
                Diagnostic(
                    "AMBIGUOUS_NET_NAME",
                    "More than one compiled net has this display name. Query by net_id.",
                    severity="warning",
                    details={"name": name, "candidate_count": len(matches)},
                )
            ],
        )
    return (_query_status(snapshot), {"state": "found", "net": matches[0]}, [])


def connection_query(
    snapshot: dict[str, Any],
    *,
    designator: str,
    pin: str,
    sheet: str | None = None,
    other_designator: str | None = None,
    other_pin: str | None = None,
    other_sheet: str | None = None,
) -> tuple[str, dict[str, Any], list[Diagnostic]]:
    status, primary, diagnostics = _resolve_pin(
        snapshot, designator=designator, pin=pin, sheet=sheet
    )
    payload: dict[str, Any] = {"primary": primary, "confirmed": False}
    if primary["state"] == "connected":
        net = _net_by_id(snapshot, primary["pin"]["net_id"])
        payload["network"] = {
            "id": net["id"],
            "name": net["name"],
            "source_sheets": net["source_sheets"],
        }
        payload["connected_to"] = [
            endpoint
            for endpoint in net["endpoints"]
            if not (
                endpoint.get("component_id") == primary["component"]["id"]
                and str(endpoint.get("pin") or "") == str(pin)
            )
        ]
    if other_designator is None and other_pin is None:
        payload["confirmed"] = (
            snapshot["status"] == "pass"
            and primary["state"] in {"connected", "unconnected"}
        )
        return (status, payload, diagnostics)
    if not other_designator or other_pin is None:
        return (
            "fail",
            payload,
            diagnostics
            + [
                Diagnostic(
                    "CONNECTION_QUERY_INCOMPLETE",
                    "other_designator and other_pin must be supplied together.",
                )
            ],
        )
    other_status, other, other_diagnostics = _resolve_pin(
        snapshot,
        designator=other_designator,
        pin=other_pin,
        sheet=other_sheet,
    )
    payload["other"] = other
    diagnostics += other_diagnostics
    if snapshot["status"] != "pass":
        payload["relation"] = "unknown"
    elif primary["state"] == "connected" and other["state"] == "connected":
        payload["relation"] = (
            "connected"
            if primary["pin"]["net_id"] == other["pin"]["net_id"]
            else "not_connected"
        )
    elif primary["state"] in {"unknown", "not_in_source"} or other["state"] in {
        "unknown",
        "not_in_source",
    }:
        payload["relation"] = "unknown"
    else:
        payload["relation"] = "not_connected"
    payload["confirmed"] = payload.get("relation") in {
        "connected",
        "not_connected",
    }
    return (_merge_status(status, other_status), payload, diagnostics)


def _resolve_pin(
    snapshot: dict[str, Any], *, designator: str, pin: str, sheet: str | None
) -> tuple[str, dict[str, Any], list[Diagnostic]]:
    component_status, component_payload, diagnostics = get_component(
        snapshot, designator=designator, sheet=sheet
    )
    if component_payload.get("state") != "found":
        return (
            component_status,
            {
                "state": component_payload.get("state", "unknown"),
                "designator": designator,
                "pin_number": str(pin),
                "sheet": sheet,
            },
            diagnostics,
        )
    component = component_payload["component"]
    matches = [item for item in component["pins"] if str(item["number"]) == str(pin)]
    if matches:
        pin_row = matches[0]
        return (
            component_status,
            {
                "state": pin_row["connection_state"],
                "component": _component_brief(component),
                "pin": pin_row,
            },
            diagnostics,
        )
    if component.get("pin_inventory_state") != "complete":
        return (
            "partial",
            {
                "state": "unknown",
                "component": _component_brief(component),
                "pin_number": str(pin),
            },
            diagnostics
            + [
                Diagnostic(
                    "PIN_INVENTORY_UNAVAILABLE",
                    "The component symbol pins could not be fully read, so this pin cannot be verified.",
                    severity="warning",
                    path=component.get("source_file"),
                    details={"designator": component.get("designator"), "pin": str(pin)},
                )
            ],
        )
    return (
        component_status,
        {
            "state": "not_in_source",
            "component": _component_brief(component),
            "pin_number": str(pin),
        },
        diagnostics,
    )


def _matches_component(
    component: dict[str, Any], *, designator: str | None, sheet: str | None
) -> bool:
    if designator and normalize_name(component.get("designator")) != normalize_name(
        designator
    ):
        return False
    if sheet:
        sheet_value = component.get("sheet") or ""
        source_file = component.get("source_file") or ""
        if normalize_name(sheet) not in {
            normalize_name(sheet_value),
            normalize_name(source_file),
        }:
            return False
    return True


def _component_brief(component: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": component["id"],
        "designator": component["designator"],
        "value": component["value"],
        "footprint": component["footprint"],
        "library_ref": component["library_ref"],
        "sheet": component["sheet"],
        "source_file": component["source_file"],
        "pin_count": len(component["pins"]),
        "pin_inventory_state": component.get("pin_inventory_state", "unknown"),
    }


def _net_by_id(snapshot: dict[str, Any], net_id: str) -> dict[str, Any]:
    for net in snapshot["nets"]:
        if net["id"] == net_id:
            return net
    raise KeyError(net_id)


def _query_status(snapshot: dict[str, Any]) -> str:
    return "pass" if snapshot["status"] == "pass" else "partial"


def _merge_status(first: str, second: str) -> str:
    if "fail" in {first, second}:
        return "fail"
    if "partial" in {first, second}:
        return "partial"
    return "pass"
