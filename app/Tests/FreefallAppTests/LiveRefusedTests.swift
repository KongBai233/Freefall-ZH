import FreefallCore
import Testing
@testable import FreefallApp

/// #1237: Live is refused while the voice stays on this Mac, and the refusal
/// names the setting that keeps it there. It used to name the "Voice stays on
/// this Mac" switch every time, also when that switch was off.
@MainActor
@Suite struct LiveRefusedTests {
    /// Live asked for and refused: nothing opened, no consent asked.
    func refused(model: String = "", voiceLocal: Bool = false, brain: Bool? = nil) -> (short: String, full: String) {
        let state = onboardingState()
        state.speechModel = model
        state.voiceLocal = voiceLocal
        state.brainReportsVoiceLocal = brain
        state.setLive(true)
        #expect(!state.live && !state.wantsLive && !state.needsDisclosure)
        #expect(state.overlay.model.state == .error && state.answerIsProblem)
        return (state.overlay.model.labelText, state.answer ?? "")
    }

    @Test func aSpeechModelIsNamedInsteadOfTheSwitch() {
        for brain in [nil, false, true] as [Bool?] {
            let said = refused(model: "whisper:small", brain: brain)
            #expect(said.short == "本机语音模型正在使用，实时模式已关闭")
            #expect(said.full.contains("设置 → 语音 → 语音识别") && said.full.contains("云端") && said.full.contains("Whisper Small"))
            #expect(!said.full.contains("语音留在本机"))  // that switch is off already
            // A brain someone else started ignores the picked model: no promise about where the voice goes.
            #expect(!said.full.contains("语音会留在本机"))
        }
    }

    @Test func theSwitchIsNamedWhenItIsOn() {
        let said = refused(voiceLocal: true, brain: true)
        #expect(said.short == "语音留在本机，实时模式已关闭")
        #expect(said.full.contains("关闭「语音留在本机」") && !said.full.contains("语音识别"))
    }

    /// Changing only one of them would leave Live refused.
    @Test func bothAreNamedWhenBothAreOn() {
        let said = refused(model: "parakeet:v3", voiceLocal: true)
        #expect(said.short == "本机语音模型正在使用，实时模式已关闭")
        #expect(said.full.contains("云端") && said.full.contains("关闭「语音留在本机」"))
    }

    /// Both settings are off and the connected brain keeps the voice here by
    /// its own choice: no setting in the app to send the user to.
    @Test func theBrainIsNamedWhenNoSettingHereKeepsTheVoice() {
        let said = refused(brain: true)
        #expect(said.short == "后端在本机处理语音，实时模式已关闭")
        #expect(said.full.contains("--stt") && said.full.contains("config.toml"))
        #expect(!said.full.contains("关闭「语音留在本机」") && !said.full.contains("选择「云端」"))
    }

    @Test func onboardingSaysASpeechModelKeepsLiveOff() {
        let state = onboardingState()
        #expect(!OnboardingView(state: state, flow: .walked(to: .voice)).speechNote.contains("实时模式"))
        state.speechModel = "whisper:small"
        #expect(OnboardingView(state: state, flow: .walked(to: .voice)).speechNote.contains("实时模式不可用"))
    }
}
