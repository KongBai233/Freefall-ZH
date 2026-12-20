import FreefallClient
import FreefallCore
import SwiftUI

/// Step 3, Voice: the talk shortcut, then speech to text. The on-device
/// models are the installer from Settings > Voice (`SpeechModels`): size,
/// installed state, the recommended default, download progress and Cancel.
/// Nothing downloads until the user picks a model, and nothing is bundled in
/// the DMG; every file is checked against its SHA-256 by the brain before it
/// counts. Continuing with no model is fine: speech then goes to the cloud,
/// or the user types instead.
extension OnboardingView {
    @ViewBuilder var voiceStep: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack(spacing: 10) {
                Text("按住").font(.system(.title3, weight: .semibold)).foregroundStyle(OB.ink)
                if state.companion.talk == .defaultTalk {
                    OBKeycap(text: "⌃ control")
                    Text("+").font(.title3).foregroundStyle(OB.ink2)
                    OBKeycap(text: "space")
                } else {
                    OBKeycap(text: state.companion.talk.display)
                }
                Text("即可在任意应用中说话。").font(.system(.title3, weight: .semibold)).foregroundStyle(OB.ink)
            }
            .accessibilityElement(children: .ignore)
            .obLabel("在任意应用中按住 \(state.companion.talk.chineseWords) 即可说话。可在「设置 → 快捷键」中更改。")

            speechModelList

