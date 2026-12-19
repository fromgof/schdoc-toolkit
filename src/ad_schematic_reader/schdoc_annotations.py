"""Extract text annotations from saved Altium SchDoc OLE records."""

from __future__ import annotations

import re
import struct
import zlib
from pathlib import Path
from typing import Any

import olefile

_FIELD_NAME = re.compile(rb"[A-Za-z_0-9\.]+")
_FIELD_SEPARATOR = re.compile(rb"\|(?=[A-Za-z_0-9\.]+=)")
_RECORD = re.compile(rb"\|?RECORD=\d+")


def decode_text(raw: bytes) -> tuple[str, str]:
    """Decode Altium UTF-8 or Chinese ANSI text without hiding replacements."""

    candidates: list[str] = []
    if raw.startswith(b"%UTF8%"):
        raw = raw[6:]
        candidates.append("utf-8")
    candidates.extend(["utf-8", "gbk"])
    tried: set[str] = set()
    for encoding in candidates:
        if encoding in tried:
            continue
        tried.add(encoding)
        try:
            return raw.decode(encoding), "exact"
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace"), "replacement"


def read_annotations(path: Path) -> list[dict[str, Any]]:
    """Return RECORD=4 text with source record indexes and optional locations."""

    records = _read_records(path)
    annotations: list[dict[str, Any]] = []
    for record_index, fields in enumerate(records):
        if fields.get("RECORD") != b"4":
            continue
        raw_text = fields.get("Text") or fields.get("Name")
        if not raw_text:
            continue
        text, decode_state = decode_text(raw_text)
        if not text.strip():
            continue
        annotations.append(
            {
                "record_index": record_index,
                "text": text,
                "location": _location(fields),
                "decode_state": decode_state,
            }
        )
    return annotations


def _read_records(path: Path) -> list[dict[str, bytes]]:
    ole = olefile.OleFileIO(str(path))
    try:
        data = ole.openstream("FileHeader").read()
    finally:
        ole.close()
    if len(data) < 4:
        raise ValueError("SchDoc FileHeader stream is truncated")
    header_length = struct.unpack("<I", data[:4])[0]
    position = 4 + header_length
    if position > len(data):
        raise ValueError("SchDoc FileHeader length exceeds the stream")
    blocks: list[bytes] = []
    while position < len(data):
        if position + 4 > len(data):
            raise ValueError("SchDoc record block length is truncated")
        size = struct.unpack("<I", data[position : position + 4])[0]
        position += 4
        if size <= 0 or position + size > len(data):
            raise ValueError("SchDoc record block has an invalid size")
        chunk = data[position : position + size]
        position += size
        try:
            blocks.append(zlib.decompress(chunk))
        except zlib.error:
            blocks.append(chunk)
    blob = b"\x00".join(blocks)
    records: list[dict[str, bytes]] = []
    for raw_record in blob.split(b"\x00"):
        if not _RECORD.match(raw_record):
            continue
        records.append(_parse_fields(raw_record))
    return records


def _parse_fields(raw_record: bytes) -> dict[str, bytes]:
    """Split field delimiters without cutting a GBK trailing pipe byte."""

    raw_record = raw_record.removeprefix(b"|")
    if raw_record.endswith(b"|"):
        raw_record = raw_record[:-1]
    fields: dict[str, bytes] = {}
    for part in _FIELD_SEPARATOR.split(raw_record):
        key, separator, value = part.partition(b"=")
        if separator and _FIELD_NAME.fullmatch(key):
            fields[key.decode("ascii")] = value
    return fields


def _location(fields: dict[str, bytes]) -> dict[str, float] | None:
    try:
        return {
            "x": _coordinate(fields, "Location.X"),
            "y": _coordinate(fields, "Location.Y"),
        }
    except (TypeError, ValueError):
        return None


def _coordinate(fields: dict[str, bytes], key: str) -> float:
    whole = float(fields.get(key, b"0") or 0)
    fraction = float(fields.get(key + "_Frac", b"0") or 0) / 100000
    return whole + fraction
