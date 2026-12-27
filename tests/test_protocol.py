"""End-to-end stdio protocol tests with no real hardware."""

import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from ipad_control import server as api
from ipad_control.channel import Stop


class StdioTests(unittest.TestCase):
    def call(self, *requests, compat=False):
        method = "from ipad_control.server import main; main(" + str(compat) + ")"
        data = b"".join(
            (item if isinstance(item, bytes) else json.dumps(item).encode()) + b"\n"
            for item in requests
        )
        src = str(Path(__file__).resolve().parents[1] / "src")
        result = subprocess.run(
            [sys.executable, "-B", "-c", method],
            input=data,
            env=dict(os.environ, PYTHONPATH=src),
            capture_output=True,
            timeout=8,
            check=True,
        )
        return [json.loads(line) for line in result.stdout.splitlines()]

    init = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {"protocolVersion": "2025-06-18"},
    }
    tools = {"jsonrpc": "2.0", "id": "t", "method": "tools/list"}

    def test_metadata_and_compat_filter(self):
        for compat, n in ((False, 12), (True, 2)):
            ready, listing = self.call(
                self.init,
                {"jsonrpc": "2.0", "method": "notifications/initialized"},
                self.tools,
                compat=compat,
            )
            self.assertEqual(ready["result"]["protocolVersion"], "2025-06-18")
            tools = listing["result"]["tools"]
            self.assertEqual(len(tools), n)
            self.assertTrue(all(not t["inputSchema"]["additionalProperties"] for t in tools))
            if compat:
                self.assertEqual({t["name"] for t in tools}, api.COMPAT)

    def test_bad_frames_do_not_break_next_request(self):
        rows = self.call(
            b"\xff", b"oops", b"x" * 200011, [], {"id": True}, self.tools, self.init, self.tools
        )
        self.assertEqual(
            [i["error"]["code"] for i in rows[:6]], [-32700, -32700, -32600, -32600, -32600, -32002]
        )
        self.assertIn("tools", rows[-1]["result"])
        self.assertEqual(list(api.limited_lines(io.BytesIO(b"x" * 201230))), [None])

    def test_invalid_requests_rejected_before_io(self):
        messages = []
        for name, args in (
            ("no_such_op", {}),
            ([], {}),
            ("wechat_send", {"authorized": True}),
            ("ipad_click", {"x": 10, "y": 900}),
            ("open_wechat", {"name": "Other"}),
        ):
            messages.append(
                dict(
                    jsonrpc="2.0", id=7, method="tools/call", params=dict(name=name, arguments=args)
                )
            )
        rows = self.call(self.init, *messages)
        self.assertTrue(all("error" in r or r["result"]["isError"] for r in rows[1:]))
        rows = self.call(self.init, messages[2], compat=True)
        self.assertEqual(rows[1]["error"]["code"], -32602)

    def test_secret_exception_does_not_cross_the_wire(self):
        with patch.object(api, "execute", side_effect=RuntimeError("private text")):
            result = api.invoke("ipad_connection", {})
            self.assertTrue(result["isError"])
            self.assertNotIn("private text", str(result))

    def test_recipient_permission_and_draft_modes(self):
        grant = dict(ticket="1" * 32, recipient="Sample", text="Hi", authorized=True)
        api.validate_args("wechat_send", grant)
        for override in (
            dict(authorized=False),
            dict(authorized=1),
            dict(authorized="true"),
            dict(text="hi\n"),
            dict(recipient=""),
            dict(ticket="stale"),
            dict(device="mac"),
        ):
            self.assertRaises(Stop, api.validate_args, "wechat_send", {**grant, **override})
        for mode in ("compose", "review"):
            api.validate_args("wechat_prepare", dict(recipient="Sample", text="Hi", mode=mode))
        self.assertRaises(
            Stop,
            api.validate_args,
            "wechat_prepare",
            dict(recipient="Sample", text="Hi", mode="review", input_source="abc"),
        )

    def test_one_uncertain_click_never_reissued(self):
        class Fake:
            clicked = True
            wheeled = False
            submitted = False
            typed = False

        with (
            patch.object(api, "locked") as lock,
            patch.object(api, "generic_action", side_effect=OSError("invalid")) as action,
        ):
            lock.return_value.__enter__.return_value = Fake()
            r = api.invoke("ipad_click", dict(text="Demo"))
            self.assertTrue(r["isError"])
            self.assertIn("不要重发", str(r))
            action.assert_called_once()
