"""Private test data only. No sockets, real user identities or Bluetooth input."""

import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ipad_control import message as m
from ipad_control.tablet import Stop


class Picture:
    def __init__(self, changed=0):
        self.difference = changed

    def changed(self, other, *args, **kwargs):
        return other.difference


class Fake:
    epoch = ("fake", 0, 0, None)
    serial = 2
    source = "dummy"

    def __init__(self):
        self.keys = []
        self.drop = False

    def key(self, key):
        self.keys.append(key)
        if self.drop:
            raise TimeoutError()

    def image(self):
        return Picture(0.34)

    def ocr(self, box):
        return []

    def check(self):
        pass


class SendTests(unittest.TestCase):
    recipient = "Demo"
    text = "Hi 42"

    def setUp(self):
        self.d = Fake()
        self.queue = m.Drafts()
        self.addCleanup(self.queue.discard)

        def stub(name, **kw):
            p = patch.object(m, name, **kw)
            self.addCleanup(p.stop)
            return p.start()

        self.verified = stub("validate_draft", return_value=Picture())
        self.outgoing = stub("bubble", return_value=False)
        self.title = stub("title_matches", return_value=True)
        stub("time", new=SimpleNamespace(sleep=lambda t: None, monotonic=time.monotonic))

    def prepare(self):
        return self.queue.prepare(self.d, self.recipient, self.text)["ticket"]

    def send(self, t, recipient=None, text=None):
        return self.queue.send(self.d, recipient or self.recipient, text or self.text, t)

    def test_accepted_once(self):
        t = self.prepare()
        self.outgoing.side_effect = [False, True]
        self.assertTrue(self.send(t)["outgoing_bubble_verified"])
        self.assertRaises(Stop, self.send, t)
        self.assertEqual(self.d.keys, ["return"])

    def test_reject_recent_repeat(self):
        self.outgoing.return_value = True
        self.assertRaises(Stop, self.prepare)
        self.assertFalse(self.d.keys)

    def test_duplicate_appearing_after_preparation_consumes_ticket_without_input(self):
        t = self.prepare()
        self.outgoing.return_value = True
        self.assertRaises(Stop, self.send, t)
        self.outgoing.return_value = False
        self.assertRaises(Stop, self.send, t)
        self.assertFalse(self.d.keys)

    def test_network_or_keyboard_failure_never_retried(self):
        t = self.prepare()
        self.d.drop = True
        with self.assertRaisesRegex(Stop, "禁止自动重发"):
            self.send(t)
        self.assertRaises(Stop, self.send, t)
        self.assertEqual(self.d.keys, ["return"])

    def test_missed_bubble_never_retried(self):
        t = self.prepare()
        self.assertRaisesRegex(Stop, "禁止自动重发", self.send, t)
        self.assertRaises(Stop, self.send, t)
        self.assertEqual(self.d.keys, ["return"])

    def test_reject_changed_epoch_source_serial_expiry_or_replaced_ticket(self):
        for k, val in (
            ("epoch", "other"),
            ("serial", 9),
            ("source", "new"),
            ("expires", time.monotonic() - 1),
        ):
            with self.subTest(k=k):
                t = self.prepare()
                setattr(self.queue.slot, k, val)
                self.assertRaises(Stop, self.send, t)
        old = self.prepare()
        self.prepare()
        self.assertRaises(Stop, self.send, old)
        self.assertFalse(self.d.keys)

    def test_second_channel_cannot_spend_ticket(self):
        t = self.prepare()
        with self.assertRaises(Stop):
            m.Drafts().send(self.d, self.recipient, self.text, t)
        self.assertFalse(self.d.keys)

    def test_different_arguments_consume_ticket(self):
        for new in ({"text": "hi 42"}, {"text": "Hi 43"}, {"recipient": "Demo 2"}):
            t = self.prepare()
            self.assertRaises(Stop, self.send, t, **new)
            self.assertRaises(Stop, self.send, t)
        self.assertFalse(self.d.keys)

    def test_screen_changed_or_title_unverified(self):
        t = self.prepare()
        self.verified.return_value = Picture(0.15)
        self.assertRaises(Stop, self.send, t)
        t = self.prepare()
        self.verified.side_effect = Stop("title")
        self.assertRaises(Stop, self.send, t)
        self.assertFalse(self.d.keys)

    def test_after_return_wrong_title_is_uncertain(self):
        t = self.prepare()
        self.title.return_value = False
        self.assertRaisesRegex(Stop, "禁止自动重发", self.send, t)
        self.assertEqual(self.d.keys, ["return"])

    def test_basic_text_constraints(self):
        for value in (
            "",
            None,
            " ",
            " hi",
            "a\nb",
            "a\rb",
            "a\tb",
            "a\u202eb",
            "a  b",
            "z" * 41,
            "你" * 21,
        ):
            self.assertRaises(Stop, m.validate_message, "Example", value)
        m.validate_message("Example", "meet at 9")
        row = {"text": "Hi 42", "confidence": 0.5, "x": 625, "y": 1030, "width": 93, "height": 31}
        self.assertTrue(m.exact([row], "Hi 42"))
        for bad in ("HI 42", "Hi42", "Hi 42 ", "Hi 4"):
            self.assertFalse(m.exact([row], bad))
        self.assertFalse(m.exact([row, row], "Hi 42"))
