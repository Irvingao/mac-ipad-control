# 安装、升级和回退

先按 [README](../README.md) 完成准备。以下命令均在仓库根目录执行。部署前可用 `make check` 离线检查，不会连接真实设备。

## 1. 上游与设备

1. 在 Apple 芯片 Mac 上安装命令行开发工具和 [上游 Beta 6](https://github.com/qianfengXY/ipad-iphone-use/releases/tag/v0.1.0-beta.6)。请使用发布方提供的校验文件核对下载。
2. 保留原版路径 `/Applications/iPad & iPhone Use.app`。应用首次启用服务会请求蓝牙和摄像头权限。USB 画面通过 AVFoundation 读取，这项授权同时允许使用 Mac 摄像头。
3. 连接数据线，在 iPad 上解锁并按系统提示确认信任。在上游应用配对并登记一台主 iPad。核对双方配对码。若 iPad 主动配对提示不支持，可在配对窗口内从 Mac 的蓝牙设置发起。不要删除其他设备的配对。
4. 确认预览工作后退出原版。上游绝对坐标标定可能不适用当前系统。本地指针需要已登记设备、实时 USB 画面和正常蓝牙通道。

## 2. 构建独立 Mac 应用

```sh
make check
make app
/usr/bin/python3 -IB scripts/install.py app
/usr/bin/python3 -IB scripts/install.py app --apply
open "$HOME/Applications/iPad Control for Codex.app"
```

`make app` 需要网络，取得并检查固定的上游提交、比较五个客户端文件，核对原应用版本和签名。构建保留上游采集组件、框架、启动器和系统构建号检查。新菜单栏应用和蓝牙组件使用本机签名。未使用开发者证书或 Apple 公证。

脚本保留现有兼容版本，不覆盖正在使用的应用。重复构建请指定空的输出目录，例如 `/usr/bin/python3 -IB scripts/build_app.py --out build/review`。日常更新 Python 工具和技能无需换签应用。

本地版首次运行需由设备所有者允许蓝牙与摄像头。请保留原应用，两个版本使用同一份登记和运行锁。若想停止后续输入，在 Mac 菜单栏选「暂停控制」。未添加系统登录项。

## 3. 部署 MCP 和技能

```sh
/usr/bin/python3 -IB scripts/install.py install
/usr/bin/python3 -IB scripts/install.py install --apply
/usr/bin/python3 -IB scripts/install.py configure
/usr/bin/python3 -IB scripts/install.py configure --apply
```

- `install` 检查唯一的上游登记和蓝牙绑定，按本机实际数据生成私有 `binding.json`。名称和设备身份改变会停止控制。它还安装代码和技能。已有同名技能时先审查预览。启动器会核对本地版本目录内的文件和内容摘要。如果文件缺失或内容发生变化，请先检查安装目录和源码，勿直接更改版本编号。
- `configure` 只处理标准形式的 `deviceuse` 和 `ipad_control` 条目。调整前会生成私有快照。遇到其他命令、重复段或不明布局会停止。Codex 配置采用 `$CODEX_HOME`，未设置时使用 `~/.codex`。
- 仅更新技能可用 `/usr/bin/python3 -IB scripts/install.py skill --apply`。技能依赖已安装的服务。
- 从旧的本地测试版升级时，先预览 `install --adopt-legacy`。仅当需要迁移旧 `ipad_wechat` 服务时，使用 `configure --migrate-wechat`。它保留两项旧工具名称，改用同一套新检查。新安装无需这两个选项。

打开新对话让客户端重新发现工具。以下命令可单独检查本机服务，第二条会在设备上读取部分画面。

```sh
/usr/bin/python3 -IB skills/mac-ipad-control/scripts/quick.py status
/usr/bin/python3 -IB skills/mac-ipad-control/scripts/quick.py wechat-status
```

## 本地文件

| 位置 | 用途 |
| --- | --- |
| `~/Applications/iPad Control for Codex.app` | 已签名的本地菜单栏应用 |
| `~/Library/Application Support/Local iPad Control/` | 私有绑定、运行版本、控制锁、安装前快照 |
| `~/Library/Application Support/io.github.qianfengxy.ipad-iphone-use/` | 上游登记与本地套接字，由应用管理 |
| `$CODEX_HOME/skills/mac-ipad-control/` | 可直接调用的技能及低风险快捷脚本 |

## 排查

| 现象 | 先检查 |
| --- | --- |
| 已配对但键鼠不通 | iPad 的蓝牙列表中轻点已配对的 Mac。确认没有其他键鼠模拟程序占用通道 |
| 通道就绪却读不到画面 | 确认解锁，重新插好数据线，检查本地版摄像头授权。状态工具不会凭连接推断屏幕可读 |
| 指针定位中断 | 等动画结束，避免同时移动鼠标或旋转设备。确认当前页面后再定位 |
| 工具提示服务版本不对 | 退出原版后启动本地版。两个版本不要同时运行 |
| 搜索或输入法候选不符 | 停止当前操作，检查简体拼音、ABC 顺序、已有草稿和页面语言。不要直接回车 |
| 画面或配置变化 | 停止操作，核对实际设备、分辨率和配置。避免盲目重绑或替换整个配置文件 |

## 回退

每次实际更新会打印一个恢复编号。按时间倒序处理，先预览每个编号，再确认执行。将下方示意值改为当次安装打印的编号。

```sh
id='REPLACE_WITH_SNAPSHOT_ID'
/usr/bin/python3 -IB scripts/install.py restore --snapshot "$id"
/usr/bin/python3 -IB scripts/install.py restore --snapshot "$id" --apply
```

恢复前会检验目标及快照的内容。后续已被手动编辑的文件不会被自动覆盖。恢复也会产生新的快照。恢复运行配置后退出本地菜单栏应用，再启动原版并打开新对话。蓝牙配对、USB 信任、旧版本和原应用均保留。快照不包含系统蓝牙密钥。
