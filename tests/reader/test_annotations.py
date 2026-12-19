from __future__ import annotations

import io
import struct
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

from ad_schematic_reader.backend.altium_monkey_backend import _read_sheet_annotations
from ad_schematic_reader.schdoc_annotations import decode_text, read_annotations


class _FakeOle:
    def __init__(self, payload: bytes) -> None:
        self.payload = payload
        self.closed = False

    def openstream(self, name: str) -> io.BytesIO:
        if name != "FileHeader":
            raise KeyError(name)
        return io.BytesIO(self.payload)

    def close(self) -> None:
        self.closed = True


def _file_header(*records: bytes) -> bytes:
    header = b"TestHeader"
    blob = b"\x00".join(records)
    compressed = zlib.compress(blob)
    return (
        struct.pack("<I", len(header))
        + header
        + struct.pack("<I", len(compressed))
        + compressed
    )


class AnnotationTests(unittest.TestCase):
    def test_gbk_and_utf8_annotations_are_decoded(self) -> None:
        payload = _file_header(
            b"|RECORD=1|IndexInSheet=1|",
            b"|RECORD=4|Text=" + "输入电压：24V".encode("gbk") + b"|Location.X=10|Location.Y=20|",
            b"|RECORD=4|Text=%UTF8%" + "输出使能".encode("utf-8") + b"|",
        )
        fake = _FakeOle(payload)
        with patch(
            "ad_schematic_reader.schdoc_annotations.olefile.OleFileIO",
            return_value=fake,
        ):
            annotations = read_annotations(Path("fixture.SchDoc"))

        self.assertTrue(fake.closed)
        self.assertEqual([item["text"] for item in annotations], ["输入电压：24V", "输出使能"])
        self.assertEqual({item["decode_state"] for item in annotations}, {"exact"})
        self.assertEqual(annotations[0]["location"], {"x": 10.0, "y": 20.0})
        self.assertEqual(annotations[1]["record_index"], 2)

    def test_gbk_trailing_pipe_byte_does_not_split_a_field(self) -> None:
        # U+5104 encodes as 83 7C in GBK; 7C is also the ASCII pipe delimiter.
        payload = _file_header(
            b"|RECORD=4|Text=" + "億".encode("gbk") + b"|Location.X=12|"
        )
        with patch(
            "ad_schematic_reader.schdoc_annotations.olefile.OleFileIO",
            return_value=_FakeOle(payload),
        ):
            annotations = read_annotations(Path("fixture.SchDoc"))
        self.assertEqual(annotations[0]["text"], "億")
        self.assertEqual(annotations[0]["location"], {"x": 12.0, "y": 0.0})

    def test_decode_failure_is_explicit(self) -> None:
        text, state = decode_text(b"\xff")
        self.assertEqual(text, "\N{REPLACEMENT CHARACTER}")
        self.assertEqual(state, "replacement")

    def test_backend_adds_sheet_provenance_to_annotations(self) -> None:
        diagnostics = []
        extracted = [
            {
                "record_index": 8,
                "text": "电源输入",
                "location": None,
                "decode_state": "exact",
            }
        ]
        with patch(
            "ad_schematic_reader.backend.altium_monkey_backend.read_annotations",
            return_value=extracted,
        ):
            annotations, state = _read_sheet_annotations(
                Path("Power.SchDoc"), "Power.SchDoc", "sheets/Power.SchDoc", diagnostics
            )
        self.assertEqual(state, "complete")
        self.assertEqual(annotations[0]["source_file"], "sheets/Power.SchDoc")
        self.assertEqual(annotations[0]["id"], "sheet:power.schdoc:annotation:8")
        self.assertEqual(diagnostics, [])

    def test_backend_marks_annotation_failure_unavailable(self) -> None:
        diagnostics = []
        with patch(
            "ad_schematic_reader.backend.altium_monkey_backend.read_annotations",
            side_effect=ValueError("broken"),
        ):
            annotations, state = _read_sheet_annotations(
                Path("Power.SchDoc"), "Power.SchDoc", "Power.SchDoc", diagnostics
            )
        self.assertEqual(annotations, [])
        self.assertEqual(state, "unavailable")
        self.assertEqual(diagnostics[0].code, "ANNOTATION_PARSE_FAILED")

    def test_truncated_header_is_rejected(self) -> None:
        fake = _FakeOle(struct.pack("<I", 100) + b"short")
        with patch(
            "ad_schematic_reader.schdoc_annotations.olefile.OleFileIO",
            return_value=fake,
        ):
            with self.assertRaisesRegex(ValueError, "exceeds the stream"):
                read_annotations(Path("broken.SchDoc"))


if __name__ == "__main__":
    unittest.main()
