#!/usr/bin/env python3
"""Screen SVG text and marked wire geometry; this is not an electrical ERC."""

import argparse
import json
import math
from pathlib import Path
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET

NUMBER = re.compile(r"[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?")
WIRE_CLASS = re.compile(r"(?:^|\s)(?:wire|net|route)(?:[\s_-]|$)")


class AuditError(ValueError):
    """Raised for an unreadable or unsupported SVG."""


def local_name(tag):
    return tag.rsplit("}", 1)[-1]


def number(value, default=None):
    match = NUMBER.search(value or "")
    return float(match.group()) if match else default


def normalized_text(element):
    return " ".join("".join(element.itertext()).split())


def style_map(element):
    result = {}
    for declaration in element.get("style", "").split(";"):
        if ":" in declaration:
            key, value = declaration.split(":", 1)
            result[key.strip()] = value.strip()
    return result


def get_view_box(root):
    raw = root.get("viewBox", "")
    values = [float(value) for value in NUMBER.findall(raw)]
    if len(values) == 4 and values[2] > 0 and values[3] > 0:
        return values
    width = number(root.get("width"))
    height = number(root.get("height"))
    if width and height and width > 0 and height > 0:
        return [0.0, 0.0, width, height]
    raise AuditError("SVG needs a valid viewBox or numeric width and height")


def estimated_width(text, font_size):
    units = 0.0
    for char in text:
        if char.isspace():
            units += 0.33
        elif unicodedata.east_asian_width(char) in {"W", "F"}:
            units += 1.0
        elif char.isupper() or char.isdigit():
            units += 0.64
        else:
            units += 0.56
    return max(units * font_size, 0.1 * font_size)


def text_inventory(root):
    inventory = []

    def add_item(text, x, y, font, anchor):
        if not text:
            return
        width = estimated_width(text, font)
        left = x
        if anchor == "middle":
            left -= width / 2
        elif anchor == "end":
            left -= width
        box = [left, y - 0.80 * font, left + width, y + 0.20 * font]
        inventory.append(
            {"text": text, "x": x, "y": y, "font_size": font, "bbox": box}
        )

    def visit(element, inherited_font):
        style = style_map(element)
        font = number(
            element.get("font-size") or style.get("font-size"), inherited_font
        )
        if local_name(element.tag) == "text":
            x = number(element.get("x"), 0.0)
            y = number(element.get("y"), 0.0)
            anchor = element.get("text-anchor") or style.get("text-anchor", "start")
            spans = [child for child in element if local_name(child.tag) == "tspan"]
            if not spans:
                add_item(normalized_text(element), x, y, font, anchor)
            else:
                if element.text and element.text.strip():
                    add_item(" ".join(element.text.split()), x, y, font, anchor)
                current_x, current_y = x, y
                for span in spans:
                    span_style = style_map(span)
                    span_font = number(
                        span.get("font-size") or span_style.get("font-size"), font
                    )
                    current_x = number(span.get("x"), current_x)
                    current_y = number(span.get("y"), current_y)
                    current_x += number(span.get("dx"), 0.0)
                    current_y += number(span.get("dy"), 0.0)
                    span_anchor = (
                        span.get("text-anchor") or span_style.get("text-anchor") or anchor
                    )
                    add_item(
                        normalized_text(span), current_x, current_y, span_font, span_anchor
                    )
            return
        for child in element:
            visit(child, font)

    visit(root, 16.0)
    return inventory


def overlap_area(first, second):
    width = max(0.0, min(first[2], second[2]) - max(first[0], second[0]))
    height = max(0.0, min(first[3], second[3]) - max(first[1], second[1]))
    return width * height


def path_segments(data):
    """Extract straight M/L/H/V segments; curves intentionally remain unverified."""
    segments = []
    current = None
    start = None
    for match in re.finditer(r"([MmLlHhVvZz])([^A-Za-z]*)", data or ""):
        command = match.group(1)
        values = [float(value) for value in NUMBER.findall(match.group(2))]
        relative = command.islower()
        kind = command.upper()
        if kind in {"M", "L"}:
            if len(values) % 2:
                continue
            points = []
            for index in range(0, len(values), 2):
                x, y = values[index : index + 2]
                if relative and current:
                    x += current[0]
                    y += current[1]
                points.append((x, y))
            if kind == "M" and points:
                current = points[0]
                start = current
                points = points[1:]
            for point in points:
                if current:
                    segments.append((current, point))
                current = point
        elif kind in {"H", "V"} and current:
            for value in values:
                if kind == "H":
                    point = (current[0] + value if relative else value, current[1])
                else:
                    point = (current[0], current[1] + value if relative else value)
                segments.append((current, point))
                current = point
        elif kind == "Z" and current and start:
            segments.append((current, start))
            current = start
    return segments


def polyline_segments(data):
    values = [float(value) for value in NUMBER.findall(data or "")]
    if len(values) % 2:
        values = values[:-1]
    points = list(zip(values[0::2], values[1::2]))
    return list(zip(points, points[1:]))


