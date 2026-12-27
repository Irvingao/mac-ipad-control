"""Synthetic pixels only. Use generated PNGs to exercise ImageIO on macOS."""

import base64
import ctypes
import math
import struct
import sys
import unittest
import zlib
from types import SimpleNamespace

from ipad_control import vision as v
from ipad_control.pointer import Tracker, bound_region, guard_scene, infer_motion, pulse
from ipad_control.server import visible_label
from ipad_control.tablet import Stop


def solid(w, h, color):
    def chunk(name, payload):
        return (
            struct.pack(">I", len(payload))
            + name
            + payload
            + struct.pack(">I", zlib.crc32(name + payload))
        )

    content = zlib.compress((b"\0" + bytes(color) * w) * h)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", content)
        + chunk(b"IEND", b"")
    )
    return dict(width=w, height=h, imageWidth=w, imageHeight=h, data=base64.b64encode(png))


@unittest.skipUnless(sys.platform == "darwin", "requires macOS ImageIO")
class PixelTests(unittest.TestCase):
    def test_decode_dimensions_regions(self):
        black = v.Frame(solid(82, 66, (0, 0, 0)))
        green = v.Frame(solid(82, 66, (0, 230, 80)))
        self.assertEqual(black.changed(green), 1)
        self.assertEqual(black.changed(black), 0)
        self.assertEqual(green.green((0, 0, 82, 66)), 41 * 33)
        self.assertEqual(green.green((2, 4, 10, 12)), 16)
        self.assertEqual(black.green((0, 0, 82, 66)), 0)
        self.assertRaises(ValueError, green.changed, v.Frame(solid(83, 66, (0, 0, 0))))
        self.assertEqual(black.blobs(green, black), [])
        self.assertEqual(len(green.blobs(black, black)), 1)
        self.assertEqual(black.changed(black, (0, 0, 0, 10)), 1.0)

    def test_high_brightness_cannot_overflow_int32(self):
        n = 2048 * 2048
        dark = ctypes.create_string_buffer(n * 4)
        white = ctypes.create_string_buffer(n * 4)
        ctypes.memset(white, 255, n * 4)
        result = (v.Shape * 1)()
        self.assertEqual(v.pixels().changes(dark, white, None, 2048, 2048, 30, result, 1), 1)
        self.assertEqual(result[0].light, n * 765)
        self.assertEqual(result[0].n, n)
        self.assertEqual(result[0].inside + result[0].ring, n)

    def test_malformed_inputs(self):
        data = solid(40, 32, (25, 66, 77))
        for edit in (
            {"imageWidth": 0},
            {"imageHeight": 4200},
            {"imageWidth": 38},
            {"data": b"!!!"},
            {"imageWidth": True},
        ):
            self.assertRaises(ValueError, v.Frame, {**data, **edit})
        self.assertEqual(v.pixels().changes(None, None, None, 1, 1, 10, None, 1), -1)
        self.assertEqual(v.pixels().fraction_changed(None, None, 0, 0, 0, 0, 0, 0, 5), 1)

    def test_synthetic_pointer_motion(self):
        def make(x):
            base = v.Frame(solid(320, 220, (251, 251, 251)))
            for i in range(x - 8, x + 8):
                for j in range(42, 58):
                    if math.dist((i + 0.5, j + 0.5), (x, 50)) < 8:
                        k = 4 * (j * base.w + i)
                        base.buf_view[k : k + 3] = bytes([122] * 3)
            return base

        older, newer = make(32), make(72)
        self.assertEqual(infer_motion((37, 0), older, newer).point, (144, 100))
        self.assertEqual(infer_motion((37, 0), older, newer, (64, 100)).point, (144, 100))
        self.assertIsNone(infer_motion((0, 50), older, newer, (64, 100)))
        self.assertIsNone(infer_motion((37, 0), newer, newer))


class GeometryTests(unittest.TestCase):
    def test_pulses_have_correct_direction_and_bounds(self):
        for dx in range(-1800, 1801, 113):
            for dy in range(-1300, 1301, 97):
                x, y = pulse((dx, dy))
                self.assertLessEqual(max(abs(x), abs(y)), 89)
                self.assertGreater(x * dx + y * dy, 0)
        self.assertEqual(pulse((0, 0)), (0, 0))
        self.assertEqual(bound_region((100, 50), (0, 49), 10, 9), (0, 40, 10, 50))

    def test_offsets_exclude_pinned_and_ambiguous_labels(self):
        def row(text, y):
            return dict(text=text, x=70, y=y)

        names = ["pinned", "pinned2", "name", "name", "first", "second"]
        a = [row(s, 130 + 100 * i) for i, s in enumerate(names)]
        b = [{**r, "y": r["y"] if i < 2 else r["y"] - 135} for i, r in enumerate(a)]
        self.assertEqual(v.offset(a, b, (0, 0, 600, 900)), (2, -135))
        b[-1]["y"] += 270
        self.assertEqual(v.offset(a, b, (0, 0, 600, 900)), (0, None))
        self.assertEqual(v.offset(a, a, (0, 0, 600, 900)), (4, 0))

    def test_text_collision_including_faint_hit(self):
        row = dict(text="Label", x=42, y=50, width=42, height=22, confidence=0.8)
        device = SimpleNamespace(ocr=lambda _: [row])
        self.assertEqual(visible_label(device, dict(text="Label"))[0], (63, 61))
        self.assertRaises(
            Stop, visible_label, device, dict(text="Label", region=[50, 30, 255, 140])
        )
        device.ocr = lambda _: [row, {**row, "confidence": 0.25}]
        self.assertRaises(Stop, visible_label, device, dict(text="Label"))

    def test_click_cannot_change_target_or_be_replayed(self):
        f = SimpleNamespace(size=(1600, 1200), changed=lambda *a, **k: 0)
        d = SimpleNamespace(image=lambda: f, check=lambda: None)
        t = Tracker(d, f)
        t.approach = f
        t.verified = SimpleNamespace(proof="measured-cursor", frame=f)
        t.held = True
        t.locked_goal = (50, 80)
        self.assertRaises(Stop, t.verify_last, (60, 80))
        t.verify_last((50, 80))
        self.assertRaises(Stop, t.verify_last, (50, 80))

    def test_scene_change_stops(self):
        a = SimpleNamespace(size=(1600, 1200), changed=lambda *a, **kw: 0.1)
        self.assertRaises(Stop, guard_scene, a, a)
