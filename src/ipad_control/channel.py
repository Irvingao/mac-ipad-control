"""Local transport for the primary tablet registered by iPad & iPhone Use beta 6."""

import ctypes
import hashlib
import json
import os
import plistlib
import re
import socket
import stat
import time
from dataclasses import dataclass
from pathlib import Path

APP = Path.home() / "Applications/iPad Control for Codex.app"
SUPPORT = Path.home() / "Library/Application Support"
ROOT = SUPPORT / "io.github.qianfengxy.ipad-iphone-use"
RUN = ROOT / "run"
BASE = SUPPORT / "Local iPad Control"
LEGACY = SUPPORT / "Local iPad WeChat"
BINDING = BASE / "binding.json"
LIB = ctypes.CDLL(None, use_errno=True)


class Stop(Exception):
    """A precondition failed. Messages must contain no screen contents or credentials."""


def require(condition, message):
    if not condition:
        raise Stop(message)


def owned(path, directory=False):
    s = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    return kind(s.st_mode) and s.st_uid == os.geteuid() and not s.st_mode & 0o022


def private_json(path):
    require(owned(path) and not path.stat().st_mode & 0o077, "设备登记文件权限异常。")
    with open(path, "rb") as stream:
        data = stream.read(262145)
    require(len(data) <= 262144, "登记文件过大。")
    record = json.loads(data)
    require(isinstance(record, dict), "设备登记文件格式不正确。")
    return record


@dataclass(frozen=True)
class Binding:
    id: str
    name: str


def registration():
    """Recompute the public upstream DeviceProfile.identity and compare both routes."""
    reg = private_json(ROOT / "registry.json")
    peer = private_json(RUN / "peer.json")
    items = [v for v in reg["devices"] if v.get("wire") == "ipad"]
    require(len(items) == 1, "需要唯一的主 iPad 登记记录。")
    d = items[0]
    reason = "USB 与蓝牙登记不匹配，已停止。"
    require(
        d.get("family") == "ipad"
        and all(
            peer.get(k) and d.get(k) == peer[k] for k in ("family", "usbID", "address", "name")
        ),
        reason,
    )
    address = d["address"].lower().replace(":", "").replace("-", "")
    usb = d["usbID"].lower()
    require(re.fullmatch("[0-9a-f]{12}", address) and re.fullmatch("[0-9a-f]{64}", usb), reason)
    identifier = hashlib.sha256(f"ipaduse-device-v1\n{address}\n{usb}".encode()).hexdigest()[:24]
    require(
        identifier == d.get("id")
        and isinstance(d["name"], str)
        and d["name"].strip()
        and len(d["name"]) <= 256,
        reason,
    )
    return Binding(identifier, d["name"])


def binding():
    require(BINDING.exists(), "尚未绑定 iPad，请先预览并完成 scripts/install.py install。")
    b = private_json(BINDING)
    current = registration()
    require(
        b == {"version": 1, "id": current.id, "name": current.name},
        "登记信息与本机绑定的 iPad 不一致。请核对设备和名字，勿自动换机。",
    )
    return current


def setup():
    for path in (BASE, ROOT, RUN, RUN / "hid"):
        require(owned(path, True), "本地服务目录权限异常。")
    require(owned(APP, True) and owned(APP / "Contents/MacOS/DeviceUseApp"), "本地应用权限异常。")
    info = plistlib.loads((APP / "Contents/Info.plist").read_bytes())
    require(
        info["CFBundleIdentifier"] == "local.codex.ipadcontrol"
        and str(info["CFBundleVersion"]) == "6"
        and info["CFBundleShortVersionString"] == "0.1.0",
        "本地应用版本已改变，请先核对兼容性。",
    )
    # Darwin limits Unix socket names. Only the private stdio process changes directory.
    os.chdir(RUN)


