"""WeChat-only Spotlight launcher for the calibrated landscape layout."""

import re
import time
from contextvars import ContextVar

from .navigation import WeChatBar
from .tablet import Stop, normalized, require

current = ContextVar("current_tablet")


def read(region=None):
    d = current.get()
    items = d.ocr(region)
    w, h = d.size
    require((w, h) == (1600, 1200), "打开微信需要横屏 1600 × 1200。")
    return [
        (
            normalized(t["text"]),
            round(t["x"] / w, 3),
            round(t["y"] / h, 3),
            round(t["width"] / w, 3),
            round(t["height"] / h, 3),
        )
        for t in items
        if t["confidence"] >= 0.25
    ]


def send(key):
    require(
        key in ("cmd+h", "cmd+space", "weixin", "space", "return", "cmd+a", "backspace"),
        "不支持的指令。",
    )
    current.get().key(key, literal=key == "weixin")


def scene(rows):
    words = {r[0] for r in rows}
    if "通过手机登录" in words and ("与该账号解除关联" in words or "在ipad看直播" in words):
        return "微信登录页"
    nav = [
        s
        for s, x, y, w, h in sorted(rows, key=lambda t: t[1])
        if 0.93 < y < 1
        and x < 0.335
        and s in ("微信", "通讯录", "发现", "我", "chats", "contacts", "discover", "me")
    ]
    if nav in (["微信", "通讯录", "发现", "我"], ["chats", "contacts", "discover", "me"]):
        return "微信主界面"
    return None


def visible_scene():
    try:
        WeChatBar(current.get())
        return "微信主界面"
    except Stop:
        return scene(read([547, 670, 1060, 874]))


def home_screen(rows):
    # Require several distinct labels from the verified Home Screen layout.
    apps = {
        "appstore",
        "地图",
        "设置",
        "备忘录",
        "提醒事项",
        "时钟",
        "短指令",
        "快捷指令",
        "照片",
        "日历",
        "相机",
        "safari",
        "settings",
        "maps",
        "clock",
        "notes",
        "facetime",
        "calendar",
        "camera",
        "photos",
        "reminders",
    }
    names = {s for s, x, y, w, h in rows if s in apps and 0.1 < y < 0.89 and 0.009 < h < 0.045}
    return len(names) >= 3 and any(x > 0.6 for s, x, y, w, h in rows if s in names)


def empty_search():
    rows = read([425, 125, 860, 219])
    return any(
        s in ("搜索", "search") and 0.26 <= x <= 0.31 and 0.11 <= y <= 0.15 and 0.02 < h < 0.05
        for s, x, y, w, h in rows
    )


def query_pinyin():
    rows = read([425, 125, 905, 213])
    return any(s == "weixin" and 0.26 <= x <= 0.31 and 0.11 <= y <= 0.15 for s, x, y, w, h in rows)


def first_is_wechat():
    return any(
        s in ("微信", "1微信") and 0.27 < x < 0.34 and 0.16 < y < 0.21
        for s, x, y, w, h in read([447, 195, 589, 267])
    )


def verified_hit(rows, retained=False):
    # Never press Return on a suggestion, a conversation, a URL, or a similarly named app.
    field = any(
        re.fullmatch(r"(?:微信|weixin|wechat)[一—–−\-~]*(?:打开|open)", s)
        and 0.258 < x < 0.315
        and 0.105 < y < 0.16
        for s, x, y, w, h in rows
    )
    if retained:
        field = any(
            s in ("微信", "wechat") and 0.25 < x < 0.31 and 0.10 < y < 0.16 and h >= 0.022
            for s, x, y, w, h in rows
        )
    heading = any(
        s in ("最佳搜索结果", "最佳结果", "最佳匹配", "tophit", "tophits") and 0.18 < y < 0.235
        for s, x, y, w, h in rows
    )
    first = any(
        s in ("微信", "wechat") and 0.247 < x < 0.32 and 0.30 < y < 0.375 for s, x, y, w, h in rows
    )
    return field and heading and first


def hit():
    return verified_hit(read([358, 115, 1240, 465]))


def search_state():
    rows = read([358, 115, 1240, 465])
    if verified_hit(rows):
        return "open"
    if verified_hit(rows, retained=True):
        return "retained"
    # The selection handles can be mistaken for text. Inspect the interior of the field too.
    if any(r[0] in ("最佳搜索结果", "最佳结果", "最佳匹配", "tophit", "tophits") for r in rows):
        if verified_hit(rows + read([435, 135, 760, 199]), retained=True):
            return "retained"
    if empty_search():
        return "empty"
    return None


def until(test, timeout, delay=0.19):
    end = time.monotonic() + timeout
    while True:
        result = test()
        if result:
            return result
        if time.monotonic() >= end:
            return None
        time.sleep(delay)


def _open():
    current.get().check()
    visible = visible_scene()
    if visible:
        return {"visible": visible, "already_open": True}
    first = read()
    require(
        first
        and not any(
            re.search(r"输入密码|尝试解锁|设备锁定|解锁ipad|enterpasscode|ipadisdisabled", s)
            for s, *_ in first
        ),
        "无法确认 iPad 已解锁，请在本机解锁。",
    )
    mode = search_state()
    if not mode:
        if not home_screen(first):
            send("cmd+h")
            time.sleep(0.78)
        require(until(lambda: home_screen(read()), 3), "未识别到已标定的主屏幕，已停止。")
        send("cmd+space")
        time.sleep(0.96)
        mode = until(search_state, 3.2)
    require(mode, "未确认安全的聚焦搜索框，未输入。")
    if mode == "retained":
        # iPadOS can reopen Spotlight with the previous WeChat query selected.
        # Only replace that exact term in a verified Spotlight top-hit panel.
        require(until(lambda: search_state() == "retained", 1.4), "搜索结果有变化，已停止。")
        send("cmd+a")
        time.sleep(0.53)
        require(
            until(lambda: search_state() == "retained", 2.2), "未确认之前的微信搜索词，已停止。"
        )
        send("backspace")
        time.sleep(0.46)
        mode = until(search_state, 1.8)
    if mode != "open":
        require(mode == "empty" and until(empty_search, 1.5), "未确认空白的聚焦搜索框，未输入。")
        send("weixin")
        time.sleep(0.66)
        if not hit():
            require(
                until(lambda: query_pinyin() and first_is_wechat(), 2.0),
                "未确认首个拼音候选为微信，未提交。请使用简体中文拼音输入法。",
            )
            send("space")
            time.sleep(0.73)
    require(until(hit, 3.2) and hit(), "未确认「微信」为首个可打开的应用，未按回车。")
    send("return")
    time.sleep(1.1)
    visible = until(visible_scene, 6.5, 0.38)
    require(visible, "已在聚焦搜索选择微信，无法确认新画面。请查看 iPad，不要自动重试或登录。")
    return {"visible": visible, "already_open": False, "method": "蓝牙键盘与 USB 画面核对"}


def run(device, launch):
    token = current.set(device)
    try:
        device.fresh()
        require(device.size == (1600, 1200), "此微信工具仅支持 1600 × 1200 横屏。")
        if launch:
            return _open()
        return {
            "usb": True,
            "bluetooth": True,
            "resolution": list(device.size),
            "visible": visible_scene() or "未识别为微信",
        }
    finally:
        current.reset(token)
