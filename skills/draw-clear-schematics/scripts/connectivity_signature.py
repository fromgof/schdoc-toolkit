#!/usr/bin/env python3
"""Validate and compare stable signatures for connectivity-v1 JSON files."""

import argparse
import hashlib
import json
from pathlib import Path
import sys

SCHEMA = "draw-clear-schematics/connectivity-v1"
TOP_LEVEL = {"schema", "ports", "connections"}
PORT_FIELDS = ("name", "direction", "net")
CONNECTION_FIELDS = ("instance", "pin", "net")


class ContractError(ValueError):
    """Raised when a connectivity contract is invalid."""


def _string_fields(entry, fields, location):
    if not isinstance(entry, dict):
        raise ContractError(f"{location} must be an object")
    keys = set(entry)
    required = set(fields)
    if keys != required:
        missing = sorted(required - keys)
        extra = sorted(keys - required)
        raise ContractError(f"{location} fields mismatch; missing={missing}, extra={extra}")
    result = {}
    for field in fields:
        value = entry[field]
        if not isinstance(value, str) or not value.strip():
            raise ContractError(f"{location}.{field} must be a non-empty string")
        result[field] = value.strip()
    return result


def validate_contract(data):
    """Return canonical data containing only validated connectivity semantics."""
    if not isinstance(data, dict) or set(data) != TOP_LEVEL:
        keys = set(data) if isinstance(data, dict) else set()
        raise ContractError(
            f"top-level fields must be {sorted(TOP_LEVEL)}; "
            f"missing={sorted(TOP_LEVEL - keys)}, extra={sorted(keys - TOP_LEVEL)}"
        )
    if data["schema"] != SCHEMA:
        raise ContractError(f"schema must be {SCHEMA!r}")
    for field in ("ports", "connections"):
        if not isinstance(data[field], list):
            raise ContractError(f"{field} must be an array")

    ports = [
        _string_fields(item, PORT_FIELDS, f"ports[{index}]")
        for index, item in enumerate(data["ports"])
    ]
    connections = [
        _string_fields(item, CONNECTION_FIELDS, f"connections[{index}]")
        for index, item in enumerate(data["connections"])
    ]

    port_names = set()
    connection_pins = set()
    for port in ports:
        if port["name"] in port_names:
            raise ContractError(f"duplicate port name: {port['name']!r}")
        port_names.add(port["name"])
    for connection in connections:
        key = (connection["instance"], connection["pin"])
        if key in connection_pins:
            raise ContractError(f"duplicate instance/pin: {key[0]}.{key[1]}")
        connection_pins.add(key)

    ports.sort(key=lambda item: tuple(item[field] for field in PORT_FIELDS))
    connections.sort(key=lambda item: tuple(item[field] for field in CONNECTION_FIELDS))
    return {"schema": SCHEMA, "ports": ports, "connections": connections}


def canonical_bytes(data):
    canonical = validate_contract(data)
    return json.dumps(
        canonical, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")


def signature(data):
    return hashlib.sha256(canonical_bytes(data)).hexdigest()


def load_contract(path):
    with Path(path).open("r", encoding="utf-8") as handle:
        return json.load(handle)


def report(path):
    data = load_contract(path)
    canonical = validate_contract(data)
    return {
        "file": str(path),
        "sha256": signature(data),
        "ports": len(canonical["ports"]),
        "connections": len(canonical["connections"]),
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("contract", help="baseline or standalone JSON contract")
    parser.add_argument("--compare", metavar="AFTER_JSON", help="revised JSON contract")
    args = parser.parse_args(argv)
    try:
        before = report(args.contract)
        if not args.compare:
            result = before
        else:
            after = report(args.compare)
            result = {
                "equal": before["sha256"] == after["sha256"],
                "before": before,
                "after": after,
            }
    except (OSError, json.JSONDecodeError, ContractError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.compare and not result["equal"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
