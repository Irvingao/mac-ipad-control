"""Offline contract and failure-path tests. These tests never connect to a device."""

import time
import unittest
from unittest.mock import patch

from ipad_control import channel, tablet
from ipad_control import server as c
from ipad_control.pointer import Stop, Tracker
from ipad_control.vision import offset


class Frame:
    size = (1600, 1200)
    shape = (800, 600, 2)

    def __init__(self, amount=0):
        self.amount = amount

    def changed(self, other, *a, **k):
        return other.amount


class Fake:
    source = "dummy"
    epoch = "bound"
    serial = 1
    size = (1600, 1200)

    def capture(self, *a):
        return Frame()

    def image(self):
        return Frame()


class Test(unittest.TestCase):
    def test_exposed_set(self):
        self.assertEqual(
            set(c.MAP),
            {
                "ipad_connection",
                "ipad_screen",
                "ipad_point",
                "ipad_click",
                "ipad_scroll",
                "wechat_contacts",
                "wechat_chats",
                "wechat_file_helper",
                "wechat_prepare",
                "wechat_send",
                "ipad_status",
                "open_wechat",
            },
        )
        for op, args in [
            ("ipad_click", {"x": 9, "y": 9}),
            ("ipad_point", {"x": True, "y": 20, "frame": "a" * 32}),
            ("ipad_scroll", {"direction": "left", "contacts": True}),
            ("ipad_scroll", {"direction": "up", "contacts": True, "steps": 5000}),
            ("ipad_click", {"text": "联系人", "device": "mac"}),
            ("ipad_screen", {"region": [9, 9, 3, 3]}),
            ("ipad_click", {"frame": "a" * 32, "x": 435, "y": 12, "text": "go"}),
            ("ipad_click", {"text": " "}),
            ("ipad_click", {"text": "xx", "count": 2}),
            ("ipad_click", {"x": 2, "y": -90, "frame": "a" * 32}),
            ("ipad_scroll", {"direction": "up", "contacts": True, "text": "go"}),
            ("send", {"text": "never"}),
        ]:
            with self.subTest(op=op, args=args):
                self.assertRaises(Stop, c.validate_args, op, args)

    def test_no_raw_input_or_other_devices(self):
        for op, fields, hid in [
            ("key", {"key": "return"}, True),
            ("type", {"text": "a"}, True),
            ("move", {}, True),
            ("device_tool", {"device": "mac", "tool": "screenshot"}, False),
            ("device_tool", {"device": "demo", "tool": "type"}, False),
        ]:
            self.assertRaises(Stop, channel.request, op, fields, hid)

    def test_valid_inputs(self):
        for op, args in [
            ("ipad_click", {"text": "通讯录", "region": [0, 1110, 532, 1200]}),
            ("ipad_click", {"x": 20, "y": 90, "frame": "x" * 32}),
            ("wechat_contacts", {}),
            ("ipad_scroll", {"direction": "down", "contacts": True}),
            ("ipad_point", {"text": "文件"}),
        ]:
            c.validate_args(op, args)

    def test_frame_one_use(self):
        latest = c.Latest()
        d = Fake()
        try:
            with patch.object(c, "Frame", lambda o: o):
                t = latest.hold(d, None, Frame())
                self.assertIsInstance(latest.claim(d, t, 10, 20), Frame)
                self.assertRaises(Stop, latest.claim, d, t, 10, 20)
                t = latest.hold(d, None, Frame())
                d.serial += 1
                self.assertRaises(Stop, latest.claim, d, t, 10, 20)
                t = latest.hold(d, None, Frame())
                d.epoch = "new host"
                self.assertRaises(Stop, latest.claim, d, t, 10, 20)
                t = latest.hold(d, [100, 400, 300, 700], Frame())
                self.assertRaises(Stop, latest.claim, d, t, 20, 420)
                t = latest.hold(d, None, Frame())
                latest.slot = (t, time.monotonic() - 125, *latest.slot[2:])
                self.assertRaises(Stop, latest.claim, d, t, 20, 400)
                t = latest.hold(d, None, Frame())
                d.capture = lambda *q: Frame(0.33)
                self.assertRaises(Stop, latest.claim, d, t, 20, 400)
        finally:
            latest.discard()

    def test_no_click_without_proof(self):
        t = Tracker(Fake(), Frame())
        self.assertRaises(Stop, t.click, (95, 95))
        self.assertRaises(Stop, t.safe, Frame(), Frame(0.5), (95, 95))

    def test_rotation_lock_usb_identity(self):
        d = tablet.Tablet.__new__(tablet.Tablet)
        d.size = (1600, 1200)
        d.source = "fake"
        d.target = channel.Binding("demo", "tablet")
        f = dict(
            width=1600,
            height=1200,
            sourceTag="fake",
            imageWidth=1600,
            imageHeight=1200,
            mimeType="image/jpeg",
            deviceID="demo",
            family="ipad",
            state="ready",
            sessionRunning=True,
            frameAgeMs=0,
        )
        for changes in [
            dict(state="locked"),
            dict(frameAgeMs=1600),
            dict(sessionRunning=False),
            dict(family="iphone"),
            dict(deviceID="elsewhere"),
            dict(width=1200, height=1600),
            dict(width=1024, height=768),
        ]:
            with patch.object(
                tablet,
                "request",
                side_effect=[{"paused": False, "draining": False}, {**f, **changes}],
            ):
                self.assertRaises(Stop, d.capture)
        with patch.object(tablet, "request", return_value={"paused": True}):
            self.assertRaises(Stop, d.capture)

    def test_serial_interlock(self):
        d = tablet.Tablet.__new__(tablet.Tablet)
        d.started = time.monotonic()
        d.epoch = ("old", 0, 0, None)
        d.serial = 1
        d.target = channel.Binding("demo", "tablet")
        for epoch, serial in [("new", 1), ("old", 2)]:
            st = dict(
                controlCID=0,
                interruptCID=0,
                codexPointerVersion=1,
                codexPointerEpoch=epoch,
                inputReports=serial,
            )
            with patch.object(channel, "check", return_value=st):
                self.assertRaises(Stop, d.check)

    def test_anonymous_displacement(self):
        def rows(delta):
            return [{"text": str(100 + i), "x": 60, "y": 120 + i * 102 + delta} for i in range(6)]

        self.assertEqual(offset(rows(0), rows(-100), (0, 10, 400, 800)), (6, -100))
        self.assertEqual(offset(rows(-100), rows(0), (0, 10, 400, 800)), (6, 100))
        self.assertEqual(offset([], [], (0, 10, 400, 800)), (0, None))


if __name__ == "__main__":
    unittest.main()
