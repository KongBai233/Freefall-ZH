import FreefallClient
import FreefallCore
import SwiftUI

/// Settings: 700 x 520, sidebar + grouped forms.
struct SettingsView: View {
    enum Pane: String, CaseIterable, Identifiable {
        case general = "General", voice = "Voice", models = "Models", safety = "Safety", shortcuts = "Shortcuts", privacy = "Privacy", about = "About"

        var title: String {
            switch self {
            case .general: return "通用"
            case .voice: return "语音"
            case .models: return "模型"
            case .safety: return "安全"
            case .shortcuts: return "快捷键"
            case .privacy: return "隐私"
            case .about: return "关于"
            }
        }
        var id: String { rawValue }
        var icon: (String, Color) {
            switch self {
            case .general: return ("gearshape.fill", .gray)
            case .voice: return ("mic.fill", P.canopy)
            case .models: return ("cpu", P.sky)
            case .safety: return ("shield.fill", P.hold)
            case .shortcuts: return ("command", .gray)
            case .privacy: return ("lock.fill", P.landed)
            case .about: return ("info", .gray)
            }
        }
    }

    @ObservedObject var state: AppState
    @ViewState var pane: Pane? = .general
    @StateObject var mic = MicrophonePermission()
    @StateObject var appNotes = AppNotesModel()
    @ViewState var reportNote: String?
    @ViewState var noteApp = ""
    @ViewState var noteText = ""
    /// The app whose notes Remove is about to delete (asks first).
    @ViewState var removeNotesApp: String?

    var body: some View {
        NavigationSplitView {
            List(Pane.allCases, selection: $pane) { p in
                Label {
                    Text(p.title).font(T.body)
                } icon: {
                    Image(systemName: p.icon.0).font(.system(size: 10, weight: .semibold)).foregroundStyle(.white)
                        .frame(width: 20, height: 20)
                        .background(RoundedRectangle(cornerRadius: 5).fill(p.icon.1.opacity(0.85)))
                }
                .tag(p)
            }
            .navigationSplitViewColumnWidth(170)
        } detail: {
            Group {
                switch pane ?? .general {
                case .general: general
                case .models: models
                case .safety: safety
                case .privacy: privacy
                case .shortcuts: shortcuts
                case .voice: voice
                case .about: about
                }
            }
            .formStyle(.grouped)
            .toggleStyle(CanopySwitch())
            .safeAreaInset(edge: .top, spacing: 0) {
                Text((pane ?? .general).title).font(T.title).foregroundStyle(P.ink)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .padding(.horizontal, 20).padding(.top, 14)
            }
        }
        .tint(P.canopy)
        .frame(width: 700, height: 520)
    }

