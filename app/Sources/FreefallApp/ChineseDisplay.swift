import Foundation
import FreefallCore

// Display labels are separate from the strings stored in settings and sent to the backend.
extension OnboardingStep {
    var chineseName: String {
        switch self {
        case .agent: return "模型"
        case .share: return "数据共享"
        case .permissions: return "权限"
        case .voice: return "语音"
        case .practice: return "练习"
        }
    }
}

extension OnboardingTab {
    var chineseName: String {
        switch self {
        case .agent: return OnboardingStep.agent.chineseName
        case .permissions: return OnboardingStep.permissions.chineseName
        case .voice: return OnboardingStep.voice.chineseName
        }
    }
}

extension AgentCLI {
    var chineseButtonTitle: String {
        switch self {
        case .codex: return "使用 ChatGPT"
        case .claude: return "添加 Anthropic 密钥"
        case .antigravity: return "添加 Gemini 密钥"
        }
    }

    var chineseCardLine: String {
        switch self {
        case .codex: return "通过 Codex 命令行工具使用你的 ChatGPT 订阅，无需 API 密钥。"
        case .claude: return "Anthropic 仅允许其自家应用使用 Claude 订阅。请添加 Anthropic API 密钥。"
        case .antigravity: return "Freefall 暂不支持 Antigravity，可使用 Gemini API 密钥。"
        }
    }
}

let chineseChatGPTExplainer = "通过已登录的 Codex 命令行工具使用你的 ChatGPT 订阅来规划任务，无需 API 密钥。登录凭据由 Codex 保管。"

extension ChatGPTPlan.SignIn {
    var chineseSummary: String {
        switch self {
        case .unchecked: return "正在查找 Codex 命令行工具"
        case .missing: return "未找到 Codex 命令行工具。请先安装，再在终端运行 codex login。"
        case .chatgpt: return "已找到 Codex 命令行工具，并已使用 ChatGPT 登录。"
        case .apiKey: return "Codex 当前使用 API 密钥登录。要使用订阅，请使用 ChatGPT 登录。"
        case .signedOut: return "已找到 Codex 命令行工具。请使用 ChatGPT 登录，以使用你的订阅。"
        case .unknown: return "已找到 Codex 命令行工具，无法确认登录状态。"
        }
    }
}

extension KeyCheck.Verdict {
    var chineseMessage: String {
        switch self {
        case .valid: return "密钥已验证并存入钥匙串。"
        case .limited: return "密钥已接受并保存，但服务商报告已超出限额或余额不足。"
        case .refused: return "服务商拒绝了此密钥。请检查后重新粘贴。"
        case .unreachable: return "无法验证密钥。请检查网络后重试，或跳过验证直接保存。"
        case .notVerified: return "密钥已存入钥匙串，自定义服务地址未能验证它。"
        }
    }
}

extension PointerTolerance {
    var chineseTitle: String {
        switch self {
        case .sensitive: return "灵敏"
        case .standard: return "标准"
        case .assistive: return "辅助设备"
        }
    }

    var chineseNote: String {
        switch self {
        case .sensitive: return "指针稍有移动就会停止任务。"
        case .standard: return "指针短距离移动后会停止任务。"
        case .assistive: return "适用于手柄、头部追踪等辅助指针。轻微漂移会被忽略，主动移动仍会停止任务。"
        }
    }
}

extension Step.Status {
    var chineseName: String {
        switch self {
        case .done: return "已完成"
        case .active: return "执行中"
        case .waiting: return "等待确认"
        case .todo: return "待执行"
        case .failed: return "失败"
        }
    }
}

extension LocalSpeechModel {
    var chineseNote: String {
        switch id {
        case "parakeet:v3": return "速度快、识别准确，支持 25 种欧洲语言。"
        case "canary:180m-flash": return "速度最快，可能漏掉更多词。支持英语、法语、德语和西班牙语，默认使用 Mac 的系统语言。"
        case "whisper:small": return "体积最小，支持 99 种语言。在 Intel Mac 上每句约 2 秒，对单个词的识别较弱。"
        case "whisper:turbo": return "识别准确，支持 99 种语言。在 Intel Mac 上每句约 10 秒，最多占用 4 GB 内存。"
        default: return note
        }
    }
}

func chineseProviderName(_ name: String) -> String {
    switch name {
    case "Local": return "本机（Ollama）"
    case "Demo": return "演示模型"
    case ChatGPTPlan.providerName: return "ChatGPT 订阅"
    default: return name
    }
}

var chineseControlPermissionName: String {
    ControlPermission.name() == ControlPermission.overrideName ? "系统与应用保护覆盖" : "辅助功能"
}

var chineseControlPermissionNote: String? {
    guard ControlPermission.note() != nil else { return nil }
    return "此版本 macOS 将这项权限列在「系统与应用保护覆盖」下。你可以只对指定应用选择「先询问」或「随时允许」。"
}

func chineseStaleGrantNote(_ grants: InputReadiness.Permissions) -> String? {
    var missing: [String] = []
    if !grants.screenRecordingWorks { missing.append("屏幕录制") }
    if !grants.accessibility { missing.append(chineseControlPermissionName) }
    guard !missing.isEmpty else { return nil }
    return "如果系统设置里已开启授权，macOS 可能保留了旧版 Freefall。请在「\(missing.joined(separator: "、"))」中用 − 移除旧条目，再用 + 添加当前版本，然后退出并重新打开 Freefall。"
}

extension Step {
    /// Older histories keep the action label saved by that version of Freefall.
    var displayText: String {
        if let translated = Self.olderActionNames[text] { return translated }
        for (english, chinese) in Self.olderActionPrefixes where text.hasPrefix(english) {
            return chinese + text.dropFirst(english.count)
        }
        return text
    }

    private static let olderActionNames = [
        "Clicked": "已点击", "Double-clicked": "已双击", "Scrolled": "已滚动", "Dragged": "已拖动",
        "Moved": "已移动", "Done": "已完成", "Looked closer": "已查看细节", "Pressed": "已按下",
        "Focused": "已聚焦", "Pointed": "已指向目标", "Cleared the drawings": "已清除标注",
    ]
    private static let olderActionPrefixes = [
        ("Typed ", "输入了 "), ("Pressed ", "按下 "), ("Said ", "说了 "),
        ("Opened ", "打开了 "), ("Pointed at ", "指向了 "), ("Waited ", "等待了 "),
    ]
}

let chineseDiagnosticDescription = "报告包含 Freefall 和 macOS 的版本、操作模式、模型名称、权限、密钥保存状态、最近任务的状态和后端错误日志。报告不含密钥、请求文字或屏幕内容。"

extension Shortcut {
    var chineseWords: String {
        words.replacingOccurrences(of: ", ", with: "、")
            .replacingOccurrences(of: " and ", with: " 加 ")
            .replacingOccurrences(of: "Space", with: "空格键")
    }
}