def diagonal_findings(root, minimum_length):
    findings = []

    def visit(element, wire_context):
        classes = element.get("class", "")
        marked = wire_context or "data-net" in element.attrib or bool(
            WIRE_CLASS.search(classes)
        )
        tag = local_name(element.tag)
        segments = []
        if marked and tag == "line":
            try:
                start = (float(element.get("x1", "0")), float(element.get("y1", "0")))
                end = (float(element.get("x2", "0")), float(element.get("y2", "0")))
                segments = [(start, end)]
            except ValueError:
                segments = []
        elif marked and tag == "path":
            segments = path_segments(element.get("d", ""))
        elif marked and tag in {"polyline", "polygon"}:
            segments = polyline_segments(element.get("points", ""))
            if tag == "polygon" and segments:
                points = [float(value) for value in NUMBER.findall(element.get("points", ""))]
                pairs = list(zip(points[0::2], points[1::2]))
                if len(pairs) > 2 and len(pairs[0]) == 2 and len(pairs[-1]) == 2:
                    segments.append((pairs[-1], pairs[0]))
        for start, end in segments:
            dx = end[0] - start[0]
            dy = end[1] - start[1]
            length = math.hypot(dx, dy)
            if abs(dx) > 1e-6 and abs(dy) > 1e-6 and length >= minimum_length:
                findings.append(
                    {
                        "code": "diagonal-wire",
                        "severity": "warning",
                        "message": (
                            f"marked {tag} has diagonal length {length:.2f}: "
                            f"{start} -> {end}; class={classes!r}, data-net={element.get('data-net')!r}"
                        ),
                    }
                )
        for child in element:
            visit(child, marked)

    visit(root, False)
    return findings


def audit_file(path, expected_text=(), diagonal_min_length=40.0):
    source = Path(path)
    try:
        root = ET.parse(source).getroot()
    except (OSError, ET.ParseError) as exc:
        raise AuditError(str(exc)) from exc
    if local_name(root.tag) != "svg":
        raise AuditError("root element is not svg")
    view_box = get_view_box(root)
    texts = text_inventory(root)
    findings = []

    expectations = list(dict.fromkeys(expected_text))
    all_text = "\n".join(item["text"] for item in texts)
    for expected in expectations:
        if expected not in all_text:
            findings.append(
                {
                    "code": "missing-text",
                    "severity": "error",
                    "message": f"expected text not found: {expected!r}",
                }
            )

    min_x, min_y, width, height = view_box
    max_x, max_y = min_x + width, min_y + height
    for item in texts:
        box = item["bbox"]
        if box[0] < min_x - 0.5 or box[1] < min_y - 0.5 or box[2] > max_x + 0.5 or box[3] > max_y + 0.5:
            findings.append(
                {
                    "code": "text-out-of-bounds",
                    "severity": "error",
                    "message": f"estimated text box exceeds viewBox: {item['text']!r} {box}",
                }
            )
    for index, first in enumerate(texts):
        for second in texts[index + 1 :]:
            area = overlap_area(first["bbox"], second["bbox"])
            smaller = min(
                (first["bbox"][2] - first["bbox"][0]) * (first["bbox"][3] - first["bbox"][1]),
                (second["bbox"][2] - second["bbox"][0]) * (second["bbox"][3] - second["bbox"][1]),
            )
            if smaller > 0 and area / smaller > 0.08:
                findings.append(
                    {
                        "code": "text-overlap",
                        "severity": "error",
                        "message": f"estimated text overlap: {first['text']!r} / {second['text']!r}",
                    }
                )

    findings.extend(diagonal_findings(root, diagonal_min_length))
    if not texts and expectations:
        findings.append(
            {
                "code": "text-as-path-possible",
                "severity": "warning",
                "message": "no SVG text nodes found; outlined/path text cannot pass text-presence verification",
            }
        )
    errors = sum(item["severity"] == "error" for item in findings)
    warnings = sum(item["severity"] == "warning" for item in findings)
    return {
        "file": str(source),
        "viewBox": view_box,
        "text_count": len(texts),
        "texts": texts,
        "findings": findings,
        "summary": {"errors": errors, "warnings": warnings},
        "passed": errors == 0,
        "limitations": [
            "Text boxes are estimates; inspect the rendered image and native-resolution crops.",
            "SVG geometry and junction dots do not prove electrical connectivity.",
            "Only marked wire/net/route geometry and straight M/L/H/V path segments are screened.",
        ],
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("svg")
    parser.add_argument("--expect-text", action="append", default=[])
    parser.add_argument("--diagonal-min-length", type=float, default=40.0)
    parser.add_argument("--report", help="optional JSON report path")
    args = parser.parse_args(argv)
    try:
        report = audit_file(args.svg, args.expect_text, args.diagonal_min_length)
        payload = json.dumps(report, ensure_ascii=False, indent=2)
        if args.report:
            destination = Path(args.report)
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(payload + "\n", encoding="utf-8")
        print(payload)
        return 0 if report["passed"] else 1
    except (AuditError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