    var general: some View {
        Form {
            Section(header: FormHeader("操作行为")) {
                LabeledContent("操作模式") {
                    ModeSegments(mode: $state.mode, driveAllowed: state.driveConsent).frame(width: 320)
                }
                VStack(alignment: .leading, spacing: 2) {
                    HStack {
                        Text("速度").accessibilityHidden(true)
                        Spacer()
                        Text("稳妥").font(T.caption).foregroundStyle(P.ink3)
                        Slider(value: $state.speed, in: 0...1, step: 0.5).frame(width: 150)
                            .accessibilityLabel("速度")
                        Text("快").font(T.caption).foregroundStyle(P.ink3)
                    }
                    Text("稳妥模式会在每一步之后等待屏幕画面稳定。").font(T.callout).foregroundStyle(P.ink2)
                }
                Toggle("显示桌面助手", isOn: $state.showBuddy)
                Toggle("空闲时跟随光标", isOn: $state.followCursor)
            }
            Section(header: FormHeader("屏幕标注")) {
                Toggle(isOn: $state.drawingOn) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("允许 Freefall 在屏幕上标注")
                        Text("可显示方框、箭头、步骤编号、便笺和文字回答。按 Esc 清除全部，也可以单击关闭某一项。")
                            .font(T.callout).foregroundStyle(P.ink2)
                    }
                }
                Toggle(isOn: $state.drawingsVisible) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("让模型看到自己的标注")
                        Text("开启后，截图会包含标注，方便模型核对位置。隐私模式下始终隐藏标注。")
                            .font(T.callout).foregroundStyle(P.ink2)
                    }
                }
                Picker("指针速度", selection: $state.cursorSpeed) {
                    Text("慢").tag(Theme.Buddy.Speed.slow)
                    Text("正常").tag(Theme.Buddy.Speed.normal)
                    Text("快").tag(Theme.Buddy.Speed.fast)
                }
                .pickerStyle(.segmented)
            }
            startupSection
            safetySection
            brainSection
            Section(header: FormHeader("初始设置")) {
                LabeledContent("首次引导") {
                    Button("重新打开首次引导") { state.runOnboarding() }
                        .accessibilityHint("从头打开首次引导，保留已保存的设置和授权。")
                }
            }
        }
    }

    var safetySection: some View {
        Section(header: FormHeader("安全")) {
            Toggle(isOn: $state.confirmRisky) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("发送、删除、付款或输入密码前先确认")
                    Text("关闭后，Freefall 仅在退出应用或关闭窗口、标签页前询问。").font(T.callout).foregroundStyle(P.ink2)
                }
            }
            Stepper(value: $state.countdown, in: 1...10) {
                VStack(alignment: .leading, spacing: 2) {
                    HStack { Text("确认倒计时"); Spacer(); Text("\(state.countdown) s").font(T.mono.monospacedDigit()).foregroundStyle(P.ink2) }
                    Text("设置等待确认的时间。未在倒计时内选择「立即执行」时，操作将取消。").font(T.callout).foregroundStyle(P.ink2)
                }
            }
            Toggle(isOn: $state.driveConsent) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("允许接管模式")
                    Text("接管模式会使用实际的鼠标和键盘。连按两次 Esc 即可停止。").font(T.callout).foregroundStyle(P.ink2)
                }
            }
            LabeledContent("停止") { Text("连按两次 Esc，始终有效").foregroundStyle(P.ink2) }
            VStack(alignment: .leading, spacing: 4) {
                Picker("指针移动容差", selection: $state.pointerTolerance) {
                    ForEach(PointerTolerance.allCases, id: \.self) { Text($0.chineseTitle).tag($0) }
                }
                .pickerStyle(.segmented)
                Text(state.pointerTolerance.chineseNote + " 适用于接管和试运行模式。").font(T.callout).foregroundStyle(P.ink2)
            }
        }
    }

    var brainSection: some View {
        Section(header: FormHeader("后端")) {
            LabeledContent("后端") {
                HStack(spacing: 8) {
                    statusDot
                    TextField("", text: $state.brainURL).font(T.mono).textFieldStyle(.roundedBorder).frame(width: 230)
                    if case .unreachable = state.status { Button("重试") { state.connect() } }
                }
            }
            if let note = state.brainNote {
                Text(note).font(T.callout).foregroundStyle(P.ink2).textSelection(.enabled)
            }
            Toggle(isOn: $state.autoStartBrain) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("自动启动后端")
                    Text("本机后端地址无响应时，Freefall 会使用你选择的模型和密钥启动后端。")
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
            LabeledContent("服务商与模型") {
                HStack {
                    Picker("", selection: Binding(get: { state.provider }, set: { name in
                        state.provider = name
                        state.model = ModelChoice.preselectedModel(provider: name)
                        state.brainSettingsChanged()
                    })) {
                        ForEach(BrainLaunch.providers, id: \.name) { Text(chineseProviderName($0.name)).tag($0.name) }
                    }.labelsHidden().frame(width: 110)
                    TextField("", text: $state.model).font(T.mono).textFieldStyle(.roundedBorder).frame(width: 130)
                        .onSubmit { state.brainSettingsChanged() }
                }
            }
            ModelPicksNote(provider: state.provider, model: state.model)
            ChatGPTPlanRow(state: state)
        }
    }

    var statusDot: some View {
        let (text, color): (String, Color) = {
            switch state.status {
            case .connected: return ("已连接", P.landed)
            case .connecting: return ("正在连接", P.hold)
            case .unreachable: return ("无法连接", P.cutaway)
            case .off: return ("未连接", P.ink3)
            }
        }()
        return HStack(spacing: 5) {
            Circle().fill(color).frame(width: 6, height: 6)
            Text(text).font(T.caption).foregroundStyle(P.ink2)
        }
    }

    @ViewState var keyDraft = KeychainDraft()
    @ViewState var keyAccount = "OPENAI_API_KEY"

    var models: some View {
        Form {
            brainSection
            Section(header: FormHeader("API 密钥")) {
                Picker("密钥", selection: $keyAccount) {
                    ForEach(BrainLaunch.keyAccounts, id: \.self) { Text($0).font(T.mono) }
                }
                .onChange(of: keyAccount) { _, _ in
                    keyDraft = KeychainDraft()
                }
                if KeychainStore.has(account: keyAccount) && !keyDraft.replacing {
                    LabeledContent("已存入钥匙串") {
                        Button("更换") { keyDraft.beginReplacement() }
                    }
                } else {
                    HStack {
                        SecureField("粘贴密钥", text: $keyDraft.value)
                        Button("保存") {
                            if keyDraft.save(using: { KeychainStore.save($0, account: keyAccount) }) {
                                state.keySaved(account: keyAccount)
                            }
                        }.disabled(!keyDraft.canSave)
                    }
                }
                if keyDraft.saveFailed { Text("无法存入钥匙串，请重试。").foregroundStyle(.red) }
                Text("密钥保存在登录钥匙串中。Freefall 仅通过进程环境变量，将所选模型的密钥以及语音功能所需的 OpenAI 密钥交给它在本机启动的后端。密钥不会通过网络发送，也不会写入文件或日志。保存密钥或更换模型会重启该后端。自行启动的后端和远程后端使用各自的环境变量。")
                    .font(T.callout).foregroundStyle(P.ink2)
            }
        }
    }

    var safety: some View { Form { safetySection } }

    var privacy: some View {
        Form {
            Section(header: FormHeader("发送到本机以外的数据")) {
                Picker("共享范围", selection: $state.captureMode) {
                    Text("整个屏幕").tag(CaptureMode.screen)
                    Text("隐私模式：单个应用").tag(CaptureMode.app)
                }
                if state.captureMode == .app {
                    Picker("要共享的应用", selection: $state.privateApp) {
                        Text("选择应用").tag("")
                        ForEach(Self.appChoices(state.privateApp), id: \.self) { Text($0).tag($0) }
                    }
                }
                Text(state.sendingText + "。").font(T.callout).foregroundStyle(P.ink2)
                Text(state.captureMode == .screen
                     ? "Freefall 工作时，会将当前显示器上所有窗口的画面，以及你的语音和当前应用的文字发送给模型。"
                     : "只发送所选应用的窗口画面，其他区域会遮黑。Freefall 也只在该应用中读取信息和操作。")
                    .font(T.callout).foregroundStyle(P.ink2)
                if state.companion.memoryEnabled {
                    Text(state.shownRecipients.isEmpty ? Disclosure.chineseMemoryLocal : Disclosure.chineseMemorySent)
                        .font(T.callout).foregroundStyle(P.ink2)
                }
                if appNotes.answer.enabled, !appNotes.answer.apps.isEmpty {
                    Text(Disclosure.appNotesLine(recipient: state.notesRecipient, simplifiedChinese: true))
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
            Section(header: FormHeader("模型可见内容")) {
                Toggle("让模型看到 Freefall", isOn: $state.letModelSeeFreefall)
                Text("关闭后，截图会隐藏桌面助手、浮动提示和菜单栏面板。").font(T.callout).foregroundStyle(P.ink2)
            }
            memorySection
            appNotesSection
            Section(header: FormHeader("权限")) {
                let granted = state.currentPermissions()
                permissionRow("屏幕录制", granted.screenRecordingWorks) {
                    PermissionsModel.open("Privacy_ScreenCapture")
                }
                permissionRow(chineseControlPermissionName, granted.accessibility) {
                    PermissionsModel.open("Privacy_Accessibility")
                }
                if let note = chineseControlPermissionNote {
                    Text(note).font(T.callout).foregroundStyle(P.ink2)
                }
                if let stale = chineseStaleGrantNote(granted) {
                    Text(stale).font(T.callout).foregroundStyle(P.ink2)
                }
                permissionRow("麦克风", mic.status == .authorized,
                              button: mic.status == .notDetermined ? "允许" : "打开") {
                    Task { await mic.resolve { PermissionsModel.open("Privacy_Microphone") } }
                }
                .disabled(mic.requesting)
                .onAppear { mic.refresh() }
                .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
                    mic.refresh()
                }
            }
        }
    }

    /// Running apps for the Private mode picker, keeping the saved one listed.
    static func appChoices(_ saved: String) -> [String] {
        var apps = AppState.shareableApps()
        if !saved.isEmpty, !apps.contains(saved) { apps.insert(saved, at: 0) }
        return apps
    }

    func permissionRow(_ name: String, _ ok: Bool, button: String = "打开", action: @escaping () -> Void) -> some View {
        LabeledContent(name) {
            HStack {
                Image(systemName: ok ? "checkmark.circle.fill" : "circle").foregroundStyle(ok ? P.landed : P.ink3)
                Button(button, action: action)
            }
        }
    }

    var shortcuts: some View {
        Form {
            Section(header: FormHeader("快捷键")) {
                LabeledContent("按住说话") {
                    ShortcutRecorder(current: state.companion.talk, others: [state.companion.stop, state.companion.open],
                                     clearable: false) { s in
                        if let s { state.companion.talk = s }
                    }
                }
                LabeledContent("打开命令输入框") {
                    ShortcutRecorder(current: state.companion.open, others: [state.companion.talk, state.companion.stop],
                                     clearable: true) { s in
                        state.companion.open = s
                    }
                }
                if let note = state.openShortcutNote { Text(note).font(T.callout).foregroundStyle(P.cutaway) }
                LabeledContent("停止所有操作") { Keycap(text: "Esc Esc") }
                LabeledContent("备用停止快捷键") {
                    ShortcutRecorder(current: state.companion.stop, others: [state.companion.talk, state.companion.open],
                                     clearable: true) { s in
                        state.companion.stop = s
                    }
                }
                LabeledContent("确认／取消") { HStack { Keycap(text: "Return"); Keycap(text: "Esc") } }
                if let note = state.shortcutNote { Text(note).font(T.callout).foregroundStyle(P.cutaway) }
                Text("连按两次 Esc 始终会停止所有操作，此快捷键无法更改。不能使用已被 macOS 占用的快捷键，例如聚焦搜索、截图和切换应用。")
                    .font(T.callout).foregroundStyle(P.ink2)
                if state.companion.talk != .defaultTalk {
                    Button("恢复 ⌃Space") { state.companion.talk = .defaultTalk }.buttonStyle(LinkButton())
                }
            }
        }
    }

    @ViewState var microphoneList: [AudioInputDevice] = []

    var voice: some View {
        Form {
            Section(header: FormHeader("语音")) {
                Picker("麦克风", selection: Binding(get: { state.companion.microphoneUID ?? "" },
                                                        set: { state.companion.microphoneUID = $0.isEmpty ? nil : $0 })) {
                    Text("系统默认").tag("")
                    ForEach(microphoneList) { Text($0.name).tag($0.uid) }
                    if let uid = state.companion.microphoneUID, MicrophoneChoice.resolve(uid: uid, in: microphoneList) == nil {
                        Text("设备未连接，使用系统默认设备").tag(uid)
                    }
                }
                LabeledContent("音频格式") { Text("24 kHz 单声道，每段 40 毫秒").font(T.mono).foregroundStyle(P.ink2) }
                Text("按住说话快捷键时启用麦克风。实时模式开启期间麦克风会保持启用。所选麦克风断开时会改用系统默认设备。")
                    .font(T.callout).foregroundStyle(P.ink2)
            }
            Section(header: FormHeader("语音转文字")) {
                Toggle(isOn: Binding(get: { state.voiceLocal }, set: { on in state.setVoiceLocal(on) })) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("语音留在本机")
                        Text("本机的 Whisper 服务（\(BrainLaunch.Voice.localURL)）会把语音转成文字。语音不会上传至云端，转写文字仍会发给所选模型。实时模式需要传输语音，因此开启此选项时不可用。服务只需设置一次，参见 README 中的 “Voice that stays on your Mac” 一节。")
                            .font(T.callout).foregroundStyle(P.ink2)
                        if let m = LocalSpeechModel.named(state.speechModel) {
                            // The model wins over this switch, so off here does not mean Live can start.
                            Text("下方「语音识别」已选用 \(m.name)。使用该模型期间，实时模式始终不可用。")
                                .font(T.callout).foregroundStyle(P.ink2)
                        }
                    }
                }
                Picker("口语语言", selection: Binding(get: { state.voiceLanguage }, set: { code in
                    state.voiceLanguage = code
                    state.brainSettingsChanged()
                })) {
                    ForEach(BrainLaunch.Voice.languages, id: \.code) { Text($0.code.isEmpty ? "自动检测" : (Locale(identifier: "zh-CN").localizedString(forIdentifier: $0.code) ?? $0.name)).tag($0.code) }
                }
                Text("选择你说的语言，用于语音转写和帮助模型理解请求。此设置适用于 Freefall 启动的后端。")
                    .font(T.callout).foregroundStyle(P.ink2)
            }
            SpeechRecognitionSection(state: state)
            Section(header: FormHeader("语音朗读")) {
                Toggle(isOn: $state.voiceOn) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("朗读回答")
                        Text("默认关闭。回答始终显示在屏幕上，开启后也会朗读。")
                            .font(T.callout).foregroundStyle(P.ink2)
                    }
                }
                Picker("朗读引擎", selection: $state.voiceEngine) {
                    Text("本机").tag(SpeechSettings.Engine.system)
                    Text("OpenAI（云端）").tag(SpeechSettings.Engine.openai)
                }
                .disabled(!state.voiceOn)
                .onChange(of: state.voiceEngine) { _, _ in state.voiceName = "" }
                Picker("语音", selection: $state.voiceName) {
                    Text("默认").tag("")
                    if state.voiceEngine == .system {
                        ForEach(SystemSpeech.voices, id: \.id) { v in Text(v.name).tag(v.id) }
                    } else {
                        ForEach(SpeechSettings.cloudVoices, id: \.self) { Text($0.capitalized).tag($0) }
                    }
                }
                .disabled(!state.voiceOn)
                HStack {
                    Text("语速").accessibilityHidden(true)
                    Spacer()
                    Text("慢").font(T.caption).foregroundStyle(P.ink3)
                    Slider(value: $state.voiceRate, in: 0...1).frame(width: 150)
                        .accessibilityLabel("语速")
                    Text("快").font(T.caption).foregroundStyle(P.ink3)
                }
                .disabled(!state.voiceOn)
                LabeledContent("试听") {
                    Button("试听示例回答") { state.playTestReply() }
                        .accessibilityHint("使用所选声音朗读一句示例，无需麦克风。")
                }
                .disabled(!state.voiceOn)
                Text(state.voiceEngine == .system
                     ? "在本机朗读，无需密钥，内容留在本机。按说话快捷键或 Esc 可立即停止。"
                     : (KeychainStore.has(account: "OPENAI_API_KEY")
                        ? "回答文字会使用你的 OpenAI 密钥发送到 OpenAI，并边接收边播放。按说话快捷键或 Esc 可立即停止。"
                        : "请在「设置 → 模型」添加 OpenAI 密钥。在此之前，回答会在本机朗读。"))
                    .font(T.callout).foregroundStyle(P.ink2)
            }
        }
        .onAppear { microphoneList = state.microphones.inputDevices() }
    }

    @ViewState var launchAtLogin = false
    @ViewState var launchNote: String?

    var startupSection: some View {
        Section(header: FormHeader("启动")) {
            Toggle("登录时打开 Freefall", isOn: Binding(get: { launchAtLogin }, set: { on in
                state.loginItem.set(on)
                launchAtLogin = state.loginItem.isOn
                launchNote = state.loginItem.note
            }))
            if let launchNote { Text(launchNote).font(T.callout).foregroundStyle(P.ink2) }
            Toggle(isOn: $state.updateDaily) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("每天检查一次更新")
                    Text("向 GitHub 查询是否有已签名的新版本。发现更新时会通知你，确认后才下载。关闭后，可右键单击菜单栏图标，选择「检查更新」手动查询。")
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
        }
        .onAppear {
            launchAtLogin = state.loginItem.isOn
            launchNote = state.loginItem.note
        }
    }

    @ViewState var memoryContents = MemoryStore.Contents()

    var memorySection: some View {
        Section(header: FormHeader("记忆")) {
            Toggle(isOn: $state.companion.memoryEnabled) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("记住我的近期任务和偏好")
                    Text("记忆只保存在本机的 ~/.freefall/memory.json 中，仅你可以读取。每次请求会附带一份简短摘要，帮助所选模型结合你的情况制定计划。")
                        .font(T.callout).foregroundStyle(P.ink2)
                }
            }
            if memoryContents.isEmpty {
                Text("还没有记忆。").font(T.callout).foregroundStyle(P.ink3)
            } else {
                ForEach(memoryContents.preferences) { e in
                    LabeledContent("偏好") { Text(e.text).font(T.callout).lineLimit(2).textSelection(.enabled) }
                }
                ForEach(memoryContents.tasks) { e in
                    LabeledContent("任务") { Text(e.text).font(T.callout).lineLimit(1).truncationMode(.middle).textSelection(.enabled) }
                }
            }
            Button("清除记忆") {
                state.clearMemory()
                memoryContents = state.memory.load()
            }
            .disabled(memoryContents.isEmpty)
        }
        .onAppear { memoryContents = state.memory.load() }
    }

    /// Per-app notes (#143): the brain keeps them and sends an app's notes
    /// only while that app is the one Freefall works in or the one in front.
    var appNotesSection: some View {
        Section(header: FormHeader("应用专用备注")) {
            Text("给模型写只适用于某个应用的说明，例如邮件签名格式。仅当 Freefall 正在操作该应用，或该应用位于前台时，才会随请求附上它的备注。备注无法关闭操作确认。")
                .font(T.callout).foregroundStyle(P.ink2)
            Text(Disclosure.appNotesLine(recipient: state.notesRecipient, simplifiedChinese: true)).font(T.callout).foregroundStyle(P.ink2)
            if !appNotes.answer.enabled {
                Text("后端配置已关闭应用备注（app_notes = false），因此不会发送备注。")
                    .font(T.callout).foregroundStyle(P.ink3)
            }
            ForEach(appNotes.answer.appNames, id: \.self) { app in
                LabeledContent(app) {
                    HStack(alignment: .top) {
                        VStack(alignment: .leading, spacing: 2) {
                            // Keyed by position, never by the text: two equal notes
                            // would make SwiftUI log a fault that quotes them.
                            ForEach(Array((appNotes.answer.apps[app] ?? []).enumerated()), id: \.offset) { _, line in
                                Text(line).font(T.callout).lineLimit(2).textSelection(.enabled)
                            }
                        }
                        Button("移除") { removeNotesApp = app }
                            .disabled(appNotes.working)
                    }
                }
            }
            Picker("应用", selection: $noteApp) {
                Text("选择正在运行的应用").tag("")
                ForEach(appNotes.choices, id: \.self) { Text($0).tag($0) }
            }
            TextField("备注", text: $noteText, prompt: Text("单行，最多 200 个字符"))
            Button("添加备注") {
                appNotes.add(app: noteApp, note: noteText) { ok in if ok { noteText = "" } }
            }
            .disabled(appNotes.working || noteApp.isEmpty || noteText.trimmingCharacters(in: .whitespaces).isEmpty)
            if let why = appNotes.error { Text(why).font(T.callout).foregroundStyle(.red) }
        }
        .confirmationDialog(
            "移除「\(removeNotesApp ?? "此应用")」的所有备注？",
            isPresented: Binding(get: { removeNotesApp != nil }, set: { if !$0 { removeNotesApp = nil } }),
            titleVisibility: .visible
        ) {
            Button("移除全部备注", role: .destructive) {
                if let app = removeNotesApp { appNotes.remove(app: app) }
                removeNotesApp = nil
            }
            Button("取消", role: .cancel) { removeNotesApp = nil }
        } message: {
            Text("此应用的所有备注都将被删除，且无法撤销。")
        }
        .onAppear {
            appNotes.refreshChoices()
            appNotes.refresh()
        }
    }

    var about: some View {
        Form {
            Section {
                HStack(spacing: 12) {
                    DropMark(size: 36)
                    VStack(alignment: .leading) {
                        Text("Freefall").font(T.title)
                        Text("版本 \(Freefall.version)。开源，支持多种模型。").font(T.callout).foregroundStyle(P.ink2)
                    }
                }
            }
            Section(header: FormHeader("遇到问题？")) {
                HStack {
                    Button("复制诊断报告") { reportNote = state.pasteboard.write(state.diagnosticReport()) ? "已复制" : "无法复制" }
                    if let reportNote { Text(reportNote).font(T.caption).foregroundStyle(P.ink2) }
                }
                Text(chineseDiagnosticDescription).font(T.callout).foregroundStyle(P.ink2)
            }
        }
    }
}
