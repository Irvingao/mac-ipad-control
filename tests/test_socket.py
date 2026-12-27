"""A throw-away Unix socket in a private directory, never a device controller."""

import json
import os
import plistlib
import socket
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from ipad_control import channel as ch
from ipad_control.tablet import Stop, locked, request, status


@unittest.skipUnless(sys.platform == "darwin", "uses Darwin getpeereid and CLOCK_UPTIME_RAW")
class LocalTransportTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = Path.cwd()
        self.addCleanup(os.chdir, old)
        root = Path(tmp.name)
        base = root / "config"
        app = root / "Bundle.app"
        run = root / "run"
        base.mkdir(mode=0o700)
        (run / "hid").mkdir(parents=True, mode=0o700)
        (app / "Contents/MacOS").mkdir(parents=True, mode=0o700)
        (app / "Contents/MacOS/DeviceUseApp").touch(mode=0o600)
        (app / "Contents/Info.plist").write_bytes(
            plistlib.dumps(
                dict(
                    CFBundleIdentifier="local.codex.ipadcontrol",
                    CFBundleVersion="6",
                    CFBundleShortVersionString="0.1.0",
                )
            )
        )
        p = patch.multiple(ch, BASE=base, APP=app, ROOT=root, RUN=run, LEGACY=root / "legacy")
        p.start()
        self.addCleanup(p.stop)
        ch.setup()
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.addCleanup(self.socket.close)
        self.socket.bind("ipadused.sock")
        os.chmod("ipadused.sock", 0o600)
        self.socket.listen()
        self.socket.settimeout(2)

    def serve(self, reply):
        def once():
            conn, _ = self.socket.accept()
            with conn:
                with conn.makefile("rb") as stream:
                    self.request = json.loads(stream.readline())
                conn.sendall(reply)

        t = threading.Thread(target=once, daemon=True)
        t.start()
        return t

    def test_wire(self):
        t = self.serve(b'{"ok":true,"result":{"paused":false}}\n')
        self.assertEqual(ch.request("control_activity"), {"paused": False})
        t.join(timeout=2)
        self.assertEqual(self.request, dict(op="control_activity", args={}))

    def test_incomplete_and_error(self):
        for raw in [
            b'{"ok":true,"result":{}}',
            b'{"ok":false,"reason":"not included"}\n',
            b'{"ok":true,"result":[]}\n',
        ]:
            t = self.serve(raw)
            with self.assertRaises(Stop) as result:
                ch.request("control_activity")
            self.assertNotIn("not included", str(result.exception))
            t.join(timeout=2)

    def test_wrong_socket_or_private_permissions(self):
        os.chmod("ipadused.sock", 0o666)
        self.assertRaises(Stop, ch.request, "list_devices")
        self.assertRaises(Stop, request, "status", hid=True)

    def test_bound_legacy_lock_and_basic_status(self):
        with (
            patch.object(ch, "binding", return_value=ch.Binding("demo", "Tablet")),
            patch.object(ch, "inspect", return_value=({"channels_ready": True}, {})),
            patch("ipad_control.tablet.Tablet", return_value="held"),
        ):
            self.assertTrue(status()["channels_ready"])
            for paired in (False, True):
                if paired:
                    ch.LEGACY.mkdir(mode=0o700)
                with locked() as d:
                    self.assertEqual(d, "held")
                    with self.assertRaises(Stop), locked():
                        pass
                    self.assertEqual((ch.LEGACY / "control.lock").exists(), paired)

    def test_release_has_no_text_and_no_chord(self):
        with patch.object(ch, "_exchange", return_value={}) as send:
            ch.keyboard("cmd+f")
            ch.keyboard("abc", literal=True)
            ch.release_keys()
            self.assertEqual(
                [c.args[0] for c in send.call_args_list], ["key", "type", "host_verify"]
            )
            self.assertEqual(set(send.call_args.args[1]), {"deadlineUptime"})
        with patch.object(ch, "request", side_effect=socket.timeout()):
            self.assertRaises(Stop, request, "device_tool")
            self.assertRaises(Stop, request, "control_activity")
