"""One short, explicitly authorized WeChat message. No persistent drafts or blind retries."""

import threading
import time
import unicodedata
import uuid
from dataclasses import dataclass, field

from .file_helper import chat_list, title_matches, wait_for
from .navigation import WeChatBar
from .tablet import Stop, require

EDITOR = (610, 1011, 1458, 1097)
INNER = (617, 1016, 1449, 1091)
BUBBLE = (704, 829, 1476, 993)
HEADER = (735, 34, 1420, 106)
TTL = 120


def validate_message(recipient, text):
    for value, size in ((recipient, 28), (text, 40)):
        require(
            type(value) is str
            and 0 < len(value) <= size
            and value.strip() == value
            and "  " not in value
            and all(c.isprintable() and unicodedata.category(c) not in ("Cf", "Cs") for c in value),
            "仅支持明确的会话标题及单行短消息。",
        )
    require(
        sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in text) <= 40,
        "内容超出已验证的单行范围，未输入。",
    )


def context(d, recipient):
    f = d.image()
    require(chat_list(d, f) and title_matches(d, recipient), "聊天页或会话标题不匹配，已停止。")
    require(1040 < WeChatBar(d).y < 1072, "请先在目标会话聚焦单行文字输入框。")
    return f


def exact(rows, text):
    # No fuzzy matching, case-folding, punctuation conversion or CJK whitespace removal.
    return (
        len(rows) == 1
        and rows[0]["text"] == text
        and rows[0]["confidence"] >= 0.48
        and 612 <= rows[0]["x"] <= 641
        and 1024 <= rows[0]["y"] < 1054
        and 23 <= rows[0]["height"] <= 52
        and rows[0]["x"] + rows[0]["width"] < 1432
    )


def editor(d, text):
    for box in (EDITOR, INNER, (608, 1010, 1450, 1090)):
        rows = d.ocr(box)
        if exact(rows, text):
            return rows[0]
    raise Stop("无法逐字确认单行草稿，请检查大小写、空格或输入法。未发送。")


def caret(d, x):
    def sample():
        f = d.image()
        return f.green((max(613, x - 13), 1021, min(1442, x + 13), 1086)) >= 17

    require(wait_for(sample, 1.55), "没有确认输入框末尾的绿色光标。")


def validate_draft(d, recipient, text):
    validate_message(recipient, text)
    context(d, recipient)
    row = editor(d, text)
    caret(d, row["x"] + row["width"])
    require(title_matches(d, recipient), "聊天标题已改变。")
    editor(d, text)
    d.check()
    return d.image()


def bubble(d, f, text, *, include_failed=False):
    """Confirm new outgoing UI, never claim remote delivery."""
    rows = d.ocr(BUBBLE)
    for r in rows:
        if r["text"] != text or r["confidence"] < 0.48:
            continue
        x, y, w, h = map(lambda k: round(r[k]), ("x", "y", "width", "height"))
        if not (714 <= x and 1340 <= x + w <= 1474 and 846 <= y <= 963 and 20 <= h <= 50):
            continue
        area = (x - 15, y - 13, min(x + w + 15, 1476), y + h + 13)
        if f.green(area) < (w + 30) * (h + 26) * 0.055:
            continue
        if include_failed:
            return True
        # A visible red exclamation icon means that WeChat may have failed.
        if (
            sum(
                1
                for a, b, c in f.colors((x - 118, y - 24, x - 12, y + h + 28))
                if a > 166 and a - b > 65 and a - c > 65
            )
            > 15
        ):
            continue
        return True
    return False


@dataclass
class Ticket:
    token: str
    expires: float
    epoch: tuple
    serial: int
    source: str
    recipient: str = field(repr=False)
    text: str = field(repr=False)
    image: object = field(repr=False)


class Drafts:
    """Only one pending send per stdio connection. Consume before any possible keypress."""

    def __init__(self):
        self.lock = threading.Lock()
        self.slot = None
        self.timer = None

    def discard(self, token=None):
        with self.lock:
            if token is None or (self.slot and self.slot.token == token):
                if self.timer:
                    self.timer.cancel()
                self.slot = None
                self.timer = None

    def prepare(self, d, recipient, text):
        self.discard()
        frame = validate_draft(d, recipient, text)
        require(
            not bubble(d, frame, text, include_failed=True),
            "最近已显示相同的消息，未授权重复提交。",
        )
        d.check()
        t = Ticket(
            uuid.uuid4().hex,
            time.monotonic() + TTL,
            d.epoch,
            d.serial,
            d.source,
            recipient,
            text,
            frame,
        )
        with self.lock:
            self.slot = t
            self.timer = threading.Timer(TTL, self.discard, args=(t.token,))
            self.timer.daemon = True
            self.timer.start()
        return {
            "verified": True,
            "sent": False,
            "ticket": t.token,
            "valid_seconds": TTL,
            "characters": len(text),
            "recipient_verified": True,
        }

    def send(self, d, recipient, text, ticket):
        with self.lock:
            t = self.slot
            self.slot = None
            if self.timer:
                self.timer.cancel()
            self.timer = None
        require(
            t
            and ticket == t.token
            and time.monotonic() < t.expires
            and recipient == t.recipient
            and text == t.text,
            "确认凭据过期、已使用或与收件人和正文不符，未发送。",
        )
        require((d.epoch, d.serial) == (t.epoch, t.serial), "输入会话发生变化，未发送。")
        now = validate_draft(d, recipient, text)
        require(
            d.source == t.source
            and t.image.changed(now, HEADER, limit=28) < 0.01
            and t.image.changed(now, EDITOR, limit=28) < 0.019
            and t.image.changed(now, BUBBLE, limit=32) < 0.035,
            "会话、草稿或最近消息已变化，未发送。",
        )
        # A short new bubble may be smaller than the region change threshold.
        require(
            not bubble(d, now, text, include_failed=True),
            "核对期间已出现相同消息，未重复发送。",
        )
        require(time.monotonic() < t.expires, "确认已过期。")
        try:
            d.key("return")
            for delay in (0.68, 0.75, 1.1):
                time.sleep(delay)
                after = d.image()
                require(title_matches(d, recipient), "会话切换。")
                if (
                    not d.ocr(INNER)
                    and bubble(d, after, text)
                    and now.changed(after, BUBBLE, limit=28) > 0.018
                ):
                    d.check()
                    return {
                        "submitted_once": True,
                        "outgoing_bubble_verified": True,
                        "composer_cleared": True,
                        "delivery": "not_checked",
                    }
        except Exception:
            pass
        raise Stop("已尝试一次发送，结果未确认。请检查当前对话，禁止自动重发。")
