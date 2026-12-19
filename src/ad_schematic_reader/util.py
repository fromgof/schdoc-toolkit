"""Deterministic serialization, file hashing, and path helpers."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_json(value: Any, *, pretty: bool = False) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        indent=2 if pretty else None,
        separators=None if pretty else (",", ":"),
        sort_keys=True,
        default=str,
    )


def canonical_digest(value: Any) -> str:
    return sha256_bytes(canonical_json(value).encode("utf-8"))


def relative_path(path: Path, root: Path) -> str:
    try:
        return path.resolve().relative_to(root.resolve()).as_posix()
    except ValueError:
        return path.resolve().as_posix()


def normalize_name(value: object | None) -> str:
    return str(value or "").strip().casefold()


def point_to_dict(value: object | None) -> dict[str, int | str] | None:
    if value is None:
        return None
    if isinstance(value, dict):
        return {
            "x": int(value.get("x", 0)),
            "y": int(value.get("y", 0)),
            "units": str(value.get("units", "altium_coord")),
        }
    if isinstance(value, (tuple, list)) and len(value) >= 2:
        return {"x": int(value[0]), "y": int(value[1]), "units": "altium_coord"}
    return None
