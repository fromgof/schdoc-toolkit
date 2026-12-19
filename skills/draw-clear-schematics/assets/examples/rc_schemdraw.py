#!/usr/bin/env python3
"""Generate a simple RC low-pass concept schematic with SchemDraw."""

import argparse
from pathlib import Path

import schemdraw
import schemdraw.elements as elm
from schemdraw.backends import svg as svg_backend


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", help="output .svg or .png path")
    parser.add_argument("--dpi", type=int, default=200)
    args = parser.parse_args()
    output = Path(args.output)
    if output.suffix.lower() not in {".svg", ".png"}:
        parser.error("output must end in .svg or .png")
    output.parent.mkdir(parents=True, exist_ok=True)

    canvas = "svg" if output.suffix.lower() == ".svg" else "matplotlib"
    if canvas == "svg":
        # Keep labels searchable for audit_svg.py. Recipients need the same font.
        svg_backend.config.text = "text"
    with schemdraw.Drawing(show=False, canvas=canvas) as drawing:
        drawing.config(unit=3, fontsize=14)
        drawing += elm.SourceV().up().label("V1\n5 V")
        drawing += elm.Resistor().right().label("R1\n1 kΩ")
        drawing += elm.Capacitor().down().label("C1\n100 nF", loc="right")
        drawing += elm.Line().left()
        drawing += elm.Ground()
        drawing.save(str(output), transparent=False, dpi=args.dpi)
    print(output.resolve())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
