"""Generated fixtures. Never access real device state or the user's launch directory."""

import copy
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ipad_control import channel as ch
from ipad_control.tablet import Stop, Tablet, exclusive


def write(path, record):
    path.write_text(json.dumps(record))
    path.chmod(0o600)


def profile():
    address = "02:00:00:00:00:01"
    tag = "a" * 64
    identifier = hashlib.sha256(("ipaduse-device-v1\n020000000001\n" + tag).encode()).hexdigest()[
        :24
    ]
    return dict(
        wire="ipad", family="ipad", name="Demo tablet", id=identifier, address=address, usbID=tag
    )


def hid():
    return dict(
        codexPointerVersion=1,
        codexPointerEpoch="epoch",
        controlCID=0,
        interruptCID=0,
        hostHeld=False,
        backend="classic_hid",
        state="ready",
        connected=True,
        control=True,
        interrupt=True,
        inputReports=8,
    )


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.p = Path(tmp.name)
        self.d = profile()
        self.bind = self.p / "binding.json"
        self.registry = self.p / "registry.json"
        self.peer = self.p / "peer.json"
        write(self.registry, {"devices": [self.d]})
        write(self.peer, self.d)
        write(self.bind, dict(version=1, id=self.d["id"], name=self.d["name"]))
        change = patch.multiple(ch, ROOT=self.p, RUN=self.p, BINDING=self.bind)
        change.start()
        self.addCleanup(change.stop)

    def test_binding_and_tampering(self):
        self.assertEqual(ch.binding().name, "Demo tablet")
        for key, other in (
            ("usbID", "b" * 64),
            ("name", "Changed"),
            ("family", "iphone"),
            ("address", "02:00:00:00:00:00"),
            ("wire", "aux"),
            ("id", "wrong"),
        ):
            modified = {**self.d, key: other}
            write(self.registry, dict(devices=[modified]))
            self.assertRaises(Stop, ch.binding)
            write(self.peer, modified)
            self.assertRaises(Stop, ch.binding)
            write(self.peer, self.d)
        for rows in ([], [self.d, self.d]):
            write(self.registry, dict(devices=rows))
            self.assertRaises(Stop, ch.binding)

    def test_private_binding_and_symlink(self):
        self.bind.chmod(0o644)
        self.assertRaises(Stop, ch.binding)
        self.bind.unlink()
        self.assertRaises(Stop, ch.binding)
        self.bind.symlink_to(self.registry)
        self.assertRaises(Stop, ch.binding)

    def test_lock_excludes_two_clients_and_symlinks(self):
        lock = self.p / "control.lock"
        with exclusive(lock):
            with self.assertRaises(Stop), exclusive(lock):
                pass
        with exclusive(lock):
            pass
        lock.unlink()
        lock.symlink_to(self.registry)
        with self.assertRaises(OSError), exclusive(lock):
            pass
        lock.unlink()
        os.link(self.registry, lock)
        with self.assertRaises(Stop), exclusive(lock):
            pass

    def test_connection_truth_table_and_pause(self):
        target = ch.binding()
        current = dict(
            id=target.id,
            name=target.name,
            family="ipad",
            wired=True,
            paired=True,
            pairingSource="system",
        )
        rows = [dict(devices=[current]), dict(draining=False, paused=False, clients=[]), hid()]
        with patch.object(ch, "request", side_effect=rows):
            self.assertTrue(ch.inspect(target)[0]["channels_ready"])
        for kind, key, value in (
            (0, "paired", False),
            (0, "pairingSource", "old"),
            (0, "wired", False),
            (0, "owner", "another"),
            (0, "checkingInput", True),
            (1, "draining", True),
            (1, "paused", True),
            (1, "clients", ["other"]),
            (2, "control", False),
            (2, "interrupt", False),
            (2, "hostHeld", True),
            (2, "codexPointerVersion", 0),
            (2, "codexPointerEpoch", ""),
            (2, "backend", "other"),
            (2, "controlCID", -1),
        ):
            test = copy.deepcopy(rows)
            (test[0]["devices"][0] if kind == 0 else test[kind])[key] = value
            with self.subTest(key=key), patch.object(ch, "request", side_effect=test):
                self.assertFalse(ch.inspect(target)[0]["channels_ready"])
        (self.p / "control-paused").touch()
        with patch.object(ch, "request", side_effect=rows):
            self.assertRaises(Stop, ch.check, target)

    def test_raw_keyboard_rejects_controls(self):
        with patch.object(ch, "_exchange") as notify:
            for k in ("cmd+v", "cmd+w", "input", "option+a"):
                self.assertRaises(Stop, ch.keyboard, k)
            for s in ("a\r", "a\n", "\t", "\x00", "a" * 33, "汉字"):
                self.assertRaises(Stop, ch.keyboard, s, literal=True)
            notify.assert_not_called()


