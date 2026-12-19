"""Read Altium source files through the fixed altium-monkey parser backend."""

from __future__ import annotations

import importlib.metadata
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ad_schematic_reader.diagnostics import Diagnostic, ReaderError
from ad_schematic_reader.schdoc_annotations import read_annotations
from ad_schematic_reader.util import normalize_name, point_to_dict, relative_path, sha256_file


# Connectivity comes from the project and schematic documents. PCB and library
# references are retained as provenance but are not required for net parsing.
_REQUIRED_PROJECT_ROLES = frozenset({"project", "schdoc"})


@dataclass
class RawDesign:
    """Third-party data normalized only enough for the internal normalizer."""

    input_kind: str
    input_path: Path
    source_root: Path
    source_files: list[dict[str, Any]]
    sheets: list[dict[str, Any]]
    components: list[dict[str, Any]]
    netlist: dict[str, Any]
    symbol_components: dict[tuple[str, str], dict[str, Any]]
    backend: dict[str, str]
    annotations: list[dict[str, Any]] = field(default_factory=list)
    diagnostics: list[Diagnostic] = field(default_factory=list)


def load_design(input_path: Path) -> RawDesign:
    """Load either a full Altium project or an explicit single schematic sheet."""

    path = input_path.expanduser().resolve()
    if not path.is_file():
        raise ReaderError(
            Diagnostic(
                "INPUT_NOT_FOUND",
                f"Input file does not exist: {path}",
                path=str(path),
            )
        )
    suffix = path.suffix.casefold()
    if suffix == ".prjpcb":
        return _load_project(path)
    if suffix == ".schdoc":
        return _load_sheet(path)
    raise ReaderError(
        Diagnostic(
            "PARSER_UNSUPPORTED_FORMAT",
            "Expected a .PrjPcb project or .SchDoc sheet.",
            path=str(path),
            details={"suffix": path.suffix},
        )
    )


def _backend_metadata() -> dict[str, str]:
    try:
        version = importlib.metadata.version("altium-monkey")
    except importlib.metadata.PackageNotFoundError as exc:
        raise ReaderError(
            Diagnostic(
                "PARSER_IMPORT_FAILED",
                "altium-monkey is not installed in the active Python environment.",
            )
        ) from exc
    return {"name": "altium-monkey", "version": version}


def _load_project(project_path: Path) -> RawDesign:
    backend = _backend_metadata()
    source_root = project_path.parent
    source_files, expected_sheets, diagnostics = _project_source_files(project_path)
    missing = [
        item
        for item in source_files
        if not item["exists"] and item["role"] in _REQUIRED_PROJECT_ROLES
    ]
    if missing:
        raise ReaderError(
            Diagnostic(
                "PROJECT_REFERENCE_MISSING",
                "The project references source files that are not present.",
                path=str(project_path),
                details={"missing": [item["relative_path"] for item in missing]},
            )
        )

    try:
        from altium_monkey import AltiumDesign

        design = AltiumDesign.from_prjpcb(project_path)
        design_json = design.to_json()
        netlist = design.to_netlist().to_json()
    except ReaderError:
        raise
    except Exception as exc:
        raise ReaderError(
            Diagnostic(
                "PROJECT_PARSE_FAILED",
                f"Unable to parse project: {type(exc).__name__}: {exc}",
                path=str(project_path),
            )
        ) from exc

    hierarchy_docs = design_json.get("schematic_hierarchy", {}).get("documents", [])
    sheet_meta = {
        normalize_name(item.get("filename")): item for item in design_json.get("sheets", [])
    }
    sheets: list[dict[str, Any]] = []
    for document in hierarchy_docs:
        filename = Path(str(document.get("filename") or "")).name
        if not filename:
            continue
        metadata = sheet_meta.get(normalize_name(filename), {})
        sheets.append(
            {
                "id": _sheet_id(filename),
                "filename": filename,
                "relative_path": str(document.get("path") or filename).replace("\\", "/"),
                "sheet_number": metadata.get("sheet_number"),
                "title": metadata.get("title"),
                "is_top_level": bool(document.get("is_top_level")),
            }
        )
    if not sheets:
        for filename in expected_sheets:
            sheets.append(
                {
                    "id": _sheet_id(filename),
                    "filename": filename,
                    "relative_path": filename,
                    "sheet_number": None,
                    "title": None,
                    "is_top_level": None,
                }
            )
        diagnostics.append(
            Diagnostic(
                "PROJECT_HIERARCHY_UNAVAILABLE",
                "Parser did not return hierarchy metadata; project sheet order was read from PrjPcb.",
                severity="warning",
                path=str(project_path),
            )
        )

    symbol_components, annotations = _read_project_symbol_components(
        source_root, sheets, diagnostics
    )
    return RawDesign(
        input_kind="project",
        input_path=project_path,
        source_root=source_root,
        source_files=source_files,
        sheets=sorted(sheets, key=lambda item: normalize_name(item["filename"])),
        components=list(design_json.get("components", [])),
        netlist=netlist,
        symbol_components=symbol_components,
        backend=backend,
        annotations=annotations,
        diagnostics=diagnostics,
    )


