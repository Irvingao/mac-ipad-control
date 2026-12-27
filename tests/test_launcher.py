"""Offline Spotlight, login and home-screen transitions."""

import unittest
from unittest.mock import patch

from ipad_control import launcher as launch
from ipad_control.tablet import Stop


def row(text, x, y, w=94, h=32):
    return dict(text=text, x=x, y=y, width=w, height=h, confidence=0.95)


class Spotlight:
    size = (1600, 1200)

    def __init__(self, scene):
        self.scene = scene
        self.keys = []
        self.lookalike = False

    def fresh(self):
        pass

    def check(self):
        pass

    def key(self, key, literal=False):
        self.keys.append(key)
        if key == "cmd+h":
            self.scene = "home"
        elif key in ("cmd+space", "backspace"):
            self.scene = "empty"
        elif key == "weixin" and literal:
            self.scene = "pinyin"
        elif key == "space":
            self.scene = "open"
        elif key == "return":
            self.scene = "wechat"

    def ocr(self, region=None):
        if self.scene == "wechat":
            return [
                row(t, 50 + 133 * i, 1170, 40, 23)
                for i, t in enumerate(("微信", "通讯录", "发现", "我"))
            ]
        if self.scene == "login":
            return [row("通过手机登录", 585, 713), row("与该账号解除关联", 587, 821)]
        if self.scene == "locked":
            return [row("输入密码", 711, 550)]
        if self.scene == "other":
            return [row("Document", 545, 362)]
        if self.scene == "home":
            return [row("地图", 168, 311), row("设置", 1198, 312), row("时钟", 723, 441)]
        if self.scene == "empty":
            return [row("搜索", 423, 139)]
        if self.scene == "pinyin":
            return [row("weixin", 440, 148), row("1 微信", 461, 223)]
        if self.scene in ("open", "retained"):
            return [
                row("微信 — 打开" if self.scene == "open" else "微信", 439, 145),
                row("最佳搜索结果", 412, 241),
                row("微信读书" if self.lookalike else "微信", 428, 396),
            ]
        return []


class LauncherTests(unittest.TestCase):
    def setUp(self):
        for p in (patch.object(launch, "until", lambda test, *args: test()), patch("time.sleep")):
            p.start()
            self.addCleanup(p.stop)

    def test_already_in_wechat_or_login(self):
        for scene, visible in (("wechat", "微信主界面"), ("login", "微信登录页")):
            d = Spotlight(scene)
            self.assertEqual(launch.run(d, False)["visible"], visible)
            self.assertTrue(launch.run(d, True)["already_open"])
            self.assertFalse(d.keys)

    def test_locked_or_portrait_stops(self):
        d = Spotlight("locked")
        self.assertRaises(Stop, launch.run, d, True)
        d.size = (1200, 1600)
        self.assertRaises(Stop, launch.run, d, True)
        self.assertFalse(d.keys)

    def test_full_launch_state_machine(self):
        for start, prefix in (
            ("home", ["cmd+space"]),
            ("other", ["cmd+h", "cmd+space"]),
            ("retained", ["cmd+a", "backspace"]),
            ("empty", []),
        ):
            with self.subTest(start=start):
                d = Spotlight(start)
                self.assertEqual(launch.run(d, True)["visible"], "微信主界面")
                self.assertEqual(d.keys, prefix + ["weixin", "space", "return"])
        d = Spotlight("open")
        launch.run(d, True)
        self.assertEqual(d.keys, ["return"])

    def test_lookalike_is_not_opened(self):
        d = Spotlight("home")
        d.lookalike = True
        self.assertRaises(Stop, launch.run, d, True)
        self.assertNotIn("return", d.keys)

    def test_read_only_status_never_tries_to_unlock(self):
        d = Spotlight("locked")
        self.assertEqual(launch.run(d, False)["visible"], "未识别为微信")
        self.assertFalse(d.keys)

    def test_time_limit_is_observed(self):
        with patch.object(launch, "until", self.restore_timer):
            self.assertIsNone(launch.until(lambda: False, 0))
            self.assertTrue(launch.until(lambda: True, 0))

    restore_timer = staticmethod(launch.until)
