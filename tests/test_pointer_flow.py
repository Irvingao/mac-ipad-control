"""Exercise the feedback loop, including withheld clicks, without a display."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ipad_control import pointer as ptr
from ipad_control.tablet import Stop


class Frame:
    width, height = 1600, 1200
    size = (1600, 1200)

    def __init__(self, extent=0):
        self.extent = extent

    def changed(self, other, *args, **kwargs):
        return other.extent

    def blobs(self, *args, **kwargs):
        return []


class Device:
    def __init__(self):
        self.now = Frame()
        self.calls = []
        self.offset = 0

    def image(self):
        return self.now

    def check(self):
        pass

    def relative(self, x, y):
        self.calls.append(("motion", x, y))

    def at(self, x, y, click=False):
        self.calls.append(("click" if click else "hover", x, y))
        if click:
            self.now = Frame(0.22)

    def wheel(self, direction, steps):
        self.calls.append(("wheel", direction, steps))
        self.offset = 80 if direction == "up" else -80

    def ocr(self, area):
        return [
            {"text": "Private" + str(i), "x": 410, "y": h + self.offset}
            for i, h in enumerate((280, 390, 580))
        ]


class Flow(unittest.TestCase):
    goal = (400, 720)

    def setUp(self):
        self.device = Device()
        self.t = ptr.Tracker(self.device, self.device.image())
        p = patch("time.sleep")
        p.start()
        self.addCleanup(p.stop)

    def acquire(self, widget=None):
        def p(x, y):
            return SimpleNamespace(point=(x, y), cursor=True)

        with patch.object(ptr, "infer_motion", side_effect=[p(400, 552), p(402, 716)]):
            return self.t.hold(self.goal, 10, widget)

    def test_click_measures_and_sends_once(self):
        landed = self.acquire()
        self.assertEqual(landed.proof, "measured-cursor")
        self.assertFalse(any(c[0] == "click" for c in self.device.calls))
        result = self.t.click(self.goal)
        self.assertEqual(result["count"], 1)
        self.assertTrue(result["clicked"])
        self.assertGreater(result["changed_fraction"], 0.2)
        self.assertRaises(Stop, self.t.click, self.goal)
        self.assertEqual(sum(c[0] == "click" for c in self.device.calls), 1)

    def test_snap_to_tab(self):
        landed = self.acquire(lambda a, b, c: True)
        self.assertEqual(landed.proof, "validated-tab-hover")
        self.assertEqual(landed.point, self.goal)
        self.assertEqual(self.t.click(self.goal)["count"], 1)

    def test_click_if_changed_is_vetoed(self):
        self.acquire()
        self.device.now = Frame(0.18)
        self.assertRaises(Stop, self.t.click, self.goal)
        self.assertFalse(any(c[0] == "click" for c in self.device.calls))

    def test_scroll_anonymous_feedback(self):
        self.acquire()
        r = self.t.scroll(self.goal, "down", 2, (0, 12, 600, 1042))
        self.assertEqual(r["content_delta_y"], -80)
        self.assertTrue(r["direction_confirmed"])
        self.assertNotIn("Private", repr(r))
        self.assertRaises(Stop, self.t.scroll, self.goal, "up", 1, (0, 12, 600, 1042))

    def test_unseen_pointer_never_clicks(self):
        self.assertRaises(Stop, self.t.hold, self.goal)
        self.assertTrue(all(c[0] == "motion" for c in self.device.calls))
        self.assertRaises(Stop, self.t.hold, (0, 0))
        self.assertRaises(Stop, self.t.click, self.goal)

    def test_icon_hover_requires_specific_geometry(self):
        new = Frame()
        old = Frame()
        old.changed = lambda *args, **kwargs: 0.26
        new.blobs = lambda *args, **kwargs: [SimpleNamespace(x=400, y=720, w=126, h=118, fill=0.37)]
        self.assertTrue(self.t.icon_hover(old, new, self.goal, 130))
        self.assertFalse(self.t.icon_hover(old, new, (440, 690), 130))
        self.assertFalse(self.t.icon_hover(old, new, self.goal, 30))
