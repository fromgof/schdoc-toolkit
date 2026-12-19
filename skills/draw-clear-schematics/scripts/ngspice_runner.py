#!/usr/bin/env python3
"""Run an ngspice deck, preserve its log, and screen convergence/measurements.

Standard library only. This is a screening runner, not proof of electrical
correctness or proof that vendor device behavior has been modeled.
"""

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
FATAL_PATTERNS = [
    r"singular matrix",
    r"iteration limit",
    r"no convergence",
    r"non-convergence",
    r"timestep too small",
    r"simulation interrupted",
    r"analysis failed",
    r"measurement[^\n]*failed",
    r"^error\b",
    r"^fatal\b",
]


def executable_candidates(explicit=None):
    if explicit:
        yield explicit
    env_value = os.environ.get("NGSPICE_BIN")
    if env_value:
        yield env_value
    for name in ("ngspice_con", "ngspice"):
        found = shutil.which(name)
        if found:
            yield found
    if os.name == "nt":
        for root in (Path(os.environ.get("SystemDrive", "C:") + "/"), Path(os.environ.get("ProgramFiles", "C:/Program Files"))):
            for relative in ("Spice64/bin/ngspice_con.exe", "Spice64/bin/ngspice.exe", "ngspice/bin/ngspice_con.exe", "ngspice/bin/ngspice.exe"):
                yield str(root / relative)


def find_executable(explicit=None):
    seen = set()
    for candidate in executable_candidates(explicit):
        expanded = str(Path(candidate).expanduser())
        if expanded in seen:
            continue
        seen.add(expanded)
        direct = Path(expanded)
        if direct.is_file():
            return direct.resolve()
        found = shutil.which(expanded)
        if found:
            return Path(found).resolve()
    raise FileNotFoundError("ngspice not found; pass --ngspice, set NGSPICE_BIN, or add it to PATH")


def get_version(executable):
    try:
        proc = subprocess.run([str(executable), "--version"], capture_output=True, text=True, timeout=20, check=False)
        text = (proc.stdout + proc.stderr).strip()
        match = re.search(r"ngspice-\d+(?:\.\d+)?", text, re.IGNORECASE)
        return match.group(0) if match else (text.splitlines()[0] if text else "unknown")
    except (OSError, subprocess.TimeoutExpired):
        return "unknown"


def extract_measurements(log_text):
    values = {}
    for name, value in re.findall(rf"^\s*([A-Za-z_]\w*)\s*=\s*({NUMBER})\b", log_text, re.MULTILINE):
        number = float(value)
        if math.isfinite(number):
            values[name.lower()] = number
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("deck", help="ngspice .cir/.spice deck")
    parser.add_argument("--ngspice", help="executable path or command; otherwise NGSPICE_BIN/PATH/common paths")
    parser.add_argument("--log", help="log path; default: <deck>.log beside the deck")
    parser.add_argument("--report", help="write the JSON report to this path")
    parser.add_argument("--expect-measure", action="append", default=[], help="required finite .meas result; repeat as needed")
    parser.add_argument("--expect-text", action="append", default=[], help="required literal log text; repeat as needed")
    parser.add_argument("--timeout", type=float, default=120, help="simulation timeout in seconds")
    args = parser.parse_args()

    deck = Path(args.deck).expanduser().resolve()
    if not deck.is_file():
        parser.error(f"deck not found: {deck}")
    log_path = Path(args.log).expanduser().resolve() if args.log else deck.with_suffix(".log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    report = {
        "schema": "draw-clear-schematics/ngspice-runner-v1",
        "deck": str(deck),
        "log": str(log_path),
        "passed": False,
        "screening_only": True,
    }

    try:
        executable = find_executable(args.ngspice)
        report["ngspice_executable"] = str(executable)
        report["ngspice_version"] = get_version(executable)
        with log_path.open("w", encoding="utf-8", newline="\n") as log:
            proc = subprocess.run(
                [str(executable), "-b", deck.name],
                cwd=deck.parent,
                stdout=log,
                stderr=subprocess.STDOUT,
                text=True,
                timeout=args.timeout,
                check=False,
            )
        report["returncode"] = proc.returncode
    except FileNotFoundError as exc:
        report["setup_or_execution_error"] = str(exc)
        report["returncode"] = 2
        executable = None
    except (OSError, subprocess.TimeoutExpired) as exc:
        report["setup_or_execution_error"] = str(exc)
        report["returncode"] = None
        executable = None

    if log_path.is_file():
        text = log_path.read_text(encoding="utf-8", errors="replace")
        report["fatal_patterns_matched"] = [p for p in FATAL_PATTERNS if re.search(p, text, re.IGNORECASE | re.MULTILINE)]
        report["warning_lines"] = [line.strip() for line in text.splitlines() if re.match(r"^\s*(?:warning|note)\b", line, re.IGNORECASE)]
        measurements = extract_measurements(text)
        report["measurements"] = measurements
        expected = [name.lower() for name in args.expect_measure]
        report["missing_or_nonfinite_measurements"] = [name for name in expected if name not in measurements]
        report["missing_expected_text"] = [item for item in args.expect_text if item not in text]
    else:
        report["fatal_patterns_matched"] = []
        report["warning_lines"] = []
        report["measurements"] = {}
        report["missing_or_nonfinite_measurements"] = list(args.expect_measure)
        report["missing_expected_text"] = list(args.expect_text)

    report["passed"] = (
        report.get("returncode") == 0
        and not report["fatal_patterns_matched"]
        and not report["missing_or_nonfinite_measurements"]
        and not report["missing_expected_text"]
    )
    report["limitations"] = [
        "Exit code and log screening do not prove model fidelity or electrical correctness.",
        "Warnings must be reviewed; a clean convergence result does not validate ratings, timing, layout, safety, or hardware performance.",
        "Unless --expect-measure is supplied, successful execution alone is the only simulation gate.",
    ]
    output = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.report:
        report_path = Path(args.report).expanduser().resolve()
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(output, encoding="utf-8")
    sys.stdout.write(output)
    if report["passed"]:
        return 0
    return 2 if report.get("returncode") == 2 else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except FileNotFoundError as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(2)
