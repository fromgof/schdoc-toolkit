"""A guarded, synchronous CLI bridge to Altium Designer's schematic scripts.

The DelphiScript bridge and encoding routines are selected from altium-mcp
(MIT). This wrapper adds explicit mutation consent, backups, an inter-process
exchange lock and no-retry timeout semantics.
"""
from __future__ import annotations

import glob
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
import uuid

from .vendor.altium_mcp import sch_edit, script_bundle
from .vendor.altium_mcp.altium_files import long_path, read_altium_text, write_altium_text

VENDOR = Path(__file__).resolve().parent / "vendor" / "altium_mcp"
DEFAULT_EXCHANGE = Path(r"C:\Users\Public\altium_mcp")
UPSTREAM_EXCHANGE = "C:\\Users\\Public\\altium_mcp\\"


class BridgeError(RuntimeError):
    def __init__(self, message: str, **data):
        super().__init__(message)
        self.data = data


class ExchangeLock:
    """The same bridge.lock used by altium-mcp; released on process exit."""
    def __init__(self, path: Path):
        self.path = path
        self._file = None

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._file = self.path.open("a+b")
        try:
            import msvcrt
            self._file.seek(0)
            msvcrt.locking(self._file.fileno(), msvcrt.LK_LOCK, 1)
        except Exception:
            self._file.close()
            self._file = None
            raise
        return self

    def __exit__(self, *_):
        if self._file is None:
            return
        try:
            import msvcrt
            self._file.seek(0)
            msvcrt.locking(self._file.fileno(), msvcrt.LK_UNLCK, 1)
        finally:
            self._file.close()
            self._file = None


def discover_altium() -> Path | None:
    """Find X2.EXE without relying on a user-specific hard-coded path."""
    configured = os.environ.get("ALTIUM_EXE")
    candidates = [configured] if configured else []
    try:
        import winreg
        access = winreg.KEY_READ | winreg.KEY_WOW64_64KEY
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Altium\Builds", 0, access) as root:
            for index in range(256):
                try:
                    name = winreg.EnumKey(root, index)
                    with winreg.OpenKey(root, name, 0, access) as key:
                        folder = winreg.QueryValueEx(key, "ProgramsInstallPath")[0]
                    candidates.append(str(Path(folder) / "X2.EXE"))
                except OSError:
                    continue
    except (ImportError, OSError):
        pass
    candidates.extend(glob.glob(r"C:\Program Files\Altium\AD*\X2.EXE"))
    for candidate in candidates:
        if candidate and Path(candidate).is_file():
            return Path(candidate).resolve()
    return None


def encode_build(spec: dict) -> list[str]:
    """Encode the public build_circuit text protocol; coordinates are mils."""
    def coord(value):
        return str(int(round(float(value) * 10000)))

    def reject_delimiter(value):
        if isinstance(value, str) and "|" in value:
            raise ValueError("the build text protocol cannot carry '|' inside a field")
        if isinstance(value, dict):
            for key, item in value.items():
                reject_delimiter(key)
                reject_delimiter(item)
        elif isinstance(value, (list, tuple)):
            for item in value:
                reject_delimiter(item)

    reject_delimiter(spec)
    lines = []
    parts = spec.get("parts")
    if not isinstance(parts, list) or not parts:
        raise ValueError("build spec requires a non-empty parts array")
    for part in parts:
        missing = [key for key in ("designator", "symbol_library", "symbol", "x", "y") if key not in part]
        if missing:
            raise ValueError(f"part lacks {missing}: {part}")
        library = Path(str(part["symbol_library"])).expanduser()
        if library.suffix.lower() != ".schlib" or not library.is_file():
            raise ValueError(f"symbol_library must be an existing .SchLib: {library}")
        lines.append("PART|{}|{}|{}|{}|{}|{}|{}|{}".format(
            part["designator"], library.resolve(), part["symbol"], part.get("design_item_id", ""),
            coord(part["x"]), coord(part["y"]), int(part.get("orientation", 0)), 1 if part.get("mirror") else 0))
        for key, record in (("comment", "COMMENT"), ("footprint", "FOOTPRINT"), ("description", "DESCRIPTION")):
            if part.get(key):
                lines.append(f"{record}|{part[key]}")
        for name, value in (part.get("parameters") or {}).items():
            lines.append(f"PARAM|{name}|{value}")
    for route in spec.get("wires") or []:
        if len(route) < 4 or len(route) % 2:
            raise ValueError("each wire needs an even number of at least four coordinates")
        lines.append("WIRE|" + "|".join(coord(value) for value in route))
    for item in spec.get("junctions") or []:
        lines.append(f"JUNCTION|{coord(item['x'])}|{coord(item['y'])}")
    for item in spec.get("net_labels") or []:
        lines.append("NETLABEL|{}|{}|{}|{}".format(coord(item["x"]), coord(item["y"]),
                     int(item.get("orientation", 0)), item["text"]))
    for item in spec.get("power_ports") or []:
        lines.append("POWER|{}|{}|{}|{}|{}|{}".format(coord(item["x"]), coord(item["y"]),
                     int(item.get("orientation", 3)), int(item.get("style", 5)), item["text"],
                     1 if item.get("show_net_name") else 0))
    for item in spec.get("notes") or []:
        lines.append(f"NOTE|{coord(item['x'])}|{coord(item['y'])}|{item['text']}")
    return lines