def _exchange(op, fields, hid):
    dest = "hid/ipadused.sock" if hid else "ipadused.sock"
    require(Path.cwd().samefile(RUN), "服务路径不匹配。")
    s = os.lstat(dest)
    require(
        stat.S_ISSOCK(s.st_mode) and s.st_uid == os.geteuid() and not s.st_mode & 0o077,
        "本地服务身份异常。",
    )
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(30 if op == "device_tool" else (7 if not hid or op == "type" else 3))
        sock.connect(dest)
        uid, gid = ctypes.c_uint32(), ctypes.c_uint32()
        require(
            LIB.getpeereid(sock.fileno(), ctypes.byref(uid), ctypes.byref(gid)) == 0
            and uid.value == os.geteuid(),
            "无法验证本地服务身份。",
        )
        sock.sendall(json.dumps({"op": op, "args": fields}, separators=(",", ":")).encode() + b"\n")
        with sock.makefile("rb") as stream:
            line = stream.readline(5_000_000)
        require(line.endswith(b"\n"), "服务响应过大或不完整，勿重复提交。")
        response = json.loads(line)
        require(
            isinstance(response, dict)
            and response.get("ok") is True
            and isinstance(response.get("result"), dict),
            "本地设备服务未完成操作，请核对连接和画面。",
        )
        return response["result"]


def request(op, args=None, hid=False):
    fields = args or {}
    if hid:
        require(op in ("status", "codex_pointer"), "不支持的蓝牙操作。")
    elif op == "device_tool":
        require(
            fields.get("tool") in ("screenshot", "ocr") and fields.get("device") == binding().id,
            "不支持的读取操作。",
        )
    else:
        require(op in ("control_activity", "control_state", "list_devices"), "不支持的读取操作。")
    return _exchange(op, fields, hid)


def keyboard(value, *, literal=False):
    """Internal only. No arbitrary chords, line breaks, tabs or clipboard operations."""
    if literal:
        require(
            type(value) is str and re.fullmatch(r"[ -~]{1,32}", value), "输入包含不支持的字符。"
        )
        return _exchange("type", {"text": value}, True)
    require(
        value
        in (
            "cmd+h",
            "cmd+space",
            "cmd+f",
            "cmd+left",
            "cmd+right",
            "right",
            "cmd+a",
            "backspace",
            "space",
            "return",
            "ctrl+space",
            "escape",
        ),
        "不支持的按键。",
    )
    return _exchange("key", {"key": value}, True)


def release_keys():
    # Upstream host_verify sends one neutral keyboard report on the active session.
    deadline = time.clock_gettime(time.CLOCK_UPTIME_RAW) + 1.25
    return _exchange("host_verify", {"deadlineUptime": deadline}, True)


def inspect(target):
    inv = request("list_devices")
    matches = [d for d in inv["devices"] if d.get("id") == target.id]
    require(
        len(matches) == 1
        and matches[0].get("name") == target.name
        and matches[0].get("family") == "ipad",
        "当前设备与绑定信息不符。",
    )
    d = matches[0]
    a = request("control_activity")
    try:
        s = request("status", hid=True)
    except (OSError, Stop):
        s = {}
    ready = (
        s.get("backend") == "classic_hid"
        and s.get("state") == "ready"
        and all(s.get(k) is True for k in ("connected", "control", "interrupt"))
        and s.get("hostHeld") is False
        and all(type(s.get(k)) is int and s[k] >= 0 for k in ("controlCID", "interruptCID"))
    )
    local = (
        s.get("codexPointerVersion") == 1
        and isinstance(s.get("codexPointerEpoch"), str)
        and bool(s["codexPointerEpoch"])
        and type(s.get("inputReports")) is int
    )
    busy = (
        a.get("draining") is not False
        or bool(a.get("clients"))
        or inv.get("activeDevice") not in (None, target.id)
        or bool(d.get("owner") or d.get("checkingInput"))
    )
    r = {
        "wired": d.get("wired") is True,
        "paired": d.get("paired") is True and d.get("pairingSource") == "system",
        "bluetooth": ready,
        "paused": a.get("paused") is not False or (RUN / "control-paused").exists(),
        "other_session": busy,
        "local_pointer": local,
    }
    for condition, hint in (
        (r["paused"], "已暂停，请在 Mac 菜单栏手动恢复。"),
        (busy, "有其他设备或客户端正在操作。"),
        (not r["wired"], "请连接登记的 iPad 数据线并解锁。"),
        (not r["paired"], "请检查 iPad 和 Mac 的系统蓝牙配对。"),
        (not local, "请确认本地版 iPad Control for Codex 正在运行，原版已退出。"),
        (not ready, "在 iPad 蓝牙设置中轻点已配对的 Mac，无需忽略设备。"),
    ):
        if condition:
            r["hint"] = hint
            break
    r["channels_ready"] = "hint" not in r
    return r, s


def check(target):
    require(binding() == target, "绑定在本次操作中发生了变化。")
    state, hid = inspect(target)
    require(state["channels_ready"], state.get("hint", "控制不可用。"))
    return hid
