"""Run an independently authored ngspice deck and evaluate numeric assertions.

A passing result is a screening result for this deck, model set and stimulus,
not a hardware validation. No SPICE topology is inferred from a .SchDoc.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import time
from typing import Any

NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
FAILURE_PATTERNS = (
    r"singular matrix", r"iteration limit", r"no convergence", r"non-convergence",
    r"timestep too small", r"simulation interrupted", r"analysis failed",
    r"measurement[^\n]*failed", r"gmin stepping failed", r"source stepping failed",
    r"^error\b", r"^fatal\b",
)


def find_executable(explicit: str | None = None) -> Path:
    candidates = [explicit, os.environ.get("NGSPICE_BIN"), shutil.which("ngspice_con"), shutil.which("ngspice")]
    for candidate in candidates:
        if candidate and Path(candidate).expanduser().is_file():
            return Path(candidate).expanduser().resolve()
    raise FileNotFoundError("ngspice was not found; pass --ngspice, set NGSPICE_BIN, or add it to PATH")


def extract_measurements(text: str) -> dict[str, float]:
    result = {}
    for name, value in re.findall(rf"^\s*([A-Za-z_]\w*)\s*=\s*({NUMBER})\b", text, re.MULTILINE):
        number = float(value)
        if math.isfinite(number):
            result[name.lower()] = number
    return result


def _assertions(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {"measurements": {}}
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if value.get("schema") != "schdoc-toolkit/simulation-assertions/v1":
        raise ValueError("Unsupported simulation assertion schema")
    if not isinstance(value.get("measurements"), dict):
        raise ValueError("assertions.measurements must be an object")
    return value


def evaluate(measurements: dict[str, float], specification: dict[str, Any]) -> list[dict[str, Any]]:
    checks = []
    for name, rule in specification.get("measurements", {}).items():
        key = name.lower()
        value = measurements.get(key)
        if not isinstance(rule, dict):
            checks.append({"name": key, "pass": False, "error": "Rule must be an object"})
            continue
        failures = []
        if value is None:
            failures.append("missing or non-finite")
        else:
            for operator, expected in (("min", rule.get("min")), ("max", rule.get("max"))):
                if expected is not None and not isinstance(expected, (int, float)):
                    failures.append(f"{operator} must be numeric")
                elif expected is not None and ((operator == "min" and value < expected)
                                               or (operator == "max" and value > expected)):
                    failures.append(f"{value} violates {operator}={expected}")
            target = rule.get("target")
            if target is not None:
                tolerance = rule.get("tolerance")
                if not isinstance(target, (int, float)) or not isinstance(tolerance, (int, float)) or tolerance < 0:
                    failures.append("target rules need a numeric target and non-negative tolerance")
                elif not math.isfinite(target) or not math.isfinite(tolerance) or abs(value - target) > tolerance:
                    failures.append(f"{value} differs from {target} by more than {tolerance}")
        checks.append({"name": key, "pass": not failures, "measured": value, "errors": failures})
    return checks


def run_simulation(deck: str | Path, output_dir: str | Path, *, executable: str | None = None,
                   assertions: str | Path | None = None, timeout: float = 120.0) -> dict[str, Any]:
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout must be finite and greater than zero")
    deck = Path(deck).expanduser().resolve()
    output = Path(output_dir).expanduser().resolve()
    if not deck.is_file():
        raise FileNotFoundError(deck)
    output.mkdir(parents=True, exist_ok=True)
    specification = _assertions(Path(assertions).expanduser().resolve() if assertions else None)
    log = output / "ngspice.log"
    if log.resolve() == deck:
        raise ValueError("The log output would overwrite the input deck")
    for reserved in (log, output / "simulation.json", output / "assertions.json"):
        if reserved.exists() and reserved.resolve() == deck:
            raise ValueError("Simulation output would overwrite its input")
    log.unlink(missing_ok=True)
    report: dict[str, Any] = {
        "schema": "schdoc-toolkit/simulation-result/v1", "status": "fail",
        "design_review_status": "not_evaluated", "deck": str(deck),
        "deck_sha256": hashlib.sha256(deck.read_bytes()).hexdigest(),
        "measurements": {}, "checks": [], "diagnostics": [],
        "limitations": ["Passing checks cover only this independently supplied deck and its models/stimuli.",
                        "Convergence and numeric assertions do not prove device fidelity, ratings, timing, layout, safety or hardware performance."],
    }
    started = time.monotonic()
    try:
        engine = find_executable(executable)
        version = subprocess.run([str(engine), "--version"], capture_output=True, timeout=15, check=False)
        report["engine"] = {"executable": str(engine),
                            "version": (version.stdout + version.stderr).decode("utf-8", errors="replace").strip()[:2000]}
        completed = subprocess.run([str(engine), "-b", "-o", str(log), str(deck)],
                                   cwd=deck.parent, capture_output=True, timeout=timeout, check=False)
        report["returncode"] = completed.returncode
        (output / "stdout.txt").write_bytes(completed.stdout)
        (output / "stderr.txt").write_bytes(completed.stderr)
    except subprocess.TimeoutExpired:
        report["diagnostics"].append({"code": "NGSPICE_TIMEOUT", "timeout_seconds": timeout})
    except (OSError, FileNotFoundError) as exc:
        report["diagnostics"].append({"code": "NGSPICE_EXECUTION_ERROR", "message": str(exc)})
    report["duration_ms"] = round((time.monotonic() - started) * 1000, 3)
    text = log.read_text(encoding="utf-8", errors="replace") if log.is_file() else ""
    report["fatal_patterns"] = [pattern for pattern in FAILURE_PATTERNS
                                if re.search(pattern, text, re.IGNORECASE | re.MULTILINE)]
    report["measurements"] = extract_measurements(text)
    report["checks"] = evaluate(report["measurements"], specification)
    if not specification.get("measurements"):
        report["diagnostics"].append({"code": "NO_NUMERIC_ASSERTIONS",
                                      "message": "Only execution and convergence signatures were screened."})
    report["status"] = "pass" if (report.get("returncode") == 0 and not report["fatal_patterns"]
                                  and not report["diagnostics"] and all(c["pass"] for c in report["checks"])) else "fail"
    (output / "assertions.json").write_text(json.dumps(report["checks"], indent=2) + "\n", encoding="utf-8")
    (output / "simulation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report
