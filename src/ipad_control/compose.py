"""Create a draft with the iPad hardware keyboard. This module cannot submit it."""

import ctypes
import re
import time
import unicodedata

from .file_helper import title_matches, wait_for
from .message import INNER, bubble, caret, context, editor, validate_message
from .tablet import normalized, require
from .vision import pixels

PARTS = re.compile(r"[\u4e00-\u9fff]{1,2}|[ -~]{1,30}")
FIRST = (
    (615, 948, 909, 1016),
    (610, 944, 1570, 1020),
    (686, 948, 766, 1014),
    (655, 951, 781, 1025),
)


def mandarin(word):
    buf = ctypes.create_string_buffer(256)
    require(pixels().mandarin(word.encode(), buf, len(buf)), "本机无法获取拼音。")
    parts = unicodedata.normalize("NFD", buf.value.decode().lower()).replace("u\u0308", "v").split()
    pieces = [re.sub("[^a-z]", "", p) for p in parts]
    require(len(pieces) == len(word) and all(pieces), "没有可信的拼音读音。")
    return "".join(("'" if i and part[0] in "aeo" else "") + part for i, part in enumerate(pieces))


def plan(text, source):
    parts = PARTS.findall(text)
    require(
        "".join(parts) == text,
        "自动输入支持简体汉字、美式 ASCII 和数字。其他符号请先手动准备草稿。",
    )
    require(source in ("pinyin", "abc"), "未知输入法。")
    result = []
    for part in parts:
        if not part.isascii():
            require(source == "pinyin", "汉字输入需使用简体拼音。")
            result.append(("candidate", part, mandarin(part)))
        else:
            mode = (
                "english" if source == "pinyin" and not re.fullmatch("[0-9 ]+", part) else "literal"
            )
            result.append((mode, part, part))
    return result


def blank(d, f):
    require(not d.ocr(INNER), "已有草稿，未覆盖。")
    # Ignore only the narrow caret at the left and the microphone at the right.
    area = (636, 1025, 1398, 1080)
    center = f.middle(area)
    require(
        center and not any(max(abs(x - y) for x, y in zip(p, center)) > 60 for p in f.colors(area)),
        "输入框内已有内容，未覆盖。",
    )
    caret(d, 627)


def candidate(d, word):
    # The first slot is highlighted. Keep the comparison exact even when OCR splits off the digit.
    for box in FIRST:
        for row in d.ocr(box):
            if (
                650 < row["x"] < 714
                and 961 < row["y"] < 990
                and 19 < row["height"] < 49
                and normalized(row["text"]) in (word, "1" + word)
            ):
                return True
    return False


def prefix_fix(d, recipient, part):
    # iPadOS can capitalize the first letter. Remove our numeric guard only when it is visible.
    rows = d.ocr(INNER)
    require(
        len(rows) == 1
        and rows[0]["text"] in ("0" + part.rstrip(), "O" + part.rstrip())
        and rows[0]["x"] < 641
        and title_matches(d, recipient),
        "未确认英文草稿开头，请检查草稿。",
    )
    d.key("cmd+left")
    caret(d, 627)
    d.key("right")
    caret(d, 647)
    require(title_matches(d, recipient), "标题已变化。")
    d.key("backspace")
    time.sleep(0.15)
    d.key("cmd+right")
    time.sleep(0.24)


def compose(d, recipient, text, source):
    validate_message(recipient, text)
    parts = plan(text, source)
    # Bound the complete job before any input so a long string cannot leave a partial by design.
    budget = sum(
        2 if mode == "candidate" else (3 if mode == "english" else 1) for mode, _, _ in parts
    )
    budget += 4 if text[:1].isascii() and text[:1].islower() else 0
    require(budget <= 24, "请拆短消息或手动准备草稿。")
    frame = context(d, recipient)
    require(not bubble(d, frame, text, include_failed=True), "已显示同样内容，未重复起草。")
    blank(d, frame)
    prefix = ""
    for mode, expected, keys in parts:
        require(title_matches(d, recipient), "会话标题已变化，草稿可能不完整。")
        if prefix:
            row = editor(d, prefix.rstrip())
            caret(d, row["x"] + row["width"] + (8 if prefix.endswith(" ") else 0))
        if mode == "candidate":
            d.key(keys, literal=True)
            time.sleep(0.37)
            require(
                wait_for(lambda expected=expected: candidate(d, expected), 1.45)
                and title_matches(d, recipient),
                "未找到准确的首选拼音候选，未提交，请核对输入框。",
            )
            d.key("space")
        else:
            if mode == "english":
                d.key("ctrl+space")
                time.sleep(0.46)
            guard = not prefix and expected[0].islower()
            require(title_matches(d, recipient), "会话标题已变化。")
            d.key(("0" if guard else "") + keys, literal=True)
            time.sleep(0.42)
            if guard:
                prefix_fix(d, recipient, expected)
            if mode == "english":
                require(title_matches(d, recipient), "标题已变化，请检查输入法。")
                d.key("ctrl+space")
        prefix += expected
        time.sleep(0.32)
        editor(d, prefix.rstrip())
