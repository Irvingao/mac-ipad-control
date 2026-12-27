"""Single low-risk shortcut through the installed stdio server, even in a stale Codex session."""

import argparse
import json
import subprocess
from pathlib import Path

SERVER = Path.home() / "Library/Application Support/Local iPad Control/ipad_control.py"
SHORTCUTS = {
    "status": ("ipad_connection", {}),
    "wechat-status": ("ipad_status", {}),
    "open": ("open_wechat", {}),
    "chats": ("wechat_chats", {}),
    "contacts": ("wechat_contacts", {}),
    "file-helper": ("wechat_file_helper", {}),
    "down": ("ipad_scroll", {"contacts": True, "direction": "down"}),
    "up": ("ipad_scroll", {"contacts": True, "direction": "up"}),
}


def invoke(action, steps=1):
    name, arguments = SHORTCUTS[action]
    if name == "ipad_scroll":
        arguments = dict(arguments, steps=steps)
    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "mac-ipad-shortcut", "version": "1.0.0"},
            },
        },
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": name, "arguments": arguments},
        },
    ]
    raw = "".join(json.dumps(v) + "\n" for v in requests)
    result = subprocess.run(
        ["/usr/bin/python3", "-IB", str(SERVER)],
        input=raw,
        text=True,
        capture_output=True,
        timeout=90,
        check=True,
    )
    lines = [json.loads(line) for line in result.stdout.splitlines()]
    entry = next(v["result"] for v in lines if v.get("id") == 2)
    print(entry["content"][0]["text"])
    return int(bool(entry.get("isError")))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=SHORTCUTS)
    parser.add_argument("--steps", type=int, choices=range(1, 5), default=1)
    args = parser.parse_args()
    if args.steps != 1 and args.action not in ("up", "down"):
        parser.error("--steps is only for up and down")
    try:
        raise SystemExit(invoke(args.action, args.steps))
    except (OSError, ValueError, KeyError, IndexError, StopIteration, subprocess.SubprocessError):
        raise SystemExit("未能确认工具结果。请检查连接和当前页面，勿重复提交。") from None
