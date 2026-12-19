#!/usr/bin/env python3
"""Report drawing libraries and commands without installing anything."""

import importlib.util
import json
import shutil

MODULES = {
    "schemdraw": "SchemDraw electrical schematics",
    "matplotlib": "controlled custom drawing fallback",
    "PIL": "raster image inspection",
    "skidl": "SKiDL parameterized connectivity and KiCad interchange",
}
COMMANDS = {
    "kicad-cli": "KiCad ERC and schematic/symbol export",
    "pdflatex": "TeX engine; CircuiTikZ package still needs separate verification",
    "lualatex": "alternative TeX engine; CircuiTikZ package still needs separate verification",
    "inkscape": "SVG viewing and conversion",
    "dot": "Graphviz block diagrams only",
    "drawio": "draw.io desktop CLI",
    "ngspice_con": "ngspice console simulator for circuit verification",
    "ngspice": "ngspice simulator for circuit verification",
}


def module_available(name):
    try:
        return importlib.util.find_spec(name) is not None
    except (ImportError, ModuleNotFoundError, ValueError):
        return False


def probe_environment():
    modules = {
        name: {"available": module_available(name), "purpose": purpose}
        for name, purpose in MODULES.items()
    }
    commands = {}
    for name, purpose in COMMANDS.items():
        executable = shutil.which(name)
        commands[name] = {
            "available": executable is not None,
            "path": executable,
            "purpose": purpose,
        }
    recommendations = []
    if commands["kicad-cli"]["available"]:
        recommendations.append("Use KiCad for production EDA and run the project's ERC separately.")
    if modules["schemdraw"]["available"]:
        recommendations.append("Use SchemDraw for small/medium electrical concept schematics.")
    elif modules["matplotlib"]["available"]:
        recommendations.append("Use controlled custom drawing only as a fallback; SchemDraw is unavailable.")
    if commands["pdflatex"]["available"] or commands["lualatex"]["available"]:
        recommendations.append("A TeX engine exists; verify the CircuiTikZ package with a minimal compile.")
    if commands["ngspice_con"]["available"] or commands["ngspice"]["available"]:
        recommendations.append("Use ngspice for executable circuit checks; record model fidelity and convergence evidence.")
    if not recommendations:
        recommendations.append("No preferred backend detected; select and install one only in an approved environment.")
    return {"modules": modules, "commands": commands, "recommendations": recommendations}


def main():
    print(json.dumps(probe_environment(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
