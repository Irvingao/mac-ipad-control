"""Guard and serialize OCR, USB capture and the local Bluetooth HID reports."""

import fcntl
import os
import socket
import stat
import time
import unicodedata
from contextlib import contextmanager

from . import channel as w
from .channel import Stop, require
from .vision import Frame


def normalized(s):
    return "".join(unicodedata.normalize("NFKC", s).split()).casefold()


def request(op, args=None, hid=False):
    try:
        return w.request(op, args, hid)
    except socket.timeout:
        if op == "device_tool":
            raise Stop("等待 USB 画面超时，请解锁并检查数据线。") from None
        raise Stop("设备响应超时，请查看画面，勿重复提交。") from None
    except (ConnectionError, FileNotFoundError):
        raise Stop("服务未连接。请启动 iPad Control for Codex 并检查权限。") from None


def status():
    w.setup()
    return w.inspect(w.binding())[0]


def epoch(s):
    # macOS can report zero for both localChannelIDs, even when paired.
    return (
        s["codexPointerEpoch"],
        s["controlCID"],
        s["interruptCID"],
        (s.get("lastReconnect") or {}).get("at"),
    )


class Tablet:
    def __init__(self):
        self.target = w.binding()
        self.size = None
        self.source = None
        self.serial = None
        self.epoch = None
        self.commands = 0
        self.clicked = False
        self.wheeled = False
        self.typed = False
        self.submitted = False
        self.started = time.monotonic()
        s = self.check()
        self.epoch = epoch(s)
        self.serial = s["inputReports"]

    def check(self):
        require(time.monotonic() - self.started < 55, "定位时间过长，已停止，请核对画面。")
        s = w.check(self.target)
        if self.epoch is not None:
            require(
                self.epoch == epoch(s) and self.serial == s["inputReports"],
                "其他输入改变了位置或蓝牙已重新连接，请重新核对。",
            )
        return s

    def capture(self, op="screenshot", box=None):
        require(op in ("screenshot", "ocr"), "读取类型无效。")
        opts = {"scale": 1, "format": "jpeg"} if op == "screenshot" else {}
        if box is not None:
            require(
                len(box) == 4
                and all(type(v) is int for v in box)
                and 0 <= box[0] < box[2] <= 4096
                and 0 <= box[1] < box[3] <= 4096,
                "无效区域。",
            )
            opts["region"] = list(box)
        s = request("control_state")
        require(s.get("paused") is False and s.get("draining") is False, "控制已暂停。")
        r = request("device_tool", {"tool": op, "device": self.target.id, "arguments": opts})
        require(
            r.get("deviceID") == self.target.id and r.get("family") == "ipad",
            "USB 来源不是指定 iPad。",
        )
        age = r.get("frameAgeMs")
        require(
            r.get("state") == "ready"
            and r.get("sessionRunning") is True
            and type(age) in (int, float)
            and 0 <= age < 1250,
            "未取得实时画面，请先解锁并检查 USB。",
        )
        size = (r["width"], r["height"])
        require(
            all(type(n) is int for n in size) and size in ((1600, 1200), (1200, 1600)),
            "当前分辨率尚未校验，请核对显示设置。",
        )
        if self.size is None:
            self.size = size
        require(self.size == size, "屏幕方向已改变，请重新看屏。")
        tag = r.get("sourceTag")
        require(type(tag) is str and tag, "没有可核对的 USB 画面来源。")
        if self.source is None:
            self.source = tag
        require(tag == self.source, "USB 画面来源发生变化。")
        if box is not None:
            require(
                tuple(r.get("region", ())) == tuple(box)
                and box[2] <= size[0]
                and box[3] <= size[1],
                "采集范围改变。",
            )
        else:
            require(r.get("region") in (None, [], [0, 0, *size]), "预期整屏画面。")
        if op == "screenshot":
            crop = (box[2] - box[0], box[3] - box[1]) if box else size
            require(
                (r.get("imageWidth"), r.get("imageHeight")) == crop
                and r.get("mimeType") == "image/jpeg",
                "画面格式或像素比例异常。",
            )
        else:
            require(
                type(r.get("ocr")) is list
                and all(
                    isinstance(t, dict)
                    and isinstance(t.get("text"), str)
                    and all(
                        type(t.get(k)) in (float, int)
                        for k in ("x", "y", "width", "height", "confidence")
                    )
                    for t in r["ocr"]
                ),
                "无法核对识别结果。",
            )
        return r

    def image(self):
        return Frame(self.capture())

    def ocr(self, box=None):
        return self.capture("ocr", box)["ocr"]

    def fresh(self):
        self.capture("screenshot", (0, 0, 66, 66))

    def emit(self, mode, **data):
        self.check()
        require(
            self.size is not None
            and self.commands < 40
            and not self.clicked
            and not self.wheeled
            and not self.submitted
            and not self.typed,
            "本次动作已结束。",
        )
        fields = {
            "mode": mode,
            "epoch": self.epoch[0],
            "device": self.target.id,
            "expected": self.serial,
            **data,
        }
        if mode in ("left", "hover"):
            fields.update(width=self.size[0], height=self.size[1])
        count = data.get("repeat", 3 if mode == "left" else 1)
        if mode == "left":
            self.clicked = True
        if mode == "wheel":
            self.wheeled = True
        result = request("codex_pointer", fields, hid=True)
        self.commands += 1
        require(
            result.get("mode") == mode
            and result.get("device") == self.target.id
            and result.get("epoch") == self.epoch[0]
            and result.get("reports") == count
            and result.get("serial") == self.serial + count,
            "未确认本次输入，不会自动重试。",
        )
        self.serial += count

    def relative(self, x, y, count=1):
        require(
            type(x) is int
            and type(y) is int
            and -100 <= x <= 100
            and -100 <= y <= 100
            and (x or y)
            and type(count) is int
            and 1 <= count <= 12,
            "指针移动超出范围。",
        )
        self.emit("relative", dx=x, dy=y, repeat=count)

    def at(self, x, y, click=False):
        require(
            type(x) is int and type(y) is int and 0 <= x < self.size[0] and 0 <= y < self.size[1],
            "指针位置超出范围。",
        )
        self.emit("left" if click else "hover", x=x, y=y)

    def wheel(self, direction, steps):
        require(
            type(steps) is int and 1 <= steps <= 4 and direction in ("down", "up"), "滚动参数无效。"
        )
        self.emit("wheel", wheel=3 if direction == "down" else -3, repeat=steps * 3)

    def key(self, value, *, literal=False):
        require(
            self.size == (1600, 1200)
            and not (self.submitted or self.clicked or self.wheeled)
            and self.commands < 32,
            "键盘操作已结束或屏幕方向未核对。",
        )
        self.check()
        self.typed = True
        self.submitted = not literal and value == "return"
        self.commands += 1
        if literal:
            require(
                type(value) is str
                and 1 <= len(value) <= 32
                and value.isascii()
                and value.isprintable(),
                "仅支持单行可打印 ASCII。",
            )
        # A long report burst can lose a key-up. Bound each burst and explicitly release.
        pieces = [value[i : i + 4] for i in range(0, len(value), 4)] if literal else [value]
        for piece in pieces:
            self.check()
            increment = 2 * (len(piece) if literal else 1)
            try:
                result = w.keyboard(piece, literal=literal)
                require(
                    result.get("device") == "ipad"
                    and result.get("performed") == ("type" if literal else "key"),
                    "未确认键盘输入结果。",
                )
            except (Stop, OSError, ValueError, TypeError):
                # A lost reply is ambiguous. Never resend a key or a submission.
                try:
                    status = w.check(self.target)
                    if (
                        epoch(status) == self.epoch
                        and self.serial <= status["inputReports"] <= self.serial + increment
                    ):
                        w.release_keys()
                except (OSError, Stop, KeyError, ValueError, TypeError):
                    pass
                raise
            self.serial += increment
            time.sleep(0.041)
            self.check()
            released = w.release_keys()
            self.serial += 1
            require(released.get("inputReports") == self.serial, "键盘释放未确认，已停止。")
            self.check()


@contextmanager
def exclusive(path):
    require(w.owned(path.parent, True), "控制锁目录异常。")
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK, 0o600)
    try:
        st = os.fstat(fd)
        require(
            stat.S_ISREG(st.st_mode)
            and st.st_uid == os.geteuid()
            and st.st_nlink == 1
            and not st.st_mode & 0o077,
            "控制锁异常。",
        )
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Stop("此 iPad 正在接受其他操作。") from None
        yield
    finally:
        os.close(fd)


@contextmanager
def locked():
    w.setup()
    with exclusive(w.BASE / "control.lock"):
        if w.LEGACY.is_dir():
            with exclusive(w.LEGACY / "control.lock"):
                yield Tablet()
        else:
            yield Tablet()
