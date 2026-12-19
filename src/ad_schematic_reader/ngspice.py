"""Run an independently authored SPICE deck with explicit evidence boundaries."""

from __future__ import annotations

import math
import shlex
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from ad_schematic_reader.diagnostics import Diagnostic, ReaderError
from ad_schematic_reader.util import canonical_json, sha256_file

SIMULATION_SCHEMA = "ad-schematic-reader/simulation/v1"
DEFAULT_TIMEOUT_SECONDS = 120.0
_SCOPE_NOTE = (
    "A passing result covers only the supplied deck, models, stimuli, and operating "
    "conditions; it does not prove hardware correctness, completeness, or safety."
)
_FAILURE_SIGNATURES = (
    "singular matrix",
    "no convergence",
    "timestep too small",
    "iteration limit reached",
    "gmin stepping failed",
    "source stepping failed",
    "fatal error",
)


def run_ngspice(
    deck_path: Path,
    output_dir: Path,
    *,
    executable: str | None = None,
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[str, dict[str, Any], list[Diagnostic]]:
    """Run ngspice in batch mode and persist a report, including expected failures."""

    deck = deck_path.expanduser().resolve()
    output = output_dir.expanduser().resolve()
    if not math.isfinite(timeout_seconds) or timeout_seconds <= 0:
        raise ReaderError(
            Diagnostic(
                "REQUEST_FIELD_INVALID",
                "Simulation timeout must be a finite number greater than zero.",
                details={"field": "timeout_seconds", "value": timeout_seconds},
            )
        )
    if output.exists() and not output.is_dir():
        raise ReaderError(
            Diagnostic(
                "OUTPUT_PATH_INVALID",
                "Simulation output path must be a directory.",
                path=str(output),
            )
        )
    try:
        output.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise ReaderError(
            Diagnostic(
                "NGSPICE_OUTPUT_WRITE_FAILED",
                f"Unable to create the simulation output directory: {exc}",
                path=str(output),
            )
        ) from exc

    diagnostics: list[Diagnostic] = []
    dependencies: list[dict[str, Any]] = []
    deck_info: dict[str, Any] = {"path": str(deck), "sha256": None}
    if not deck.is_file():
        diagnostics.append(
            Diagnostic(
                "NGSPICE_DECK_NOT_FOUND",
                "The SPICE deck does not exist or is not a file.",
                path=str(deck),
            )
        )
    else:
        deck_info["sha256"] = sha256_file(deck)
        dependencies = _discover_dependencies(deck, diagnostics)

    engine: dict[str, Any] = {
        "name": "ngspice",
        "executable": None,
        "version": None,
        "bundled": False,
    }
    execution: dict[str, Any] = {
        "attempted": False,
        "state": "not_run",
        "exit_code": None,
        "timed_out": False,
        "duration_ms": 0.0,
    }
    command: list[str] = []
    log_path = output / "ngspice.log"
    stdout_path = output / "ngspice.stdout.txt"
    stderr_path = output / "ngspice.stderr.txt"
    artifacts: dict[str, Any] = {
        "report": str(output / "simulation.json"),
        "log": None,
        "stdout": None,
        "stderr": None,
    }
    reserved_outputs = {
        log_path,
        stdout_path,
        stderr_path,
        output / "simulation.json",
    }
    protected_inputs = {deck} | {
        Path(item["path"]) for item in dependencies if item.get("exists")
    }
    collisions = sorted(str(path) for path in protected_inputs & reserved_outputs)
    if collisions:
        raise ReaderError(
            Diagnostic(
                "OUTPUT_PATH_INVALID",
                "Simulation output filenames would overwrite a deck or dependency.",
                path=str(output),
                details={"collisions": collisions},
            )
        )

    if not any(item.severity == "error" for item in diagnostics):
        resolved = _resolve_executable(executable)
        if resolved is None:
            diagnostics.append(
                Diagnostic(
                    "NGSPICE_NOT_FOUND",
                    "ngspice was not found. Install it or supply an explicit executable path.",
                    path=executable,
                    details={"PATH_lookup": executable is None},
                )
            )
        else:
            engine["executable"] = str(resolved)
            engine["version"] = _read_version(resolved, diagnostics)
            command = [str(resolved), "-b", "-o", str(log_path), str(deck)]
            started = time.monotonic()
            execution["attempted"] = True
            try:
                completed = subprocess.run(
                    command,
                    cwd=str(deck.parent),
                    capture_output=True,
                    timeout=timeout_seconds,
                    check=False,
                )
                execution["exit_code"] = completed.returncode
                execution["state"] = "completed"
                stdout = _as_bytes(completed.stdout)
                stderr = _as_bytes(completed.stderr)
            except subprocess.TimeoutExpired as exc:
                execution["state"] = "timed_out"
                execution["timed_out"] = True
                stdout = _as_bytes(exc.stdout)
                stderr = _as_bytes(exc.stderr)
                diagnostics.append(
                    Diagnostic(
                        "NGSPICE_TIMEOUT",
                        "ngspice exceeded the requested simulation timeout.",
                        path=str(deck),
                        details={"timeout_seconds": timeout_seconds},
                    )
                )
            except OSError as exc:
                execution["state"] = "start_failed"
                stdout = b""
                stderr = b""
                diagnostics.append(
                    Diagnostic(
                        "NGSPICE_START_FAILED",
                        f"Unable to start ngspice: {exc}",
                        path=str(resolved),
                    )
                )
            finally:
                execution["duration_ms"] = round((time.monotonic() - started) * 1000, 3)

            _write_bytes(stdout_path, stdout)
            _write_bytes(stderr_path, stderr)
            artifacts["stdout"] = str(stdout_path)
            artifacts["stderr"] = str(stderr_path)
            if log_path.is_file():
                artifacts["log"] = str(log_path)

            combined_output = b"\n".join(
                part for part in (_read_bytes(log_path), stdout, stderr) if part
            )
            matches = _failure_signatures(combined_output)
            if matches:
                diagnostics.append(
                    Diagnostic(
                        "NGSPICE_NUMERICAL_FAILURE",
                        "ngspice reported a convergence, matrix, timestep, or fatal-analysis failure.",
                        path=artifacts["log"] or str(deck),
                        details={
                            "signatures": matches,
                            "excerpt": _matching_lines(combined_output, matches),
                        },
                    )
                )
            if execution["exit_code"] not in (None, 0):
                diagnostics.append(
                    Diagnostic(
                        "NGSPICE_EXIT_NONZERO",
                        "ngspice exited with a non-zero process status.",
                        path=str(deck),
                        details={"exit_code": execution["exit_code"]},
                    )
                )

    status = (
        "pass"
        if execution["state"] == "completed"
        and execution["exit_code"] == 0
        and not any(item.severity == "error" for item in diagnostics)
        else "fail"
    )
    data: dict[str, Any] = {
        "simulation_schema": SIMULATION_SCHEMA,
        "status": status,
        "design_review_status": "not_evaluated",
        "scope_note": _SCOPE_NOTE,
        "deck": deck_info,
        "dependencies": dependencies,
        "engine": engine,
        "working_directory": str(deck.parent),
        "command": command,
        "execution": execution,
        "artifacts": artifacts,
        "diagnostics": [item.to_dict() for item in diagnostics],
    }
    report_path = output / "simulation.json"
    try:
        report_path.write_text(canonical_json(data, pretty=True) + "\n", encoding="utf-8")
    except OSError as exc:
        raise ReaderError(
            Diagnostic(
                "NGSPICE_OUTPUT_WRITE_FAILED",
                f"Unable to write the simulation report: {exc}",
                path=str(report_path),
            )
        ) from exc
    return status, data, diagnostics


def _resolve_executable(executable: str | None) -> Path | None:
    if executable:
        candidate = Path(executable).expanduser().resolve()
        return candidate if candidate.is_file() else None
    discovered = shutil.which("ngspice")
    return Path(discovered).resolve() if discovered else None


def _read_version(executable: Path, diagnostics: list[Diagnostic]) -> str | None:
    try:
        completed = subprocess.run(
            [str(executable), "--version"],
            capture_output=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        diagnostics.append(
            Diagnostic(
                "NGSPICE_VERSION_UNAVAILABLE",
                f"Unable to query the ngspice version: {type(exc).__name__}",
                severity="warning",
                path=str(executable),
            )
        )
        return None
    text = _decode(_as_bytes(completed.stdout) + b"\n" + _as_bytes(completed.stderr)).strip()
    if completed.returncode != 0 or not text:
        diagnostics.append(
            Diagnostic(
                "NGSPICE_VERSION_UNAVAILABLE",
                "The ngspice version query did not return a usable version string.",
                severity="warning",
                path=str(executable),
                details={"exit_code": completed.returncode},
            )
        )
        return None
    return text[:4000]


def _discover_dependencies(deck: Path, diagnostics: list[Diagnostic]) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    visited: set[Path] = set()
    missing: set[tuple[Path, str]] = set()

    def visit(source: Path) -> None:
        source = source.resolve()
        if source in visited:
            return
        visited.add(source)
        try:
            text = source.read_bytes().decode("utf-8-sig", errors="replace")
        except OSError as exc:
            diagnostics.append(
                Diagnostic(
                    "NGSPICE_DEPENDENCY_READ_FAILED",
                    f"Unable to read a SPICE dependency: {exc}",
                    path=str(source),
                )
            )
            return
        for line in text.splitlines():
            tokens = _spice_tokens(line)
            if len(tokens) < 2 or tokens[0].casefold() not in {".include", ".inc", ".lib"}:
                continue
            directive = tokens[0].casefold()
            reference = tokens[1]
            candidate = Path(reference).expanduser()
            if not candidate.is_absolute():
                candidate = source.parent / candidate
            candidate = candidate.resolve()
            # A one-token .lib directive may select a section in the current library.
            if directive == ".lib" and len(tokens) < 3 and not candidate.is_file():
                continue
            exists = candidate.is_file()
            records.append(
                {
                    "directive": directive,
                    "reference": reference,
                    "referenced_by": str(source),
                    "path": str(candidate),
                    "exists": exists,
                    "sha256": sha256_file(candidate) if exists else None,
                }
            )
            if not exists:
                key = (source, str(candidate))
                if key not in missing:
                    missing.add(key)
                    diagnostics.append(
                        Diagnostic(
                            "NGSPICE_DEPENDENCY_MISSING",
                            "A file-valued .include/.lib dependency could not be resolved.",
                            path=str(candidate),
                            details={"directive": directive, "referenced_by": str(source)},
                        )
                    )
                continue
            visit(candidate)

    visit(deck)
    records.sort(key=lambda item: (item["path"], item["referenced_by"], item["directive"]))
    return records


def _spice_tokens(line: str) -> list[str]:
    stripped = line.lstrip()
    if not stripped or stripped.startswith("*"):
        return []
    lexer = shlex.shlex(line, posix=False)
    lexer.whitespace_split = True
    lexer.commenters = ";"
    try:
        tokens = list(lexer)
    except ValueError:
        return []
    return [_strip_quotes(token) for token in tokens]


def _strip_quotes(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1]
    return value


def _failure_signatures(payload: bytes) -> list[str]:
    text = _decode(payload).casefold()
    return [signature for signature in _FAILURE_SIGNATURES if signature in text]


def _matching_lines(payload: bytes, signatures: list[str]) -> list[str]:
    lines = []
    for line in _decode(payload).splitlines():
        folded = line.casefold()
        if any(signature in folded for signature in signatures):
            lines.append(line[:1000])
        if len(lines) == 20:
            break
    return lines


def _decode(payload: bytes) -> str:
    return payload.decode("utf-8", errors="replace")


def _as_bytes(value: bytes | str | None) -> bytes:
    if value is None:
        return b""
    return value.encode("utf-8") if isinstance(value, str) else value


def _read_bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        return b""


def _write_bytes(path: Path, payload: bytes) -> None:
    try:
        path.write_bytes(payload)
    except OSError as exc:
        raise ReaderError(
            Diagnostic(
                "NGSPICE_OUTPUT_WRITE_FAILED",
                f"Unable to write ngspice process output: {exc}",
                path=str(path),
            )
        ) from exc
