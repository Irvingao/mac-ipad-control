# Mac iPad Control

[简体中文](README.md) · [Installation and rollback](docs/installation.md) · [MCP tools](docs/tools.md) · [Testing](docs/testing.md) · [MIT](LICENSE)

Control one registered iPad from a Mac using USB for live frames and a paired Bluetooth keyboard and pointer for input. This repository contains a local stdio MCP server, a Codex skill, native image analysis and a build script for a side-by-side macOS app based on [iPad & iPhone Use beta 6](https://github.com/qianfengXY/ipad-iphone-use/tree/73e7ca2e92d50e629fb76f95324e0e2a8b386191).

> Try “Use $mac-ipad-control to check whether WeChat is visible on my iPad. If it is, open Contacts and scroll down once without opening anyone’s profile.”

The pointer controller moves in small relative steps, checks the actual cursor or hover effect in the USB image, then issues one click. Scroll feedback reports matching-row counts and displacement. It keeps row contents local. Dedicated WeChat tools check the application, navigation bar, chat title and draft.

## Requirements and tested scope

Use Apple silicon, macOS 26, Command Line Tools, Python 3.9 or newer, a USB data cable and a Bluetooth pairing. Codex is the target MCP client. The bridge is MIT-licensed and does not require paid keyboard software. Your AI client may have separate usage fees.

The hardware test covered macOS 26.4 and a 1600 × 1200 iPad in landscape with Simplified Chinese WeChat. Pointer code also accepts 1200 × 1600 portrait, with limited validation. Other resolutions stop. WeChat shortcuts depend on the measured landscape layout and keyboard language. This project does not unlock or log into a device.

## Setup

Install [upstream beta 6](https://github.com/qianfengXY/ipad-iphone-use/releases/tag/v0.1.0-beta.6) under `/Applications`. Pair and register your primary iPad there first, confirm that wired preview works, then quit the original app. Keep it installed.

```sh
git clone https://github.com/Irvingao/mac-ipad-control.git
cd mac-ipad-control
make check
make app
/usr/bin/python3 -IB scripts/install.py app --apply
open "$HOME/Applications/iPad Control for Codex.app"
```

Approve Bluetooth and camera access in macOS for the local app. Camera permission also covers Mac cameras. Keep the iPad unlocked and connected. The local app shares the upstream registration and service lock. Run only one app at a time.

```sh
/usr/bin/python3 -IB scripts/install.py install
/usr/bin/python3 -IB scripts/install.py install --apply
/usr/bin/python3 -IB scripts/install.py configure
/usr/bin/python3 -IB scripts/install.py configure --apply
```

Without `--apply`, the installer previews changes. Save the printed restore IDs. In a new Codex conversation ask `$mac-ipad-control` to check connectivity. You can also run the following read-only check.

```sh
/usr/bin/python3 -IB skills/mac-ipad-control/scripts/quick.py status
```

To undo changes, run `/usr/bin/python3 -IB scripts/install.py restore --snapshot ID` for each restore ID, newest first, then append `--apply` to each verified preview. The installer refuses to overwrite later edits. Quit the local app before launching the original. Old releases, backups and Bluetooth pairing are retained.

## Messaging and privacy

Use local status tools first and request small screen regions when necessary. The built-in file helper is selected through the WeChat Functions section. Its name, icon and title must match. Other chats must already be open and unambiguous.

`wechat_prepare` can compose or review one short line. It never sends. Use `wechat_send` only for an explicitly authorized recipient and exact body. The single-use ticket expires after 120 seconds. Inspect uncertain results and never retry automatically. An outgoing bubble is local UI evidence only.

The bridge uses local Unix sockets and stdio. Screenshots requested through MCP and message arguments reach the client. Keep device bindings, screenshots, backups, logs and credentials out of reports. See [security](SECURITY.md), [contributing](CONTRIBUTING.md) and [attribution](NOTICE).
