"""Exercise MCP requests through a single local stdio connection against a fake device."""

import io
import json
import sys
import unittest
from contextlib import nullcontext, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from test_wechat import FakeTrack, WeChat

from ipad_control import file_helper, navigation, server


class Virtual(WeChat):
    clicked = False
    wheeled = False
    submitted = False
    typed = False

    def capture(self, command, box):
        image = self.image()
        image.shape = (1600, 1200, 2)
        image.width, image.height = image.size
        return dict(data="fake", ref=image)


class Measured(FakeTrack):
    def hold(self, goal, *args):
        return SimpleNamespace(result=lambda: {"pointer": list(goal)})

    def scroll(self, *args):
        return {"direction_confirmed": True, "wheel_sent": True}


class SessionTests(unittest.TestCase):
    def setUp(self):
        self.d = Virtual()
        self.cleanup()
        self.addCleanup(self.cleanup)
        for p in (
            patch("time.sleep"),
            patch.object(server, "Frame", lambda data: data["ref"]),
            patch.object(server, "status", lambda: {"channels_ready": True}),
            patch.object(server, "locked", lambda: nullcontext(self.d)),
            patch.object(server, "Tracker", Measured),
            patch.object(file_helper, "Tracker", Measured),
            patch.object(navigation, "Tracker", Measured),
        ):
            p.start()
            self.addCleanup(p.stop)

    def cleanup(self):
        file_helper.selection.clear()
        server.latest.discard()
        server.DRAFTS.discard()

    def test_real_protocol_with_mocked_transport(self):
        def req(name, **kwargs):
            return dict(method="tools/call", params=dict(name=name, arguments=kwargs))

        messages = [
            dict(method="ping"),
            dict(method="tools/list"),
            dict(method="initialize"),
            dict(method="tools/list"),
            dict(method="unknown"),
            req("ipad_connection"),
            req("ipad_status"),
            req("open_wechat"),
            req("wechat_contacts"),
            req("ipad_scroll", contacts=True, direction="up"),
            req("wechat_chats"),
            req("wechat_file_helper"),
            req("wechat_file_helper"),
            req("ipad_screen", region=[60, 60, 300, 200]),
            req("nonsense"),
            req("ipad_point", text="absent"),
        ]
        raw = "\n".join(
            json.dumps(dict(jsonrpc="2.0", id=i, **msg)) for i, msg in enumerate(messages)
        ).encode()
        result = io.StringIO()
        with (
            patch.object(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(raw))),
            redirect_stdout(result),
        ):
            server.main()
        rows = [json.loads(line) for line in result.getvalue().splitlines()]
        self.assertEqual(len(rows), len(messages))
        self.assertEqual(rows[1]["error"]["code"], -32002)
        self.assertEqual(len(rows[3]["result"]["tools"]), 12)
        self.assertEqual(rows[4]["error"]["code"], -32601)
        for item in rows[5:14]:
            self.assertFalse(item["result"]["isError"], item)
        self.assertEqual(rows[13]["result"]["content"][1]["type"], "image")
        self.assertEqual(rows[14]["error"]["code"], -32602)
        self.assertTrue(rows[15]["result"]["isError"])
        self.assertNotIn("return", self.d.keys)

    def test_prepared_ticket_works_only_for_one_submission(self):
        payload = dict(recipient="Example", text="Hi")
        made = server.execute(
            "wechat_prepare", dict(**payload, mode="compose", input_source="abc")
        )[0]
        self.assertEqual(self.d.keys, ["Hi"])
        request = dict(**payload, ticket=made["ticket"], authorized=True)
        result = server.invoke("wechat_send", request)
        self.assertFalse(result["isError"])
        self.assertTrue(server.invoke("wechat_send", request)["isError"])
        self.assertEqual(self.d.keys.count("return"), 1)
        self.assertNotIn("Example", repr(result))

    def test_navigation_invalidates_a_prepared_draft(self):
        self.d.draft = "Hi"
        payload = dict(recipient="Example", text="Hi")
        ticket = server.execute("wechat_prepare", {**payload, "mode": "review"})[0]["ticket"]
        server.execute("wechat_contacts", {})
        result = server.invoke("wechat_send", dict(**payload, ticket=ticket, authorized=True))
        self.assertTrue(result["isError"])
        self.assertFalse(self.d.keys)

    def test_same_name_alone_cannot_enable_the_helper(self):
        self.d.title = file_helper.HELPER
        args = dict(recipient=self.d.title, text="Hi", mode="compose", input_source="abc")
        self.assertTrue(server.invoke("wechat_prepare", args)["isError"])
        self.assertEqual(self.d.keys, [])
        server.execute("wechat_file_helper", {})
        self.assertTrue(server.execute("wechat_prepare", args)[0]["verified"])

    def test_crop_and_coordinates_use_full_screen_units(self):
        r, image = server.execute("ipad_screen", dict(region=[100, 250, 410, 610]))
        self.assertEqual(image["data"], "fake")
        args = dict(frame=r["frame"], x=360, y=510)
        point = server.execute("ipad_point", args)[0]
        self.assertEqual(point, {"pointer": [360, 510], "clicked": False})
        self.assertTrue(server.invoke("ipad_click", args)["isError"])
        r, _ = server.execute("ipad_screen", dict(region=[100, 250, 410, 610]))
        self.assertTrue(server.invoke("ipad_point", dict(frame=r["frame"], x=50, y=45))["isError"])
        self.assertTrue(server.invoke("ipad_screen", dict(region=[0, 0, 2100, 2100]))["isError"])

    def test_text_navigation_and_scroll(self):
        result = server.execute("ipad_point", dict(text="通讯录", region=[0, 1020, 533, 1099]))[0]
        self.assertFalse(result["clicked"])
        result = server.execute("ipad_click", dict(text="通讯录", region=[0, 1020, 533, 1099]))[0]
        self.assertEqual(result["count"], 1)
        self.assertTrue(
            server.execute("ipad_scroll", dict(text="通讯录", direction="down"))[0]["wheel_sent"]
        )

    def test_error_paths_do_not_return_private_text(self):
        for err in (FileNotFoundError("private"), TimeoutError("private"), KeyError("private")):
            with patch.object(server, "execute", side_effect=err):
                result = server.invoke("ipad_status", {})
                self.assertTrue(result["isError"])
                self.assertNotIn("private", repr(result))
