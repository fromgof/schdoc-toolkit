"""Persistent deterministic snapshots and source freshness verification."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ad_schematic_reader.diagnostics import Diagnostic, ReaderError
from ad_schematic_reader.util import canonical_digest, canonical_json, sha256_file

MANIFEST_FILENAME = "manifest.json"
SNAPSHOT_FILENAME = "snapshot.json"
MANIFEST_SCHEMA = "ad-schematic-reader/manifest/v1"
SNAPSHOT_SCHEMA = "ad-schematic-reader/snapshot/v2"


def write_snapshot(snapshot: dict[str, Any], output_dir: Path) -> dict[str, Any]:
    """Write snapshot and manifest atomically to an explicit output directory."""

    destination = output_dir.expanduser().resolve()
    if destination.exists() and not destination.is_dir():
        raise ReaderError(
            Diagnostic(
                "OUTPUT_PATH_INVALID",
                "Snapshot output path exists but is not a directory.",
                path=str(destination),
            )
        )
    try:
        destination.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ReaderError(
            Diagnostic(
                "OUTPUT_PATH_INVALID",
                f"Unable to create snapshot output directory: {exc}",
                path=str(destination),
            )
        ) from exc
    snapshot_text = canonical_json(snapshot, pretty=True) + "\n"
    snapshot_sha256 = canonical_digest(snapshot)
    manifest = {
        "schema": MANIFEST_SCHEMA,
        "snapshot_id": snapshot["snapshot_id"],
        "snapshot_sha256": snapshot_sha256,
        "snapshot_file": SNAPSHOT_FILENAME,
        "status": snapshot["status"],
        "input": snapshot["input"],
        "backend": snapshot["backend"],
        "counts": snapshot["counts"],
        "source_files": [
            {
                "relative_path": item["relative_path"],
                "sha256": item.get("sha256"),
                "exists": item["exists"],
            }
            for item in snapshot["source_files"]
        ],
    }
    _atomic_write(destination / SNAPSHOT_FILENAME, snapshot_text)
    _atomic_write(destination / MANIFEST_FILENAME, canonical_json(manifest, pretty=True) + "\n")
    return {
        "snapshot_dir": str(destination),
        "snapshot_file": str(destination / SNAPSHOT_FILENAME),
        "manifest_file": str(destination / MANIFEST_FILENAME),
        **manifest,
    }


def load_snapshot(snapshot_dir: Path) -> dict[str, Any]:
    """Load a saved snapshot and reject malformed or tampered artifacts."""

    directory = snapshot_dir.expanduser().resolve()
    manifest = _load_manifest(directory)
    path = directory / SNAPSHOT_FILENAME
    if not path.is_file():
        raise ReaderError(
            Diagnostic(
                "SNAPSHOT_NOT_FOUND",
                f"Snapshot file does not exist: {path}",
                path=str(path),
            )
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReaderError(
            Diagnostic(
                "SNAPSHOT_READ_FAILED",
                f"Unable to read snapshot: {type(exc).__name__}: {exc}",
                path=str(path),
            )
        ) from exc
    if payload.get("schema") != SNAPSHOT_SCHEMA:
        raise ReaderError(
            Diagnostic(
                "SNAPSHOT_SCHEMA_UNSUPPORTED",
                "Snapshot schema is not supported by this runtime.",
                path=str(path),
                details={"schema": payload.get("schema")},
            )
        )
    actual_sha256 = canonical_digest(payload)
    if manifest.get("snapshot_sha256") != actual_sha256:
        raise ReaderError(
            Diagnostic(
                "SNAPSHOT_INTEGRITY_FAILED",
                "Snapshot content does not match its manifest checksum.",
                path=str(path),
                details={
                    "expected_sha256": manifest.get("snapshot_sha256"),
                    "actual_sha256": actual_sha256,
                },
            )
        )
    if manifest.get("snapshot_id") != payload.get("snapshot_id"):
        raise ReaderError(
            Diagnostic(
                "SNAPSHOT_INTEGRITY_FAILED",
                "Snapshot identifier does not match its manifest.",
                path=str(path),
            )
        )
    return payload


def verify_snapshot(snapshot_dir: Path) -> dict[str, Any]:
    """Compare every recorded source hash against files currently on disk."""

    snapshot = load_snapshot(snapshot_dir)
    root = Path(snapshot["input"]["source_root"])
    changed: list[dict[str, Any]] = []
    for source in snapshot["source_files"]:
        relative = source["relative_path"]
        path = root / relative
        expected_exists = bool(source.get("exists"))
        expected_hash = source.get("sha256")
        if not path.is_file():
            if expected_exists:
                changed.append(
                    {
                        "relative_path": relative,
                        "state": "missing",
                        "expected_sha256": expected_hash,
                    }
                )
            continue
        if not expected_exists:
            changed.append(
                {
                    "relative_path": relative,
                    "state": "appeared",
                    "expected_sha256": None,
                    "actual_sha256": sha256_file(path),
                }
            )
            continue
        actual_hash = sha256_file(path)
        if expected_hash and actual_hash != expected_hash:
            changed.append(
                {
                    "relative_path": relative,
                    "state": "changed",
                    "expected_sha256": expected_hash,
                    "actual_sha256": actual_hash,
                }
            )
    return {
        "snapshot_id": snapshot["snapshot_id"],
        "state": "current" if not changed else "stale",
        "source_root": str(root),
        "changed_sources": changed,
    }


def _load_manifest(directory: Path) -> dict[str, Any]:
    path = directory / MANIFEST_FILENAME
    if not path.is_file():
        raise ReaderError(
            Diagnostic(
                "MANIFEST_NOT_FOUND",
                f"Snapshot manifest does not exist: {path}",
                path=str(path),
            )
        )
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReaderError(
            Diagnostic(
                "MANIFEST_READ_FAILED",
                f"Unable to read snapshot manifest: {type(exc).__name__}: {exc}",
                path=str(path),
            )
        ) from exc
    if payload.get("schema") != MANIFEST_SCHEMA:
        raise ReaderError(
            Diagnostic(
                "MANIFEST_SCHEMA_UNSUPPORTED",
                "Snapshot manifest schema is not supported by this runtime.",
                path=str(path),
                details={"schema": payload.get("schema")},
            )
        )
    if payload.get("snapshot_file") != SNAPSHOT_FILENAME:
        raise ReaderError(
            Diagnostic(
                "MANIFEST_INVALID",
                "Snapshot manifest points to an unsupported snapshot filename.",
                path=str(path),
                details={"snapshot_file": payload.get("snapshot_file")},
            )
        )
    return payload


def _atomic_write(path: Path, text: str) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    try:
        temporary.write_text(text, encoding="utf-8")
        os.replace(temporary, path)
    except OSError as exc:
        raise ReaderError(
            Diagnostic(
                "OUTPUT_WRITE_FAILED",
                f"Unable to write snapshot artifact: {exc}",
                path=str(path),
            )
        ) from exc