def _load_sheet(sheet_path: Path) -> RawDesign:
    backend = _backend_metadata()
    source_root = sheet_path.parent
    try:
        from altium_monkey import AltiumSchDoc
        from altium_monkey.altium_netlist_single_sheet import (
            AltiumNetlistSingleSheetCompiler,
        )

        schematic = AltiumSchDoc(str(sheet_path))
        netlist = AltiumNetlistSingleSheetCompiler(schematic).generate().to_json()
    except Exception as exc:
        raise ReaderError(
            Diagnostic(
                "SHEET_PARSE_FAILED",
                f"Unable to parse schematic sheet: {type(exc).__name__}: {exc}",
                path=str(sheet_path),
            )
        ) from exc

    filename = sheet_path.name
    diagnostics: list[Diagnostic] = []
    annotations, annotation_state = _read_sheet_annotations(
        sheet_path, filename, filename, diagnostics
    )
    symbol_components = _symbol_components_from_sheet(schematic, filename)
    components = [
        {
            "compiled_component_id": f"{_sheet_id(filename)}:component:{item['source_unique_id']}",
            "designator": item["designator"],
            "logical_designator": item["designator"],
            "physical_designator": item["designator"],
            "physical_sheet_id": _sheet_id(filename),
            "source_unique_id": item["source_unique_id"],
            "svg_id": item["source_unique_id"],
            "value": item["value"],
            "footprint": item["footprint"],
            "library_ref": item["library_ref"],
            "description": item["description"],
            "dnp": False,
            "fitted": True,
            "hierarchy": {"sheet": filename},
            "classification": {"pin_count": len(item["pins"])},
            "parameters": item["parameters"],
        }
        for item in symbol_components.values()
    ]
    return RawDesign(
        input_kind="sheet",
        input_path=sheet_path,
        source_root=source_root,
        source_files=[_source_file(sheet_path, source_root, "schdoc")],
        sheets=[
            {
                "id": _sheet_id(filename),
                "filename": filename,
                "relative_path": filename,
                "sheet_number": None,
                "title": None,
                "is_top_level": True,
                "annotation_state": annotation_state,
            }
        ],
        components=components,
        netlist=netlist,
        symbol_components=symbol_components,
        backend=backend,
        annotations=annotations,
        diagnostics=diagnostics,
    )


def _project_source_files(
    project_path: Path,
) -> tuple[list[dict[str, Any]], list[str], list[Diagnostic]]:
    root = project_path.parent
    source_files = [_source_file(project_path, root, "project")]
    diagnostics: list[Diagnostic] = []
    expected_sheets: list[str] = []
    try:
        content = project_path.read_text(encoding="utf-8", errors="replace")
    except OSError as exc:
        raise ReaderError(
            Diagnostic(
                "INPUT_READ_FAILED",
                f"Unable to read project file: {exc}",
                path=str(project_path),
            )
        ) from exc

    seen: set[str] = {normalize_name(project_path.name)}
    for match in re.finditer(r"(?mi)^DocumentPath=(.+)$", content):
        raw_path = match.group(1).strip()
        if not raw_path:
            continue
        child = (root / raw_path).resolve()
        key = normalize_name(str(child))
        if key in seen:
            continue
        seen.add(key)
        suffix = child.suffix.casefold()
        role = {
            ".schdoc": "schdoc",
            ".pcbdoc": "pcbdoc",
            ".schlib": "schlib",
        }.get(suffix, "project_document")
        source_files.append(_source_file(child, root, role))
        if suffix == ".schdoc":
            expected_sheets.append(Path(raw_path).name)

    structure_path = project_path.with_suffix(".PrjPcbStructure")
    if structure_path.is_file():
        source_files.append(_source_file(structure_path, root, "project_structure"))

    if not expected_sheets:
        diagnostics.append(
            Diagnostic(
                "PROJECT_SHEETS_NOT_LISTED",
                "No SchDoc entries were found in the PrjPcb file.",
                severity="warning",
                path=str(project_path),
            )
        )
    return source_files, expected_sheets, diagnostics


def _source_file(path: Path, root: Path, role: str) -> dict[str, Any]:
    exists = path.is_file()
    payload: dict[str, Any] = {
        "relative_path": relative_path(path, root),
        "role": role,
        "exists": exists,
    }
    if exists:
        payload["size_bytes"] = path.stat().st_size
        payload["sha256"] = sha256_file(path)
    return payload


