"""Offline WeChat state machines using synthetic OCR rows and transitions."""

import sys
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from ipad_control import compose, message
from ipad_control import file_helper as fh
from ipad_control import navigation as nav
from ipad_control.tablet import Stop


def row(text, x, y, w=65, h=34, confidence=1):
    return dict(text=text, x=x, y=y, width=w, height=h, confidence=confidence)


class Image:
    size = (1600, 1200)

    def __init__(self, tab=0, delta=0):
        self.tab = tab
        self.delta = delta

    def changed(self, other, *a, **kw):
        return other.delta

    def colors(self, area):
        return [(49, 49, 49)] * 20

    def middle(self, area):
        return (250, 250, 250) if area[0] == 585 else (49, 49, 49)

    def green(self, area):
        x0, y, x1, _ = area
        if y > 996 and x0 < 510:
            return 242 if abs((x1 + x0) / 2 - (67 + self.tab * 133)) < 25 else 0
        return 800


class WeChat:
    source = "mock"
    epoch = ("e", 1, 1, None)
    serial = 0
    size = (1600, 1200)
    target = SimpleNamespace(id="test")

    def __init__(self):
        self.scene = "chat"
        self.keys = []
        self.title = "Example"
        self.tab = 0
        self.candidate = ""
        self.draft = ""
        self.text = "Hi"
        self.photo = None

    def check(self):
        pass

    def fresh(self):
        pass

    def image(self):
        return self.photo or Image(self.tab)

    def ocr(self, area=None):
        if area == fh.TITLE:
            return [row(self.title, 1015, 53, 104)]
        if area == fh.RESULTS:
            if self.scene == "result":
                return [row("功能", 557, 143), row(fh.HELPER, 651, 231, 192)]
            return []
        if area == fh.SEARCH:
            if self.scene == "search":
                return [row("Q 搜索", 563, 59), row("取消", 1525, 58)]
            if self.scene == "compose":
                return [row("wen jian", 608, 60), row("取消", 1525, 58)]
            if self.scene == "other":
                return [row("other", 602, 59), row("取消", 1525, 58)]
            return []
        if area == (603, 38, 1401, 105) and self.scene == "search":
            return [row("搜索", 611, 58)]
        if area == (607, 95, 1090, 163) and self.scene == "compose":
            return [row("1 文件", 625, 111)]
        if area == message.BUBBLE and self.scene == "sent":
            return [row(self.text, 1347, 907, 90)]
        if area in compose.FIRST and self.candidate:
            return [row("1 " + self.candidate, 687, 974)]
        if area in (message.INNER, message.EDITOR, (608, 1010, 1450, 1090)):
            return [row(self.draft.rstrip(), 623, 1037, 154)] if self.draft else []
        if area and area[0] == 0 and area[1] > 950:
            return [
                row(n, 47 + 133 * i, 1071, 40, 24)
                for i, n in enumerate(("微信", "通讯录", "发现", "我"))
            ]
        if area and area[1] == 100:
            return [row("新的朋友", 131, 244)]
        return [row("微信(3)" if self.tab == 0 else "通讯录", 209, 51, 116)]

    def key(self, name, literal=False):
        self.keys.append(name)
        self.serial += 1
        if name == "cmd+f":
            self.scene = "search"
        elif self.scene == "search" and name == "wenjian":
            self.scene = "compose"
        elif self.scene == "compose" and name == "space":
            self.scene = "result"
        elif name == "backspace":
            self.draft = self.draft[1:]
        elif name == "space" and self.candidate:
            self.draft += self.candidate
            self.candidate = ""
        elif literal and name == "nihao":
            self.candidate = "你好"
        elif literal:
            self.draft += name
        elif name == "return":
            self.draft = ""
            self.scene = "sent"
            self.photo = Image(delta=0.33)


class FakeTrack:
    def __init__(self, device, f, *args):
        self.device = device
        self.current = f

    def hold(self, *args):
        pass

    def click(self, point):
        if point == (978, 248):
            self.device.title = fh.HELPER
            self.device.scene = "chat"
        else:
            self.device.tab = int(point[0] > 125)
        return {"clicked": True, "count": 1}

    def scroll(self, *args):
        return {"wheel_sent": True, "direction_confirmed": True}


