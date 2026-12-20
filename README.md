# Freefall 中文增强版

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/freefall-logo-dark.png">
    <img src="assets/freefall-logo-light.png" alt="Freefall" width="280">
  </picture>
</p>

用中文说出或输入你想做的事，让 Mac 帮你操作当前窗口。读长文时可以说「下翻半页」，查资料时可以说「打开查找栏」。想自己动手，也可以让它在屏幕上指出下一步该点哪里。

[下载安装包](#下载安装包) · [从源码安装](#从源码安装) · [中文口令](#中文口令) · [接入外部工具](#接入外部工具) · [定时任务](#定时任务) · [常见问题](#常见问题)

> 本项目基于 [Freefall v0.3.0](https://github.com/walidboulanouar/freefall/tree/8fc22dd0255aebf05d1aa777dd2920ebdcdd472a) 独立维护。上游安装包不包含这里新增的功能。

## 下载安装包

**[下载 Freefall 中文增强版 v0.3.0-zh.1（DMG，约 155 MB）](https://github.com/KongBai233/Freefall-ZH/releases/download/v0.3.0-zh.1/Freefall-ZH-0.3.0-zh.1-arm64.dmg)**

适用于 Apple 芯片的 Mac，要求 macOS 14 或更高版本。已内置 Python 和后台服务，无需安装开发工具。

1. 下载 DMG 和 [SHA256SUMS 校验文件](https://github.com/KongBai233/Freefall-ZH/releases/download/v0.3.0-zh.1/SHA256SUMS)，放在同一目录。在该目录打开终端，运行 `shasum -a 256 -c SHA256SUMS`，确认结果为 `OK`。
2. 双击 DMG，将 Freefall.app 拖入「应用程序」，推出磁盘映像。
3. 从「应用程序」启动 Freefall，按中文引导设置模型和权限。

**签名提示**　本版采用本地临时签名，未使用 Apple Developer ID 签名，也未经过 Apple 公证。首次打开可能被 macOS 拦截，请先核对来源并阅读[发布说明](https://github.com/KongBai233/Freefall-ZH/releases/tag/v0.3.0-zh.1)。

## 中文版有哪些变化

| 功能 | 可以做什么 |
| --- | --- |
| 简体中文界面 | 用中文完成首次引导、设置模型和语音，查看操作确认、权限提示与任务历史 |
| 中文快捷口令 | 常用指令在本机匹配，命中后无需大模型规划，仍经过安全检查 |
| 外部工具 | 通过 MCP 协议连接本机程序或远程服务，让模型调用指定工具 |
| 定时任务 | 按时间运行已保存的例程或文字请求，支持后台执行和演练 |

## 从源码安装

适用于 **Apple 芯片的 Mac，macOS 14 或更高版本**。准备好包含 Swift 6 或更高版本的 Apple 命令行工具，以及 Python 3.11 以上版本（含 3.11）或 [uv](https://docs.astral.sh/uv/)。

如果还没安装 Apple 命令行工具，在终端执行 `xcode-select --install`，安装完成后用 `swift --version` 检查版本。

```bash
git clone https://github.com/KongBai233/Freefall-ZH.git
cd Freefall-ZH
make app
open app/build/Freefall.app
```

首次构建需要联网下载依赖。请保留源码目录和其中的 `.venv`，应用会从这里启动后台服务。下文的命令都在项目根目录执行。

## 第一次体验

1. **先看演练。** DMG 用户可从首次引导查看演示。源码用户可在终端运行 `make demo`。演练使用模拟模型，无需填写密钥。
2. **再试文字。** 从菜单栏打开 Freefall，在「设置」中选择模型。打开浏览器的普通网页，输入「打开查找栏」，检查页面是否出现查找框。
3. **最后试语音。** 在语音设置里选择支持中文的识别引擎，按界面提示使用语音快捷键。先试「往下滑」，再试「往上滑三下」。

macOS 会根据功能请求权限。麦克风用于听取指令，屏幕录制用于识别画面，辅助功能用于操作界面。只给你实际使用的功能授权。

## 中文口令

| 场景 | 可以直接说 |
| --- | --- |
| 浏览网页 | 刷新页面、返回上一页、前进、新标签页 |
| 查找内容 | 查找、打开查找栏、页内查找 |
| 控制阅读位置 | 往下滑一点、往上滑三下、下翻半页、向上翻两页 |
| 继续上次滚动 | 再滑一点 |
| 调用已保存的例程 | 运行 晨间巡检（需先保存同名例程） |

浏览器专用口令会检查当前应用。多步请求可能交给规划模型处理。**口令匹配在本机完成，不代表语音识别和整个任务都离线。**

## 接入外部工具

MCP 是让不同应用调用工具的通用协议。Freefall 可以启动本机工具服务，也可以连接远程服务。仅从用户配置文件 `~/.config/freefall/config.toml` 读取这些连接，项目目录里的 `freefall.toml` 不会生效。

以下是配置示例，默认关闭。先替换成可信程序的实际路径，确认需要传递的参数，再把 `disabled` 改为 `false`。

```toml
[mcp_servers.notes]
command = "/absolute/path/to/notes-server"
args = []
disabled = true
```

运行 `.venv/bin/freefall mcp-tools` 查看能发现哪些工具。此命令可能启动已启用的服务。需要传入凭据时，用 `env_keys` 指定环境变量名。不要将密钥写入仓库，也不要把未经核实的工具标记为只读。

## 定时任务

例如，每周一到周五上午 9 点演练一次「检查今日日程」。这里使用 `dry-run`，用于检查执行计划。实际读取日历还需要相应的应用权限或工具连接。

```bash
.venv/bin/freefall schedule add 晨间巡检 --cron "0 9 * * 1-5" --request "检查今日日程" --mode dry-run
.venv/bin/freefall schedule list
.venv/bin/freefall schedule disable 晨间巡检
```

最后一行会停用示例任务。要重新启用，运行 `.venv/bin/freefall schedule enable 晨间巡检`。同名任务会被覆盖，添加前请先检查列表。

- 定时调度依赖 Freefall 后台服务运行。任务保存在本机的 `~/.freefall/schedules.json`。
- `background` 模式会尝试实际操作。请先演练，确认范围后再启用。请求中不要放入密码、令牌或验证码。

## 隐私与安全

使用云端模型时，任务文本、屏幕内容或语音可能发往所选服务。请先关闭敏感窗口，核对模型与语音设置。只想查看操作位置时可选引导模式。遇到误操作，**连按两次 Esc** 停止任务。

## 常见问题

**为什么打开后还是英文？**  
请确认启动的是本页 DMG 安装的应用或源码目录中的 `app/build/Freefall.app`。上游原版可能与中文版同名。模型回复、第三方工具输出和少数底层错误仍可能是英文。

**界面能打开，却无法操作窗口？**  
源码用户可运行 `make doctor`，重点查看 Freefall.app 自身的权限和模型状态。终端获得的权限不能替代应用权限。重新构建后若权限失效，请在系统设置中重新检查。

**找不到后台服务？**  
DMG 用户请确认应用已完整复制到「应用程序」。源码用户如果移动过项目目录，在新位置重新运行 `make app`，再启动生成的应用。

## 开发与反馈

运行 `make test` 执行项目测试。中文增强功能的专项用例包括 [中文口令](tests/test_instant_chinese.py)、[外部工具](tests/test_external_mcp.py) 和 [定时任务](tests/test_scheduler.py)。

欢迎通过 [Issues](https://github.com/KongBai233/Freefall-ZH/issues) 反馈问题。请附上 macOS 版本、复现步骤、预期结果和实际表现，先遮住截图及日志中的个人信息。

## 致谢与许可

感谢 [Freefall 原作者与贡献者](https://github.com/walidboulanouar/freefall)。本项目沿用 [MIT 许可证](LICENSE)，保留原版权声明与提交历史。
