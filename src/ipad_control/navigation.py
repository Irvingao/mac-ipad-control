"""Read only the known navigation controls of WeChat for iPad."""

import re
import time
from statistics import median

from .pointer import Tracker, bound_region
from .tablet import Stop, normalized, require

LABELS = (("微信", "chats"), ("通讯录", "contacts"), ("发现", "discover"), ("我", "me"))


def stable_screen(device):
    """Wait out keyboard/tab animations before starting a pointer operation."""
    previous = device.image()
    for _ in range(6):
        time.sleep(0.26)
        current = device.image()
        if previous.changed(current, limit=32) < 0.012:
            device.check()
            return current
        previous = current
    raise Stop("界面仍在变化，未继续输入。")


class WeChatBar:
    def __init__(self, device):
        self.device = device
        if not device.size:
            device.fresh()
        w, h = device.size
        self.w, self.h = w, h
        self.pane = round(w / 3) if w > h else w
        self.span = self.pane / 4
        self.centers = [round((i + 0.5) * self.span) for i in range(4)]
        self.y = self.labels()
        self.target = self.centers[1], self.y

    def labels(self):
        for band in [(self.h - 213, self.h), (self.h - 55, self.h), (self.h - 151, self.h - 88)]:
            rows = self.device.ocr([0, band[0], self.pane, band[1]])
            ys = []
            for names, x in zip(LABELS, self.centers):
                hit = [
                    r
                    for r in rows
                    if normalized(r["text"]) in names
                    and abs(r["x"] + r["width"] / 2 - x) < 30
                    and self.h - 155 < r["y"] < self.h - 7
                    and 13 < r["height"] < 40
                ]
                if len(hit) != 1:
                    break
                ys.append(hit[0]["y"] + hit[0]["height"] / 2)
            if len(ys) == 4 and max(ys) - min(ys) < 10:
                return round(median(ys)) - 26
        raise Stop("未识别到微信的四个底栏标签。请先在 iPad 打开微信主界面。")

    def box(self, i=1):
        return bound_region(
            (self.w, self.h), (self.centers[i], self.y), round(self.span / 2) - 6, 39
        )

    def selected(self, frame):
        counts = [
            frame.green(bound_region(frame.size, (cx, self.y), 45, 43)) for cx in self.centers
        ]
        winners = [i for i, n in enumerate(counts) if n > 80]
        return winners[0] if len(winners) == 1 else None

    def is_contacts(self, frame):
        if self.selected(frame) != 1:
            return False
        for area in (
            [0, 18, self.pane, 235],
            [max(0, self.pane // 2 - 158), 24, self.pane // 2 + 157, 115],
            [0, 24, self.pane, 122],
        ):
            top = self.device.ocr(area)
            if any(
                normalized(t["text"]) in LABELS[1]
                and 29 < t["y"] < 98
                and abs(t["x"] + t["width"] / 2 - self.pane / 2) < 60
                for t in top
            ):
                return True
        return False

    def verify_hover(self, old, new, goal):
        if abs(self.y - goal[1]) > 8:
            return False
        i = min(range(4), key=lambda j: abs(goal[0] - self.centers[j]))
        if abs(self.centers[i] - goal[0]) > 16:
            return False
        box = self.box(i)
        if old.changed(new, box, limit=13) < 0.46:
            return False
        return any(
            abs(b.x - goal[0]) < 18
            and -16 < b.y - goal[1] < 60
            and 0.79 * self.span <= b.w <= 1.15 * self.span
            and 69 <= b.h <= 208
            and b.fill > 0.52
            for b in new.blobs(old, threshold=11)
        )

    def is_chats(self, frame):
        return self.selected(frame) == 0 and any(
            re.fullmatch(r"(微信|chats)(\(\d+\+?\))?", normalized(t["text"]))
            for t in self.device.ocr([max(0, self.pane // 2 - 158), 31, self.pane // 2 + 158, 108])
        )

    def activate(self, frame, trace=None, index=1):
        require(index in (0, 1), "仅支持微信和通讯录两个底栏。")
        name = "微信通讯录" if index == 1 else "微信聊天列表"

        def selected(bar, frame):
            return bar.is_contacts(frame) if index == 1 else bar.is_chats(frame)

        if selected(self, frame):
            return {"visible": name, "already_open": True, "clicked": False}
        require(self.selected(frame) in set(range(4)) - {index}, "没有确认微信标签栏选中状态。")
        tracker = Tracker(self.device, frame, trace)
        target = (self.centers[index], self.y)
        tracker.hold(target, 16, self.verify_hover)
        require(self.selected(tracker.current) == self.selected(frame), "标签栏已经改变。")
        r = tracker.click(target)
        for _ in range(4):
            after = self.device.image()
            try:
                if selected(WeChatBar(self.device), after):
                    return {
                        **r,
                        "visible": name,
                        "already_open": False,
                        "feedback": "已核对标题和选中标签。",
                    }
            except Stop:
                pass
            time.sleep(0.42)
        return {
            **r,
            "visible": "unverified",
            "feedback": "已单击一次，未确认标题。请查看画面，勿重复点击。",
        }

    def scroll(self, frame, direction, steps, trace=None):
        require(self.is_contacts(frame), "当前没有显示微信通讯录，请先使用 wechat_contacts。")
        p = (round(self.pane * 0.51), round(self.h * 0.57))
        t = Tracker(self.device, frame, trace)
        t.hold(p, 28)
        require(self.is_contacts(t.current), "当前页面已不在通讯录。")
        r = t.scroll(p, direction, steps, (0, 106, self.pane, self.y - 50))
        after = self.device.image()
        r["contacts_selected"] = self.is_contacts(after)
        r["at_top"] = any(
            normalized(k["text"]) in ("新的朋友", "newfriends") and k["y"] > 201
            for k in self.device.ocr([0, 100, self.pane, 323])
        )
        return r