class WeChatTests(unittest.TestCase):
    def setUp(self):
        self.d = WeChat()
        fh.selection.clear()
        self.addCleanup(fh.selection.clear)
        for p in (
            patch.object(fh, "Tracker", FakeTrack),
            patch.object(nav, "Tracker", FakeTrack),
            patch("time.sleep"),
            patch.object(compose, "wait_for", lambda test, *a: test()),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_navigation_roundtrip(self):
        device = self.d
        bar = nav.WeChatBar(device)
        self.assertEqual(bar.y, 1057)
        self.assertTrue(bar.is_chats(device.image()))
        self.assertRaises(Stop, bar.scroll, device.image(), "down", 1)
        self.assertTrue(bar.activate(device.image())["clicked"])
        self.assertFalse(bar.activate(device.image())["clicked"])
        self.assertTrue(bar.scroll(device.image(), "up", 2)["at_top"])
        self.assertEqual(bar.activate(device.image(), index=0)["visible"], "微信聊天列表")
        self.assertRaises(Stop, bar.activate, device.image(), index=3)

    def test_new_contact_with_reserved_name_still_requires_system_section(self):
        self.d.title = fh.HELPER
        self.assertTrue(fh.search(self.d)["result_ready"])
        self.assertEqual(self.d.keys, ["cmd+f", "wenjian", "space"])
        self.assertTrue(fh.open_result(self.d)["verified_function"])
        self.assertTrue(fh.search(self.d)["already_open"])
        self.d.serial += 1
        self.assertFalse(fh.selection.matches(self.d))
        self.assertFalse(fh.verified_result(self.d, self.d.image()))

    def test_helper_inconsistent_heading_icon_title_or_foreign_query(self):
        self.d.scene = "other"
        self.assertRaises(Stop, fh.search, self.d)
        self.assertFalse(self.d.keys)
        self.d.scene = "result"
        image = self.d.image()
        image.green = lambda _: 0
        self.assertFalse(fh.verified_result(self.d, image))
        self.d.title = "Example 2"
        self.assertFalse(fh.title_matches(self.d, "Example"))
        self.d.tab = 1
        self.assertFalse(fh.chat_list(self.d, Image(1)))

    def test_unstable_view_and_eventual_settle(self):
        images = iter((Image(), Image(delta=0.26), Image(delta=0.07), Image()))
        self.d.image = lambda: next(images)
        nav.stable_screen(self.d)
        self.d.image = lambda: Image(delta=0.22)
        self.assertRaises(Stop, nav.stable_screen, self.d)

    def test_blank_does_not_replace_user_text(self):
        self.d.draft = "existing"
        self.assertRaises(Stop, compose.compose, self.d, "Example", "Other", "abc")
        self.assertEqual(self.d.keys, [])
        self.assertRaises(Stop, compose.compose, self.d, "Wrong chat", "Hi", "abc")

    def test_compose_mixed_case_then_separate_send(self):
        text = "iOS 你好 23"
        self.d.text = text
        with patch.object(compose, "mandarin", return_value="nihao"):
            compose.compose(self.d, "Example", text, "pinyin")
        self.assertEqual(self.d.draft, text)
        self.assertEqual(self.d.keys.count("ctrl+space"), 2)
        self.assertNotIn("return", self.d.keys)
        q = message.Drafts()
        self.addCleanup(q.discard)
        proof = q.prepare(self.d, "Example", text)
        self.assertFalse(proof["sent"])
        self.assertTrue(
            q.send(self.d, "Example", text, proof["ticket"])["outgoing_bubble_verified"]
        )
        self.assertEqual(self.d.keys.count("return"), 1)

    def test_wrong_candidate_cannot_be_submitted(self):
        with patch.object(compose, "mandarin", return_value="mismatch"):
            self.assertRaises(Stop, compose.compose, self.d, "Example", "样例", "pinyin")
        self.assertNotIn("return", self.d.keys)
        self.assertNotIn("space", self.d.keys)
        self.assertRaises(Stop, compose.plan, "你好", "abc")
        self.assertRaises(Stop, compose.plan, "emoji 🙂", "abc")
        self.assertRaises(Stop, compose.plan, "word", "unknown")

    def test_fail_marker_and_incoming_message_never_count_as_success(self):
        self.d.scene = "sent"
        f = self.d.image()
        self.assertTrue(message.bubble(self.d, f, "Hi"))
        f.colors = lambda _: [(255, 0, 0)] * 27
        self.assertFalse(message.bubble(self.d, f, "Hi"))
        self.assertTrue(message.bubble(self.d, f, "Hi", include_failed=True))
        self.d.ocr = lambda _: [row("Hi", 810, 903)]
        self.assertFalse(message.bubble(self.d, Image(), "Hi"))

    def test_abc_and_source_change(self):
        compose.compose(self.d, "Example", "Hello", "abc")
        self.assertEqual(self.d.draft, "Hello")
        self.assertEqual(self.d.keys, ["Hello"])
        self.assertRaises(Stop, message.editor, self.d, "hello")
        self.d.size = (1200, 1600)
        self.assertRaises(Stop, message.context, self.d, "Example")

    @unittest.skipUnless(sys.platform == "darwin", "Apple Mandarin transform")
    def test_system_transliteration(self):
        self.assertEqual(compose.mandarin("文件"), "wenjian")
        self.assertEqual(compose.mandarin("绿"), "lv")
        self.assertEqual(compose.mandarin("西安"), "xi'an")