class LinkTests(unittest.TestCase):
    def setUp(self):
        self.h = hid()
        self.h["inputReports"] = 0
        for p in (
            patch.object(ch, "binding", return_value=ch.Binding("id", "Demo")),
            patch.object(ch, "check", side_effect=lambda _: dict(self.h)),
            patch("ipad_control.tablet.time.sleep"),
        ):
            p.start()
            self.addCleanup(p.stop)
        self.d = Tablet()
        self.d.size = (1600, 1200)
        self.events = []

    def keyboard(self, value, literal=False):
        self.events.append(value)
        self.h["inputReports"] += 2 * (len(value) if literal else 1)
        return {"device": "ipad", "performed": "type" if literal else "key"}

    def neutral(self):
        self.events.append(None)
        self.h["inputReports"] += 1
        return self.h

    def test_long_text_releases_at_each_boundary(self):
        with (
            patch.object(ch, "keyboard", self.keyboard),
            patch.object(ch, "release_keys", self.neutral),
        ):
            self.d.key("abcdefghijkl", literal=True)
            self.d.key("return")
            self.assertRaises(Stop, self.d.key, "return")
        self.assertEqual(self.events, ["abcd", None, "efgh", None, "ijkl", None, "return", None])
        self.assertEqual(self.d.serial, 30)

    def test_lost_ack_releases_only_no_retry(self):
        def drop(value, literal=False):
            self.keyboard(value, literal)
            raise TimeoutError()

        with patch.object(ch, "keyboard", drop), patch.object(ch, "release_keys", self.neutral):
            self.assertRaises(TimeoutError, self.d.key, "return")
            self.assertRaises(Stop, self.d.key, "return")
        self.assertEqual(self.events, ["return", None])

    def test_disconnect_cannot_release_to_other_target(self):
        def drop(value, literal=False):
            self.keyboard(value, literal)
            self.h["interruptCID"] = 3
            raise TimeoutError()

        with patch.object(ch, "keyboard", drop), patch.object(ch, "release_keys", self.neutral):
            self.assertRaises(TimeoutError, self.d.key, "return")
        self.assertEqual(self.events, ["return"])

    def test_lookalike_restart_and_competing_input(self):
        for key, value in [
            ("controlCID", 4),
            ("lastReconnect", {"at": "changed"}),
            ("inputReports", 1),
        ]:
            old = dict(self.h)
            self.h[key] = value
            self.assertRaises(Stop, self.d.check)
            self.h = old

    def test_capture_and_source_change(self):
        reply = dict(
            deviceID="id",
            family="ipad",
            state="ready",
            sessionRunning=True,
            frameAgeMs=250,
            width=1600,
            height=1200,
            imageWidth=1600,
            imageHeight=1200,
            sourceTag="a",
            mimeType="image/jpeg",
        )
        state = dict(paused=False, draining=False)
        with patch("ipad_control.tablet.request", side_effect=[state, reply]):
            self.d.capture()
        for key, bad in [
            ("sourceTag", "b"),
            ("mimeType", "image/png"),
            ("sessionRunning", 1),
            ("frameAgeMs", -1),
            ("frameAgeMs", 1250),
            ("imageWidth", 1599),
            ("deviceID", "other"),
        ]:
            with patch("ipad_control.tablet.request", side_effect=[state, {**reply, key: bad}]):
                self.assertRaises(Stop, self.d.capture)

    def test_acknowledged_click_is_final(self):
        def ack(op, fields, hid):
            self.assertTrue(hid)
            self.assertEqual(op, "codex_pointer")
            self.h["inputReports"] += 3
            return {**fields, "serial": 3, "reports": 3}

        with patch("ipad_control.tablet.request", ack):
            self.d.at(740, 250, click=True)
            self.assertRaises(Stop, self.d.at, 740, 250, True)
            self.assertRaises(Stop, self.d.wheel, "down", 1)

    def test_no_second_input_after_wrong_ack(self):
        with patch("ipad_control.tablet.request", return_value={"reports": 0}):
            self.assertRaises(Stop, self.d.wheel, "up", 2)
            self.assertRaises(Stop, self.d.wheel, "up", 2)