def make_bundle(vendor: Path, exchange: Path) -> Path:
    """Bundle scripts and substitute only the public exchange-directory prefix."""
    project = vendor / "AltiumScript" / "Altium_API.PrjScr"
    text = script_bundle.bundle_text(script_bundle.project_units(project))
    root = str(exchange.resolve()).rstrip("\\/") + "\\"
    if "'" in root or "\n" in root:
        raise ValueError("exchange path cannot contain a quote or newline")
    text = text.replace(UPSTREAM_EXCHANGE, root)
    payload = text.encode("latin-1")
    target_dir = exchange / "bridge"
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"schdoc_toolkit_{hashlib.sha256(payload).hexdigest()[:12]}.pas"
    if not target.exists():
        temporary = target.with_suffix(".tmp")
        temporary.write_bytes(payload)
        os.replace(temporary, target)
    return target


def _result(response: dict) -> dict:
    result = response.get("result", {})
    if isinstance(result, str):
        try:
            parsed = json.loads(result)
            return parsed if isinstance(parsed, dict) else {"result": parsed}
        except json.JSONDecodeError:
            return {"result": result}
    return result if isinstance(result, dict) else {"result": result}


class AltiumBridge:
    def __init__(self, executable: str | Path | None = None, exchange: str | Path | None = None,
                 timeout: float = 180.0, vendor: Path = VENDOR):
        self.executable = Path(executable).expanduser().resolve() if executable else discover_altium()
        if self.executable is None or not self.executable.is_file():
            raise BridgeError("Altium X2.EXE not found; pass --altium or set ALTIUM_EXE")
        self.exchange = Path(exchange or os.environ.get("SCHDOC_EXCHANGE_DIR") or DEFAULT_EXCHANGE).expanduser().resolve()
        if not isinstance(timeout, (int, float)) or timeout <= 0:
            raise ValueError("timeout must be greater than zero")
        self.timeout = float(timeout)
        self.vendor = vendor
        self.exchange.mkdir(parents=True, exist_ok=True)

    def _execute_locked(self, command: str, params: dict, *, mutating: bool) -> dict:
        request_id = uuid.uuid4().hex
        request_path = self.exchange / "request.json"
        response_path = self.exchange / "response.json"
        for path in (response_path, self.exchange / "progress.txt"):
            path.unlink(missing_ok=True)
        request_path.write_text(json.dumps({"request_id": request_id, "command": command, "params": params},
                                          ensure_ascii=False, indent=2), encoding="utf-8")
        bundle = make_bundle(self.vendor, self.exchange)
        argument = f"-RScriptingSystem:RunScriptFile(FileName={bundle}|ProcName=Run)"
        try:
            subprocess.Popen([str(self.executable), argument])
        except OSError as exc:
            raise BridgeError(f"Could not start Altium: {exc}", request_id=request_id) from exc
        deadline = time.monotonic() + self.timeout
        while time.monotonic() < deadline:
            if response_path.is_file():
                try:
                    response = json.loads(read_altium_text(response_path), strict=False)
                except (OSError, json.JSONDecodeError):
                    time.sleep(0.2)
                    continue
                if response.get("request_id") != request_id:
                    time.sleep(0.2)
                    continue
                if not response.get("success"):
                    raise BridgeError(str(response.get("error", "Altium command failed")),
                                      request_id=request_id, response=response)
                response["command"] = command
                return response
            time.sleep(0.2)
        raise BridgeError("Altium timed out. Its outcome may be unknown; inspect Altium and the sheet before any manual retry. No automatic retry was made.",
                          request_id=request_id, outcome="unknown" if mutating else "failed",
                          request_consumed=not request_path.exists(), mutating=mutating)

    def _call(self, command: str, params: dict, *, mutating: bool = False) -> dict:
        with ExchangeLock(self.exchange / "bridge.lock"):
            return self._execute_locked(command, params, mutating=mutating)

    def pins(self, sheet_path: str | Path, designators: list[str] | None = None) -> dict:
        sheet = long_path(str(Path(sheet_path).expanduser().resolve()))
        response = self._call("get_schematic_pins", {"sheet_path": sheet,
            "designators": "|" + "|".join(designators) + "|" if designators else ""})
        result = _result(response)
        pins = result.get("pins", result if isinstance(result, list) else [])
        for pin in pins:
            for key in ("pin", "name", "designator"):
                if isinstance(pin.get(key), str):
                    pin[key] = pin[key].strip()
        return {"request_id": response.get("request_id"), "pins": pins}

    def build(self, spec: dict, *, apply: bool = False) -> dict:
        if not apply:
            raise BridgeError("build requires --apply; no Altium command was sent")
        lines = encode_build(spec)
        with ExchangeLock(self.exchange / "bridge.lock"):
            write_altium_text(self.exchange / "circuit_spec.txt", "\n".join(lines) + "\n")
            (self.exchange / "pin_map.txt").unlink(missing_ok=True)
            response = self._execute_locked("build_circuit", {}, mutating=True)
            result = _result(response)
            pin_map = {}
            pin_path = self.exchange / "pin_map.txt"
            if pin_path.is_file():
                for line in read_altium_text(pin_path).splitlines():
                    fields = line.strip().split("|")
                    if len(fields) == 5 and fields[0] == "PIN":
                        pin_map.setdefault(fields[1], {})[fields[2]] = [int(fields[3]) / 10000, int(fields[4]) / 10000]
            result["pin_map"] = pin_map
            result["request_id"] = response.get("request_id")
            result["next_step"] = "Review and save the new sheet, then run snapshot/verify, check and render before drawing conclusions."
            return result

    def edit(self, spec: dict, *, apply: bool = False, save: bool = False,
             backup_dir: str | Path | None = None) -> dict:
        if not apply:
            raise BridgeError("edit requires --apply; no Altium command was sent")
        if backup_dir is None:
            raise BridgeError("edit requires --backup-dir; no Altium command was sent")
        sheet = Path(str(spec.get("sheet_path", ""))).expanduser().resolve()
        if sheet.suffix.lower() != ".schdoc" or not sheet.is_file():
            raise BridgeError(f"sheet_path must be an existing .SchDoc: {sheet}")
        unit = spec.get("unit", "mil")
        operations = spec.get("operations")
        if not isinstance(operations, list) or not operations:
            raise BridgeError("operations must be a non-empty array")
        backup_root = Path(backup_dir).expanduser().resolve()
        backup_root.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(sheet.read_bytes()).hexdigest()
        backup = backup_root / f"{sheet.stem}-{time.strftime('%Y%m%d-%H%M%S')}-{digest[:12]}.SchDoc"
        shutil.copy2(sheet, backup)
        with ExchangeLock(self.exchange / "bridge.lock"):
            pins_response = self._execute_locked("get_schematic_pins", {
                "sheet_path": long_path(str(sheet)), "designators": "|" + "|".join(sch_edit.pin_designators(operations)) + "|"}, mutating=False)
            pins = _result(pins_response).get("pins", [])
            resolved, error = sch_edit.resolve_pins(operations, pins, unit)
            if error:
                raise BridgeError(f"Pin resolution failed; no edit command was sent: {error}", backup=str(backup))
            lines, error = sch_edit.encode_operations(resolved, unit)
            if error:
                raise BridgeError(f"Edit encoding failed; no edit command was sent: {error}", backup=str(backup))
            write_altium_text(self.exchange / "sch_edit_spec.txt", "\n".join(lines) + "\n")
            try:
                response = self._execute_locked("edit_schematic", {
                    "sheet_path": long_path(str(sheet)), "save": bool(save)}, mutating=True)
            except BridgeError as exc:
                exc.data.setdefault("backup", str(backup))
                raise
        result = _result(response)
        result.update({"request_id": response.get("request_id"), "backup": str(backup),
                       "saved": bool(save), "before_sha256": digest,
                       "after_saved_sha256": hashlib.sha256(sheet.read_bytes()).hexdigest() if save else None})
        if result.get("errors"):
            raise BridgeError("Altium reported edit errors; inspect the sheet and backup", backup=str(backup), response=result)
        return result