def _read_project_symbol_components(
    root: Path,
    sheets: list[dict[str, Any]],
    diagnostics: list[Diagnostic],
) -> tuple[dict[tuple[str, str], dict[str, Any]], list[dict[str, Any]]]:
    output: dict[tuple[str, str], dict[str, Any]] = {}
    annotations: list[dict[str, Any]] = []
    try:
        from altium_monkey import AltiumSchDoc
    except Exception as exc:
        raise ReaderError(
            Diagnostic(
                "PARSER_IMPORT_FAILED",
                f"Unable to import AltiumSchDoc: {exc}",
            )
        ) from exc

    for sheet in sheets:
        filename = sheet["filename"]
        path = (root / sheet["relative_path"]).resolve()
        try:
            schematic = AltiumSchDoc(str(path))
            output.update(_symbol_components_from_sheet(schematic, filename))
        except Exception as exc:
            diagnostics.append(
                Diagnostic(
                    "SYMBOL_PIN_PARSE_FAILED",
                    f"Unable to read symbol pins: {type(exc).__name__}: {exc}",
                    path=str(path),
                )
            )
        sheet_annotations, annotation_state = _read_sheet_annotations(
            path, filename, sheet["relative_path"], diagnostics
        )
        sheet["annotation_state"] = annotation_state
        annotations.extend(sheet_annotations)
    return output, annotations


def _read_sheet_annotations(
    path: Path,
    filename: str,
    source_file: str,
    diagnostics: list[Diagnostic],
) -> tuple[list[dict[str, Any]], str]:
    try:
        extracted = read_annotations(path)
    except Exception as exc:
        diagnostics.append(
            Diagnostic(
                "ANNOTATION_PARSE_FAILED",
                f"Unable to read SchDoc annotations: {type(exc).__name__}: {exc}",
                severity="warning",
                path=str(path),
            )
        )
        return [], "unavailable"
    state = (
        "partial"
        if any(item["decode_state"] == "replacement" for item in extracted)
        else "complete"
    )
    if state == "partial":
        diagnostics.append(
            Diagnostic(
                "ANNOTATION_DECODE_PARTIAL",
                "Some annotation bytes required replacement characters during decoding.",
                severity="warning",
                path=str(path),
            )
        )
    annotations = [
        {
            "id": f"{_sheet_id(filename)}:annotation:{item['record_index']}",
            "sheet": filename,
            "source_file": source_file,
            "text": item["text"],
            "location": item["location"],
            "decode_state": item["decode_state"],
        }
        for item in extracted
    ]
    return annotations, state


def _symbol_components_from_sheet(
    schematic: Any, filename: str
) -> dict[tuple[str, str], dict[str, Any]]:
    output: dict[tuple[str, str], dict[str, Any]] = {}
    for component in getattr(schematic, "components", []) or []:
        unique_id = str(getattr(component, "unique_id", "") or "")
        if not unique_id:
            continue
        parameters = _component_parameters(component)
        designator = str(parameters.get("Designator") or "").strip() or None
        pins = []
        seen_pins: set[str] = set()
        for pin in getattr(component, "pins", []) or []:
            number = str(getattr(pin, "designator", "") or "").strip()
            if not number or number in seen_pins:
                continue
            seen_pins.add(number)
            pins.append(
                {
                    "number": number,
                    "name": str(getattr(pin, "name", "") or "") or None,
                    "electrical_type": str(
                        getattr(pin, "electrical_type", None)
                        or getattr(pin, "pin_type", None)
                        or ""
                    )
                    or None,
                    "connection_point": point_to_dict(
                        getattr(pin, "connection_point", None)
                    ),
                }
            )
        pins.sort(key=lambda item: _pin_sort_key(item["number"]))
        item = {
            "source_unique_id": unique_id,
            "designator": designator,
            "value": parameters.get("Value") or parameters.get("Comment"),
            "footprint": str(getattr(component, "footprint", "") or "") or None,
            "library_ref": str(getattr(component, "lib_reference", "") or "") or None,
            "description": str(getattr(component, "component_description", "") or "")
            or None,
            "parameters": parameters,
            "pins": pins,
        }
        output[(normalize_name(filename), unique_id)] = item
    return output


def _component_parameters(component: Any) -> dict[str, str]:
    output: dict[str, str] = {}
    for parameter in getattr(component, "parameters", []) or []:
        name = getattr(parameter, "name", None)
        value = getattr(parameter, "text", None)
        if name and value not in (None, ""):
            output[str(name)] = str(value)
    return output


def _sheet_id(filename: str) -> str:
    return f"sheet:{normalize_name(filename)}"


def _pin_sort_key(value: str) -> tuple[int, int | str, str]:
    try:
        return (0, int(value), value)
    except ValueError:
        return (1, value.casefold(), value)
