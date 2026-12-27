# Mac iPad Control

[English](README.en.md) · [安装与回退](docs/installation.md) · [工具参考](docs/tools.md) · [测试说明](docs/testing.md) · [MIT](LICENSE)

在 Mac 上用自然语言操作一台已配对的 iPad。USB 数据线提供实时画面，蓝牙发送键盘、鼠标和滚轮信号。项目包含一个本地 MCP 服务、一个 Codex 技能和用于构建 Mac 菜单栏应用的源码。

> 在 Codex 里试试「用 $mac-ipad-control 看看 iPad 上的微信是否打开。如果已打开，进入通讯录并往下翻一下，别点联系人。」

项目基于 [iPad & iPhone Use 0.1.0 Beta 6](https://github.com/qianfengXY/ipad-iphone-use/tree/73e7ca2e92d50e629fb76f95324e0e2a8b386191)。通过相对鼠标移动和画面反馈定位光标，适合上游绝对坐标未标定的场景。开源代码可免费使用，不需要另购键鼠模拟软件。使用的 AI 客户端或模型可能有独立计费。

## 能做什么

| 操作 | 如何确认 |
| --- | --- |
| 检查连接 | 分别检查 USB、系统配对、蓝牙输入通道、暂停状态和设备身份 |
| 查看局部或整屏 | 从有线连接读取新画面。坐标使用原始整屏像素 |
| 指向或单击 | 识别唯一文字、光标轨迹或控件的悬停变化。无法确认落点时停止 |
| 向上、向下滚动 | 匹配滚动前后的多行文字，返回位移和方向，不返回行内容 |
| 打开微信和切换标签 | 先辨识当前页面，检查目标应用、标题和选中标签 |
| 打开文件传输助手 | 用微信全局搜索，核对内置「功能」分组、名称、图标和标题 |
| 准备或发送短消息 | 草稿与发送分开。发送须明确授权，复核标题、正文和一次性凭据 |

## 适用范围

- Apple 芯片 Mac、macOS 26、命令行开发工具、系统 Python 3.9 或更新版本，以及支持 MCP 的 Codex 客户端。
- 一台已在上游应用登记的 iPad。保持解锁、亮屏、用 USB 数据线连接，蓝牙也要连通。无需 AirPlay、通用控制或通用剪贴板。
- 实机验证覆盖 macOS 26.4、1600 × 1200 横屏和简体中文微信。通用指针还识别 1200 × 1600 的竖屏画面，竖屏未完成同等实测。其他分辨率会停止。
- 文字输入适用于已聚焦的单行消息框。支持常用简体汉字、短英文及数字。输入法、主题、字号和微信版本会影响识别。遇到登录、锁屏、同名联系人或不明结果时，请先核对。

## 从源码安装

先把[上游 Beta 6](https://github.com/qianfengXY/ipad-iphone-use/releases/tag/v0.1.0-beta.6) 安装到 `/Applications`，按上游说明配对并登记 iPad。确认能看到有线画面，退出原版应用，保留原应用和配对。以下命令仅在本机构建和安装。

```sh
git clone https://github.com/Irvingao/mac-ipad-control.git
cd mac-ipad-control
make check
make app
/usr/bin/python3 -IB scripts/install.py app --apply
open "$HOME/Applications/iPad Control for Codex.app"
```

在 Mac 上允许本地版使用蓝牙和摄像头。摄像头授权也允许该应用访问 Mac 摄像头。两版共用运行锁，勿同时打开。确认 iPad 已连接，再运行以下命令。

```sh
/usr/bin/python3 -IB scripts/install.py install
/usr/bin/python3 -IB scripts/install.py install --apply
/usr/bin/python3 -IB scripts/install.py configure
/usr/bin/python3 -IB scripts/install.py configure --apply
```

无 `--apply` 时只预览。安装命令会输出本地恢复编号，建议保留。打开新的 Codex 对话，输入 `$mac-ipad-control 检查 iPad 连接`。需要更多细节时请看[安装与回退](docs/installation.md)。

## 低开销的微信路径

优先使用返回状态的专用工具，确实需要看屏时再取局部图像。文件助手使用 `⌘F` 和简体拼音 `wenjian`，确认「文件」后只选取内置功能分组中匹配完整名称和图标的结果。同一连接短时间内可复用已核验的会话。输入法转换和图像分析在 Mac 上执行。

`wechat_prepare` 核对已有草稿或在空框起草，**不会发送**。只有用户指定收件人、正文并明确要求发送时，才可使用同一连接的 `wechat_send`。凭据仅供一次提交，最长有效 120 秒。超时或无法看到结果时先检查，禁止自动重发。看到发送气泡并不能证明对方收到或已读。

## 隐私与边界

此 MCP 服务通过标准输入输出通信，不开放 TCP 端口，不在项目中存储聊天、截图或设备标识。实际绑定和备份保存在本机私有目录。截图工具会把选定画面返回给客户端，消息参数也会经过客户端。请按客户端的数据保留规则处理，不要在公开工单中上传私人内容。详见[安全说明](SECURITY.md)。

开发者可从 [CONTRIBUTING.md](CONTRIBUTING.md) 开始。构建脚本固定上游提交并在独立目录生成本机签名的应用。仓库不分发本机可执行文件、上游应用或用户数据。上游版权和归属见 [NOTICE](NOTICE)。
