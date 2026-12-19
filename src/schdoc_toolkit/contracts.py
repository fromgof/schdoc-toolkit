"""Validate explicit pin-level expectations against verified reader snapshots.

This module checks only the supplied contract and snapshot evidence. It does
not compile an Altium project or prove electrical correctness.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ad_schematic_reader.snapshot import load_snapshot, verify_snapshot

SCHEMA = "schdoc-toolkit/connection-contract/v1"
REPORT_SCHEMA = "schdoc-toolkit/connection-validation/v1"


def _ref(value: dict[str, Any]) -> tuple[str, str, str]:
    return str(value["sheet"]), str(value["designator"]), str(value["pin"])


def _read_json(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a JSON object: {path}")
    return value


def _pin_index(snapshot: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
    result = {}
    for component in snapshot.get("components", []):
        designator = str(component.get("designator", ""))
        for pin in component.get("pins", []):
            key = designator, str(pin.get("number", ""))
            if key in result:
                raise ValueError(f"Duplicate pin {key[0]}.{key[1]} in one snapshot")
            result[key] = pin
    return result


def validate_contract(
    contract_path: str | Path,
    snapshot_overrides: dict[str, str | Path] | None = None,
    *,
    verify_sources: bool = True,
) -> dict[str, Any]:
    """Return a detailed report; ``status`` is fail for any unmet expectation."""
    contract_path = Path(contract_path).expanduser().resolve()
    contract = _read_json(contract_path)
    if contract.get("schema") != SCHEMA:
        raise ValueError(f"Contract schema must be {SCHEMA}")
    configured = contract.get("snapshots", {})
    if not isinstance(configured, dict):
        raise ValueError("snapshots must be an object mapping names to snapshot directories")
    locations = {
        str(name): (contract_path.parent / str(path)).resolve()
        for name, path in configured.items()
    }
    locations.update({name: Path(path).expanduser().resolve()
                      for name, path in (snapshot_overrides or {}).items()})
    checks: list[dict[str, Any]] = []

    def check(name: str, passed: bool, detail: Any) -> None:
        checks.append({"name": name, "pass": bool(passed), "detail": detail})

    snapshots: dict[str, dict[str, Any]] = {}
    for name in sorted(locations):
        try:
            snapshot = load_snapshot(locations[name])
            snapshots[name] = snapshot
            check(f"snapshot_integrity:{name}", snapshot.get("status") == "pass"
                  and snapshot.get("verification", {}).get("state") == "pass",
                  {"status": snapshot.get("status"),
                   "verification": snapshot.get("verification", {}).get("state")})
            if verify_sources:
                freshness = verify_snapshot(locations[name])
                check(f"source_freshness:{name}", freshness.get("state") == "current", freshness)
        except Exception as exc:
            check(f"snapshot_load:{name}", False, f"{type(exc).__name__}: {exc}")

    indices = {name: _pin_index(snapshot) for name, snapshot in snapshots.items()}
    resolved: dict[str, list[dict[str, Any]]] = {}
    connections = contract.get("connections", [])
    if not isinstance(connections, list):
        raise ValueError("connections must be an array")
    for number, expected in enumerate(connections, 1):
        net = expected.get("net")
        refs = expected.get("pins", [])
        label = expected.get("name") or f"connection_{number}:{net}"
        valid_shape = isinstance(net, str) and bool(net) and isinstance(refs, list) and len(refs) >= 2
        if not valid_shape:
            check(label, False, "Each connection needs a non-empty net and at least two pins")
            continue
        group: list[dict[str, Any]] = []
        for value in refs:
            try:
                sheet, designator, pin_number = _ref(value)
            except (KeyError, TypeError) as exc:
                group.append({"ref": value, "pass": False, "error": f"Invalid pin reference: {exc}"})
                continue
            pin = indices.get(sheet, {}).get((designator, pin_number))
            if pin is None:
                group.append({"sheet": sheet, "designator": designator, "pin": pin_number,
                              "pass": False, "error": "Pin not found or snapshot unavailable"})
                continue
            actual = pin.get("net_name")
            state = pin.get("connection_state")
            group.append({"sheet": sheet, "designator": designator, "pin": pin_number,
                          "expected_net": net, "actual_net": actual,
                          "net_id": pin.get("net_id"), "connection_state": state,
                          "pass": actual == net and state == "connected"})
        # Same-name nets on one sheet must also have the same reader net identity.
        by_sheet: dict[str, set[Any]] = {}
        for item in group:
            if "sheet" in item and "net_id" in item:
                by_sheet.setdefault(item["sheet"], set()).add(item.get("net_id"))
        identity_ok = all(len(ids) == 1 and None not in ids for ids in by_sheet.values())
        passed = all(item.get("pass") for item in group) and identity_ok
        resolved[label] = group
        check(label, passed, {"pins": len(group), "same_sheet_net_identity": identity_ok})

    expected_values = contract.get("expected_values", [])
    if not isinstance(expected_values, list):
        raise ValueError("expected_values must be an array")
    for expected in expected_values:
        sheet, designator = str(expected.get("sheet")), str(expected.get("designator"))
        matches = [c for c in snapshots.get(sheet, {}).get("components", [])
                   if str(c.get("designator")) == designator]
        actual = matches[0].get("value") if len(matches) == 1 else None
        check(f"value:{sheet}:{designator}", len(matches) == 1 and actual == expected.get("value"),
              {"expected": expected.get("value"), "actual": actual, "matches": len(matches)})

    if contract.get("fail_on_unconnected", False):
        allowed = {_ref(item) for item in contract.get("allowed_unconnected", [])}
        for sheet, snapshot in snapshots.items():
            unexpected = []
            for component in snapshot.get("components", []):
                for pin in component.get("pins", []):
                    ref = sheet, str(component.get("designator")), str(pin.get("number"))
                    if pin.get("connection_state") != "connected" and ref not in allowed:
                        unexpected.append({"sheet": ref[0], "designator": ref[1], "pin": ref[2],
                                           "state": pin.get("connection_state")})
            check(f"unconnected_policy:{sheet}", not unexpected, unexpected)

    passed = all(item["pass"] for item in checks)
    return {
        "schema": REPORT_SCHEMA,
        "status": "pass" if passed else "fail",
        "contract": str(contract_path),
        "checks": checks,
        "connections": resolved,
        "summary": {"passed": sum(item["pass"] for item in checks), "total": len(checks)},
        "limitations": [
            "Only the supplied contract and snapshot evidence are evaluated.",
            "Source freshness and snapshot integrity do not replace Altium project compilation or ERC.",
            "Matching names alone are not accepted as proof of same-sheet connectivity.",
            "No component rating, datasheet, circuit-function, thermal, safety or hardware conclusion is implied.",
        ],
    }