            OBSwitch(title: "同时朗读回答", detail: "默认关闭。回答始终显示在屏幕上，开启后也会朗读。",
                     isOn: $state.voiceOn, hint: "开启或关闭朗读。回答始终以文字显示在屏幕上。")
            if state.voiceOn {
                HStack(spacing: 12) {
                    OBSegments(label: "朗读声音", options: [(SpeechSettings.Engine.system, "本机"), (.openai, "OpenAI")],
                               selection: Binding(get: { state.voiceEngine }, set: { e in
                                   state.voiceEngine = e
                                   state.voiceName = ""
                               }))
                    Button { state.playTestReply() } label: {
                        Label("试听示例回答", systemImage: "speaker.wave.2.fill").labelStyle(.titleAndIcon)
                    }
                    .buttonStyle(OBSecondaryButton())
                    .obControl("试听示例回答", hint: "使用所选声音朗读一句示例，无需麦克风。")
                }
                Text(voiceNote).font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
            }
        }
        .onAppear { if !isStatic { speech.refresh() } }
    }

    var voiceNote: String {
        if state.voiceEngine == .system { return "在本机朗读，内容留在本机。" }
        return state.keyIsSaved("OPENAI_API_KEY")
            ? "每条回答的文字都会发送给 OpenAI。" : "此功能需要 OpenAI 密钥。在添加密钥前，回答会在本机朗读。"
    }

    // MARK: Speech to text

    @ViewBuilder var speechModelList: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("语音转文字").font(.system(.headline)).foregroundStyle(OB.ink)
                .obLabel("语音转文字").accessibilityAddTraits(.isHeader)
            if !speech.available {
                Text("本机语音识别要求后端使用 Python 3.12 或 3.13。你仍可使用云端识别，也可稍后在「设置 → 语音」中配置。")
                    .font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
            } else if speech.needsRuntime {
                Text("当前后端未包含本机语音识别。Freefall.dmg 包含此功能。你也可以使用云端识别。")
                    .font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
            }
            VStack(spacing: 0) {
                ForEach(Array(LocalSpeechModel.all.enumerated()), id: \.element.id) { i, m in
                    if i > 0 { Rectangle().fill(OB.line).frame(height: 1).padding(.leading, 14) }
                    speechRow(m)
                }
                Rectangle().fill(OB.line).frame(height: 1).padding(.leading, 14)
                cloudRow
            }
            .background(RoundedRectangle(cornerRadius: 14).fill(OB.card))
            .overlay(RoundedRectangle(cornerRadius: 14).stroke(OB.line, lineWidth: 1))
            Text(speechNote).font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
        }
    }

    var speechNote: String {
        state.speechModel.isEmpty
            ? "选择模型后才会下载。你可以先继续，稍后在「设置 → 语音」中选择。"
            : "使用本机语音识别时，语音留在本机，实时模式不可用。转写文字仍会发送给所选模型。"
    }

    func speechRow(_ m: LocalSpeechModel) -> some View {
        let s = speech.state(m.id)
        let inUse = state.speechModel == m.id && s == .ready
        return HStack(spacing: 12) {
            Image(systemName: inUse ? "checkmark.circle.fill" : "waveform")
                .font(.system(size: 15, weight: .semibold))
                .foregroundStyle(inUse ? OB.accentText : OB.ink2)
                .frame(width: 22).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(m.name).font(.system(.body, weight: .semibold)).foregroundStyle(OB.ink)
                    Text(m.isDefault ? "推荐 · \(m.size)" : m.size).font(.callout).foregroundStyle(OB.ink2)
                }
                if case .downloading(let p) = s {
                    HStack(spacing: 8) {
                        OBProgressBar(value: p).frame(width: 180)
                        Text("正在下载 \(Int(p * 100))%").font(.callout.monospacedDigit()).foregroundStyle(OB.ink2)
                    }
                } else if case .failed(let why) = s {
                    Text(why).font(.callout).foregroundStyle(OB.ink).fixedSize(horizontal: false, vertical: true)
                } else {
                    Text(m.chineseNote).font(.callout).foregroundStyle(OB.ink2).lineLimit(1)
                }
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 8)
            speechAction(m, s, inUse: inUse)
        }
        .padding(.horizontal, 12).padding(.vertical, 8)
        .accessibilityElement(children: .contain)
    }

    @ViewBuilder func speechAction(_ m: LocalSpeechModel, _ s: SpeechModelState, inUse: Bool) -> some View {
        switch s {
        case .checking, .unavailable:
            if speech.available && !speech.needsRuntime && !isStatic { ProgressView().controlSize(.small) }
        case .missing, .failed:
            Button(s == .missing ? "下载" : "重试") { download(m) }
                .buttonStyle(OBSecondaryButton())
                .disabled(speech.working != nil || speech.needsRuntime || !speech.available)
                .obControl("下载 \(m.name)", hint: "从 Hugging Face 下载一次，共 \(m.size)。校验所有文件后，语音即可留在本机。")
        case .downloading:
            Button("取消") { speech.cancel() }
                .buttonStyle(OBSecondaryButton())
                .obControl("取消下载", hint: "停止下载 \(m.name)，并清理未完成的文件。")
        case .ready:
            if inUse {
                OBStatusTag(on: true, onText: "使用中").obLabel("正在使用 \(m.name)")
            } else {
                Button("使用") { state.speechModel = m.id }
                    .buttonStyle(OBSecondaryButton())
                    .obControl("使用 \(m.name)", hint: "已安装在本机，可在本机将语音转成文字。")
            }
        }
    }

    func download(_ m: LocalSpeechModel) {
        speech.install(m.id) { [state] in state.speechModel = m.id }
    }

    var cloudRow: some View {
        let on = state.speechModel.isEmpty
        return HStack(spacing: 12) {
            Image(systemName: on ? "checkmark.circle.fill" : "cloud")
                .font(.system(size: 15, weight: .semibold)).foregroundStyle(on ? OB.accentText : OB.ink2)
                .frame(width: 22).accessibilityHidden(true)
            VStack(alignment: .leading, spacing: 2) {
                Text("云端").font(.system(.body, weight: .semibold)).foregroundStyle(OB.ink)
                Text("无需下载。语音会随请求发送给你同意的服务商。")
                    .font(.callout).foregroundStyle(OB.ink2).fixedSize(horizontal: false, vertical: true)
            }
            .accessibilityElement(children: .combine)
            Spacer(minLength: 8)
            if on {
                OBStatusTag(on: true, onText: "使用中").obLabel("正在使用云端语音转写")
            } else {
                Button("使用") { state.speechModel = "" }
                    .buttonStyle(OBSecondaryButton())
                    .obControl("使用云端语音转写", hint: "语音会随请求发送至云端。")
            }
        }
        .padding(.horizontal, 12).padding(.vertical, 8)
    }
}

/// A thin progress bar drawn in SwiftUI (so it also renders to PNG).
struct OBProgressBar: View {
    let value: Double
    var body: some View {
        GeometryReader { g in
            ZStack(alignment: .leading) {
                Capsule().fill(OB.line)
                Capsule().fill(OB.action).frame(width: g.size.width * min(1, max(0, value)))
            }
        }
        .frame(height: 6)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("下载进度")
        .accessibilityValue("\(Int(value * 100)) percent")
    }
}
