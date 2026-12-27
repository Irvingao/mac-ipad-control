"""Navigate only to WeChat's built-in File Transfer entry in the Functions section."""

import time

from .navigation import WeChatBar, stable_screen
from .pointer import Tracker
from .tablet import normalized, require

HELPER = "文件传输助手"
QUERY = "wenjian"
SEARCH = (540, 25, 1599, 106)
RESULTS = (542, 125, 1525, 307)
TITLE = (742, 33, 1400, 109)


def chat_list(d, f):
    if d.size != (1600, 1200):
        return False
    return WeChatBar(d).is_chats(f)


def title_matches(d, recipient):
    """Match the whole label, not an OCR substring or case-folded contact name."""
    rows = d.ocr(TITLE)
    hits = [t for t in rows if 38 <= t["y"] < 80 and t["height"] >= 25]
    return (
        len(hits) == 1
        and hits[0]["text"].strip() == recipient
        and hits[0]["confidence"] >= 0.48
        and abs(hits[0]["x"] + hits[0]["width"] / 2 - 1067) < 38
    )


def search_field(d, target):
    rows = d.ocr(SEARCH)
    cancel = [r for r in rows if r["x"] > 1490 and normalized(r["text"]) == "取消"]
    if len(cancel) != 1:
        return False
    fields = [r for r in rows if 586 <= r["x"] < 1390 and 39 < r["y"] < 88]
    if len(fields) == 1 and normalized(fields[0]["text"]) == target:
        return True
    # OCR can combine the magnifier (Q) and query. Re-read only the editable interior.
    inner = d.ocr((603, 38, 1401, 105))
    return len(inner) == 1 and inner[0]["x"] < 641 and normalized(inner[0]["text"]) == target


def verified_result(d, f):
    rows = d.ocr(RESULTS)
    heading = [
        t
        for t in rows
        if normalized(t["text"]) == "功能" and 549 < t["x"] < 578 and 130 < t["y"] < 167
    ]
    hits = [
        t
        for t in rows
        if t["text"].strip() == HELPER
        and t["confidence"] >= 0.48
        and 634 < t["x"] < 671
        and 221 < t["y"] < 246
        and 25 < t["height"] < 48
    ]
    if len(heading) != 1 or len(hits) != 1:
        return False
    outer = f.green((550, 207, 635, 292))
    inner = f.middle((585, 235, 615, 266))
    return 470 < outer < 1300 and bool(inner) and min(inner) > 200


def wait_for(test, seconds=2.5):
    end = time.monotonic() + seconds
    while True:
        if test():
            return True
        if time.monotonic() >= end:
            return False
        time.sleep(0.12)


def first_candidate(d):
    # Only the search phrase is abbreviated. The result must match the full built-in entry.
    for area in ((607, 95, 1090, 163), (612, 94, 729, 166), (603, 92, 1510, 169)):
        rows = sorted(d.ocr(area), key=lambda r: r["x"])
        if any(
            normalized(t["text"]) in ("1文件", "文件")
            and 610 < t["x"] < 669
            and 98 < t["y"] < 130
            and 19 < t["height"] < 52
            for t in rows
        ):
            return True
    return False


def search(d):
    f = d.image()
    require(chat_list(d, f), "请先打开微信聊天列表。")
    if selection.matches(d) and title_matches(d, HELPER):
        return {"already_open": True, "verified_function": True}
    selection.clear()
    if verified_result(d, f):
        return {"result_ready": True}
    if not search_field(d, "搜索"):
        require(
            not any(normalized(r["text"]) == "取消" for r in d.ocr(SEARCH)),
            "搜索栏有其他内容，已停止。",
        )
        d.key("cmd+f")
        require(wait_for(lambda: search_field(d, "搜索"), 3.5), "未确认微信全局搜索框，未输入。")
    require(
        wait_for(lambda: d.image().green((604, 51, 617, 101)) >= 11) and search_field(d, "搜索"),
        "未确认空白搜索框的插入光标。",
    )
    d.key(QUERY, literal=True)
    require(
        wait_for(lambda: search_field(d, QUERY) and first_candidate(d)),
        "未确认首个候选为「文件」，请检查简体拼音输入法，未选择。",
    )
    d.key("space")
    require(
        wait_for(lambda: verified_result(d, d.image()), 3.0), "未核对内置功能分组和文件夹图标。"
    )
    return {"result_ready": True}


def open_result(d):
    f = d.image()
    require(chat_list(d, f) and verified_result(d, f), "没有可验证的文件传输助手搜索结果。")
    # Aim inside the same row, to the right of the label, where the cursor stays visible.
    goal = (978, 248)
    tracker = Tracker(d, f)
    tracker.hold(goal, 15)
    require(verified_result(d, tracker.current), "目标行已变化。")
    result = tracker.click(goal)
    require(
        wait_for(lambda: title_matches(d, HELPER), 3.5),
        "点击过一次，未确认文件传输助手标题，勿重试。",
    )
    d.check()
    final = stable_screen(d)
    require(chat_list(d, final) and title_matches(d, HELPER), "打开后会话出现变化，请先核对。")
    selection.remember(d)
    return {**result, "title_verified": True, "verified_function": True, "already_open": False}


class Selection:
    """Title alone cannot distinguish the system helper from a contact with that name."""

    def __init__(self):
        self.clear()

    def clear(self):
        self.expires = 0
        self.identity = None

    @staticmethod
    def stamp(device):
        return (device.target.id, device.source, device.epoch, device.serial)

    def remember(self, device):
        self.identity = self.stamp(device)
        self.expires = time.monotonic() + 300

    def matches(self, device):
        return self.identity == self.stamp(device) and time.monotonic() < self.expires


selection = Selection()
