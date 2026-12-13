"""Pinned XiaoZhi AudioService patch: local story PCM enters the official output task.

Never create a second I2S writer. A session token invalidates queued old-page
audio and a transition away from Idle cancels narration before voice playback.
"""
from __future__ import annotations

def once(source: str, before: str, after: str, label: str) -> str:
    matches = source.count(before)
    if matches != 1:
        raise RuntimeError(f"{label}: expected 1 anchor; found {matches}")
    return source.replace(before, after, 1)


def patch_audio_h(source: str) -> str:
    if "#define MAX_PLAYBACK_TASKS_IN_QUEUE 2\n" in source:
        source = once(
            source,
            "#define MAX_PLAYBACK_TASKS_IN_QUEUE 2\n",
            "#define MAX_PLAYBACK_TASKS_IN_QUEUE 8\n",
            "AudioService playback queue depth",
        )
    if "#define MAX_DECODE_PACKETS_IN_QUEUE (1200 / OPUS_FRAME_DURATION_MS)\n" in source:
        source = once(
            source,
            "#define MAX_DECODE_PACKETS_IN_QUEUE (1200 / OPUS_FRAME_DURATION_MS)\n",
            "#define MAX_DECODE_PACKETS_IN_QUEUE (2400 / OPUS_FRAME_DURATION_MS)\n",
            "AudioService decode queue depth",
        )
    source = once(source,
        "    kAudioTaskTypeDecodeToPlaybackQueue,\n",
        "    kAudioTaskTypeDecodeToPlaybackQueue,\n    kAudioTaskTypeLocalStoryPcm,\n",
        "AudioTaskType enum")
    source = once(source, "    uint32_t media_position_ms = 0;\n};",
        "    uint32_t media_position_ms = 0;\n    uint64_t story_session = 0;\n};",
        "AudioTask session field")
    source = once(source,
        "    bool PushPacketToDecodeQueue(std::unique_ptr<AudioStreamPacket> packet, bool wait = false);",
        """    bool PushPacketToDecodeQueue(std::unique_ptr<AudioStreamPacket> packet, bool wait = false);
    // Reviewed offline book, 24 kHz mono PCM16. All I2S writes remain
    // exclusively inside the original AudioOutputTask.
    bool BeginLocalStoryPcm(uint64_t session);
    bool TryQueueLocalStoryPcm(uint64_t session, const int16_t* pcm, size_t samples);
    void CancelLocalStoryPcm();""",
        "AudioService public story audio methods")
    source = once(source,"    uint32_t playback_generation_ = 0;",
        """    uint32_t playback_generation_ = 0;
    // Guarded by audio_queue_mutex_, not a second audio device.
    uint64_t local_story_session_ = 0;""",
        "AudioService story audio state")
    return source


PCM_IMPL = r"""
bool AudioService::BeginLocalStoryPcm(uint64_t session) {
    if (!session || !codec_ || codec_->output_sample_rate() != 24000)
        return false;
    std::lock_guard<std::mutex> lock(audio_queue_mutex_);
    if (service_stopped_.load() || !audio_decode_queue_.empty() ||
        decode_in_flight_) return false;
    // Never start a book over a queued or in-flight voice/previous page
    // packet. The SD feeder retries after the existing output drains.
    if (!audio_playback_queue_.empty() || output_in_flight_)
        return false;
    local_story_session_ = session;
    return true;
}

bool AudioService::TryQueueLocalStoryPcm(
        uint64_t session, const int16_t* pcm, size_t samples) {
    if (!session || !pcm || samples == 0 || samples > 480)
        return false;
    std::lock_guard<std::mutex> lock(audio_queue_mutex_);
    if (service_stopped_.load() || !codec_ ||
        codec_->output_sample_rate() != 24000 ||
        local_story_session_ != session ||
        !audio_decode_queue_.empty() || decode_in_flight_ ||
        audio_playback_queue_.full())
        return false;
    AudioTask task{};
    task.type = kAudioTaskTypeLocalStoryPcm;
    task.story_session = session;
    task.pcm.assign(pcm, pcm + samples);
    audio_playback_queue_.push_back(std::move(task));
    audio_queue_cv_.notify_all();
    return true;
}

void AudioService::CancelLocalStoryPcm() {
    std::lock_guard<std::mutex> lock(audio_queue_mutex_);
    local_story_session_ = 0;
    audio_queue_cv_.notify_all();
}
"""


def patch_audio_cc(source: str) -> str:
    if '#include "audio_service.h"\n' in source:
        source = once(
            source,
            '#include "audio_service.h"\n',
            '#include "audio_service.h"\n'
            '#include <esp_timer.h>\n'
            '#include "kid_app/voice_duplex_gate.h"\n',
            "AudioService duplex gate include",
        )
    source = once(source, "void AudioService::AudioOutputTask() {",
                  PCM_IMPL + "\nvoid AudioService::AudioOutputTask() {",
                  "AudioService PCM implementation")
    source = once(source, "        if (!codec_->output_enabled()) {\n",
        """        // A canceled/offline story page must never leak into resumed voice.
        bool may_output = true;
        if (task.type == kAudioTaskTypeLocalStoryPcm) {
            std::lock_guard<std::mutex> story_lock(audio_queue_mutex_);
            may_output = local_story_session_ != 0 &&
                         local_story_session_ == task.story_session;
        }
        if (may_output && !codec_->output_enabled()) {
""",
        "AudioService single output path guard")
    output_stamp = (
        "        if (may_output) kid_app::SharedVoiceDuplexGate().NotePlaybackActivity("
        "static_cast<uint32_t>(esp_timer_get_time() / 1000));\n"
        if '#include "kid_app/voice_duplex_gate.h"\n' in source
        else ""
    )
    source = once(source, "        codec_->OutputData(task.pcm);",
                  output_stamp + "        if (may_output) codec_->OutputData(task.pcm);",
                  "AudioService sole I2S write")
    # Decoded network speech can arrive before Application's state switch
    # is dispatched. Invalidate book audio while holding the SAME queue
    # mutex, as soon as a network packet is accepted for decoding.
    source = once(source,
        "    playback_drained_notified_ = false;\n"
        "    audio_decode_queue_.push_back(std::move(packet));",
        "    local_story_session_ = 0;\n"
        "    playback_drained_notified_ = false;\n"
        "    audio_decode_queue_.push_back(std::move(packet));",
        "server voice PCM preemption at packet ingress")
    if "void AudioService::EnableDeviceAec(bool enable)" in source:
        source = once(
            source,
            'void AudioService::EnableDeviceAec(bool enable) {\n'
            '    ESP_LOGI(TAG, "%s device AEC", enable ? "Enabling" : "Disabling");\n'
            '    device_aec_enabled_ = enable;',
            'void AudioService::EnableDeviceAec(bool enable) {\n'
            '    ESP_LOGI(TAG, "%s device AEC", enable ? "Enabling" : "Disabling");\n'
            '    device_aec_enabled_ = enable;\n'
            '    if (codec_ != nullptr && codec_->input_reference()) {\n'
            '        codec_->SetInputGain(enable ? 12.0f : 30.0f);\n'
            '    }',
            "AudioService speaking AEC mic headroom",
        )
    if '        "audio_output", 2048 * 2, this, 4, &audio_output_task_handle_);' in source:
        source = once(
            source,
            '    xTaskCreate(\n'
            '        [](void* arg) {\n'
            '            AudioService* audio_service = (AudioService*)arg;\n'
            '            audio_service->AudioOutputTask();\n'
            '            vTaskDelete(NULL);\n'
            '        },\n'
            '        "audio_output", 2048 * 2, this, 4, &audio_output_task_handle_);',
            '    xTaskCreatePinnedToCore(\n'
            '        [](void* arg) {\n'
            '            AudioService* audio_service = (AudioService*)arg;\n'
            '            audio_service->AudioOutputTask();\n'
            '            vTaskDelete(NULL);\n'
            '        },\n'
            '        "audio_output", 2048 * 2, this, 6, &audio_output_task_handle_, 1);',
            "AudioService output task priority and core pinning",
        )
    if '        "opus_codec", 2048 * 12, this, 2, &opus_codec_task_handle_);' in source:
        source = once(
            source,
            '        "opus_codec", 2048 * 12, this, 2, &opus_codec_task_handle_);',
            '        "opus_codec", 2048 * 12, this, 5, &opus_codec_task_handle_);',
            "AudioService opus codec task priority",
        )
    return source


def patch_application_cc(source: str) -> str:
    has_full_app = '#include "application.h"\n' in source
    if has_full_app:
        source = once(
            source,
            '#include "application.h"\n',
            '#include "application.h"\n'
            '#include <atomic>\n'
            '#include <esp_timer.h>\n'
            '#include "kid_app/voice_duplex_gate.h"\n'
            'namespace {\n'
            'std::atomic<bool> g_pending_aec_off{false};\n'
            'std::atomic<bool> g_pending_hands_free_preroll{false};\n'
            '}  // namespace\n',
            "Application duplex gate include",
        )
    if has_full_app:
        set_state_impl = """bool Application::SetDeviceState(DeviceState state) {
    kid_app::SharedVoiceDuplexGate().SetBargeInCallback(
        [](void* ctx) {
            auto* app = static_cast<Application*>(ctx);
            app->Schedule([app]() {
                if (app->GetDeviceState() == kDeviceStateSpeaking &&
                    app->listening_mode_ == kListeningModeRealtime && !app->aborted_) {
                    ESP_LOGI(TAG, "PET_REALTIME_BARGE_IN_CUT");
                    app->AbortSpeaking(kAbortReasonNone);
                }
            });
        }, this);
    const bool changed = state_machine_.TransitionTo(state);
    // Interrupt offline narration on voice/listening and all non-idle states.
    // Canceling only invalidates queued story frames; the existing output
    // task remains the only path that writes to the ES8311 codec.
    if (changed && state != kDeviceStateIdle)
        audio_service_.CancelLocalStoryPcm();
    if (changed) {
        const uint32_t now_ms = static_cast<uint32_t>(esp_timer_get_time() / 1000);
        bool keep_aec_for_tail = false;
        if (state == kDeviceStateSpeaking || state == kDeviceStateNotifying) {
            g_pending_aec_off.store(false);
            kid_app::SharedVoiceDuplexGate().ResetSpeaking(now_ms);
            kid_app::SharedVoiceDuplexGate().NoteListeningActivity(now_ms);
        } else if (state == kDeviceStateListening) {
            kid_app::SharedVoiceDuplexGate().BeginListeningWindow(now_ms);
            if (listening_mode_ == kListeningModeRealtime) {
                if (kid_app::SharedVoiceDuplexGate().ConsumeRecentBargeIn(now_ms)) {
                    g_pending_aec_off.store(false);
                    audio_service_.ResetDecoder();
                } else if (!audio_service_.IsPlaybackIdle()) {
                    keep_aec_for_tail = true;
                    g_pending_aec_off.store(true);
                } else {
                    g_pending_aec_off.store(false);
                }
            } else {
                g_pending_aec_off.store(false);
            }
        } else {
            g_pending_aec_off.store(false);
            if (state == kDeviceStateIdle) {
                g_pending_hands_free_preroll.store(false);
            }
        }
        audio_service_.EnableDeviceAec(state == kDeviceStateSpeaking ||
                                       state == kDeviceStateNotifying ||
                                       keep_aec_for_tail);
    }
    return changed;
}"""
    else:
        set_state_impl = """bool Application::SetDeviceState(DeviceState state) {
    const bool changed = state_machine_.TransitionTo(state);
    // Interrupt offline narration on voice/listening and all non-idle states.
    // Canceling only invalidates queued story frames; the existing output
    // task remains the only path that writes to the ES8311 codec.
    if (changed && state != kDeviceStateIdle)
        audio_service_.CancelLocalStoryPcm();
    if (changed)
        audio_service_.EnableDeviceAec(state == kDeviceStateSpeaking ||
                                       state == kDeviceStateNotifying);
    return changed;
}"""
    source = once(
        source,
        "bool Application::SetDeviceState(DeviceState state) { return state_machine_.TransitionTo(state); }",
        set_state_impl,
        "Application voice preemption",
    )
    if has_full_app and "            if (pending_listening_start_ && GetDeviceState() == kDeviceStateListening &&\n                audio_service_.IsPlaybackIdle()) {" in source:
        source = once(
            source,
            "            if (pending_listening_start_ && GetDeviceState() == kDeviceStateListening &&\n"
            "                audio_service_.IsPlaybackIdle()) {\n"
            "                pending_listening_start_ = false;\n"
            "                StartListeningAudio();\n"
            "            }",
            "            if (pending_listening_start_ && GetDeviceState() == kDeviceStateListening &&\n"
            "                audio_service_.IsPlaybackIdle()) {\n"
            "                pending_listening_start_ = false;\n"
            "                StartListeningAudio();\n"
            "            }\n"
            "            if (g_pending_aec_off.load() && GetDeviceState() == kDeviceStateListening &&\n"
            "                audio_service_.IsPlaybackIdle()) {\n"
            "                g_pending_aec_off.store(false);\n"
            "                audio_service_.EnableDeviceAec(false);\n"
            "            }",
            "Application realtime playback-drain AEC release",
        )
    if has_full_app and "        if (bits & MAIN_EVENT_SEND_AUDIO) {\n            while (auto packet = audio_service_.PopPacketFromSendQueue()) {" in source:
        source = once(
            source,
            "        if (bits & MAIN_EVENT_SEND_AUDIO) {\n"
            "            while (auto packet = audio_service_.PopPacketFromSendQueue()) {",
            "        if (bits & MAIN_EVENT_SEND_AUDIO) {\n"
            "            if (GetDeviceState() != kDeviceStateConnecting)\n"
            "            while (auto packet = audio_service_.PopPacketFromSendQueue()) {",
            "Application hold send queue during hands-free connect",
        )
    if has_full_app and "        if (bits & MAIN_EVENT_CLOCK_TICK) {\n            clock_ticks_++;" in source:
        source = once(
            source,
            "        if (bits & MAIN_EVENT_CLOCK_TICK) {\n"
            "            clock_ticks_++;",
            "        if (bits & MAIN_EVENT_CLOCK_TICK) {\n"
            "            clock_ticks_++;\n"
            "            if (g_pending_aec_off.load() && GetDeviceState() == kDeviceStateListening &&\n"
            "                audio_service_.IsPlaybackIdle()) {\n"
            "                g_pending_aec_off.store(false);\n"
            "                audio_service_.EnableDeviceAec(false);\n"
            "                ESP_LOGI(TAG, \"PET_AEC_TAIL_OFF source=clock\");\n"
            "            }",
            "Application clock-tick AEC tail release fallback",
        )
    if has_full_app and "    if (!SetDeviceState(kDeviceStateConnecting)) {\n" in source:
        source = once(
            source,
            "    if (!SetDeviceState(kDeviceStateConnecting)) {\n"
            "        // Wake word detection was stopped by the detection itself; restore it\n"
            "        // so the device does not become unresponsive to wake words.\n"
            "        audio_service_.EnableWakeWordDetection(true);\n"
            "        return;\n"
            "    }",
            "    if (!SetDeviceState(kDeviceStateConnecting)) {\n"
            "        // Wake word detection was stopped by the detection itself; restore it\n"
            "        // so the device does not become unresponsive to wake words.\n"
            "        audio_service_.EnableWakeWordDetection(true);\n"
            "        return;\n"
            "    }\n"
            "    if (wake_word == kid_app::kHandsFreeWakeToken) {\n"
            "        audio_service_.EnableVoiceProcessing(true);\n"
            "    }",
            "Application stream connecting-phase hands-free audio into send queue",
        )
    if has_full_app and "            if (play_popup_on_listening_ || !audio_service_.IsAudioProcessorRunning()) {" in source:
        source = once(
            source,
            "            if (play_popup_on_listening_ || !audio_service_.IsAudioProcessorRunning()) {",
            "            if (play_popup_on_listening_ || g_pending_hands_free_preroll.load() ||\n"
            "                !audio_service_.IsAudioProcessorRunning()) {",
            "Application enter StartListeningAudio for hands-free preroll",
        )
    if has_full_app and "            if (listening_mode_ != kListeningModeRealtime) {\n                audio_service_.EnableVoiceProcessing(false);\n                // Only AFE wake word can be detected in speaking mode\n                audio_service_.EnableWakeWordDetection(audio_service_.IsAfeWakeWord());\n            }" in source:
        source = once(
            source,
            "            if (listening_mode_ != kListeningModeRealtime) {\n"
            "                audio_service_.EnableVoiceProcessing(false);\n"
            "                // Only AFE wake word can be detected in speaking mode\n"
            "                audio_service_.EnableWakeWordDetection(audio_service_.IsAfeWakeWord());\n"
            "            }",
            "            if (listening_mode_ != kListeningModeRealtime) {\n"
            "                audio_service_.EnableVoiceProcessing(false);\n"
            "            }\n"
            "            // Keep AFE wake word active in speaking mode alongside realtime barge-in.\n"
            "            audio_service_.EnableWakeWordDetection(audio_service_.IsAfeWakeWord());",
            "Application speaking wake-word alongside realtime barge-in",
        )
    if has_full_app and '    ESP_LOGI(TAG, "Wake word detected: %s", wake_word.c_str());\n' in source:
        source = once(
            source,
            '    ESP_LOGI(TAG, "Wake word detected: %s", wake_word.c_str());\n',
            '    ESP_LOGI(TAG, "Wake word detected: %s", wake_word.c_str());\n'
            '    if (wake_word == kid_app::kHandsFreeWakeToken) {\n'
            '        g_pending_hands_free_preroll.store(true);\n'
            '        play_popup_on_listening_ = false;\n'
            '        SetListeningMode(GetDefaultListeningMode());\n'
            '        return;\n'
            '    }\n',
            "Application hands-free invoke without wake detect",
        )
    if has_full_app and "    // Send the start listening command\n    protocol_->SendStartListening(listening_mode_);\n    audio_service_.EnableVoiceProcessing(true);" in source:
        source = once(
            source,
            "    // Send the start listening command\n"
            "    protocol_->SendStartListening(listening_mode_);\n"
            "    audio_service_.EnableVoiceProcessing(true);",
            "    // Send the start listening command\n"
            "    protocol_->SendStartListening(listening_mode_);\n"
            "    if (g_pending_hands_free_preroll.exchange(false)) {\n"
            "        int preroll_packets = 0;\n"
            "        while (auto packet = audio_service_.PopWakeWordPacket()) {\n"
            "            protocol_->SendAudio(std::move(packet));\n"
            "            ++preroll_packets;\n"
            "        }\n"
            "        int queued_packets = 0;\n"
            "        while (auto packet = audio_service_.PopPacketFromSendQueue()) {\n"
            "            if (!protocol_->SendAudio(std::move(packet))) break;\n"
            "            ++queued_packets;\n"
            "        }\n"
            "        ESP_LOGI(TAG, \"PET_HANDS_FREE_PREROLL_SENT packets=%d queued=%d\", preroll_packets, queued_packets);\n"
            "    }\n"
            "    audio_service_.EnableVoiceProcessing(true);",
            "Application flush hands-free preroll after listen start",
        )
    if "void Application::HandleToggleChatEvent()" in source:
        source = once(source,
            "    if (state == kDeviceStateIdle) {\n"
            "        ListeningMode mode = GetDefaultListeningMode();",
            "    if (state == kDeviceStateIdle) {\n"
            "        play_popup_on_listening_ = true;\n"
            "        ListeningMode mode = GetDefaultListeningMode();",
            "Application manual chat listening popup")
        if "    } else if (state == kDeviceStateSpeaking) {\n        AbortSpeaking(kAbortReasonNone);\n    } else if (state == kDeviceStateListening) {\n        protocol_->CloseAudioChannel();" in source:
            source = once(source,
                "    } else if (state == kDeviceStateSpeaking) {\n"
                "        AbortSpeaking(kAbortReasonNone);\n"
                "    } else if (state == kDeviceStateListening) {\n"
                "        protocol_->CloseAudioChannel();",
                "    } else if (state == kDeviceStateSpeaking) {\n"
                "        play_popup_on_listening_ = true;\n"
                "        AbortSpeaking(kAbortReasonNone);\n"
                "    } else if (state == kDeviceStateListening) {\n"
                "        protocol_->CloseAudioChannel();",
                "Application manual barge-in listening popup")
    if "void Application::AbortSpeaking(AbortReason reason)" in source:
        source = once(source,
            "void Application::AbortSpeaking(AbortReason reason) {\n"
            "    ESP_LOGI(TAG, \"Abort speaking\");\n"
            "    aborted_ = true;",
            "void Application::AbortSpeaking(AbortReason reason) {\n"
            "    ESP_LOGI(TAG, \"Abort speaking\");\n"
            "    aborted_ = true;\n"
            "    audio_service_.ResetDecoder();",
            "Application abort flushes playback queue")
    if "protocol_->OnIncomingAudio(" in source:
        source = once(source,
            "        if (GetDeviceState() == kDeviceStateSpeaking) {\n"
            "            audio_service_.PushPacketToDecodeQueue(std::move(packet));",
            "        if (GetDeviceState() == kDeviceStateSpeaking && !aborted_) {\n"
            "            audio_service_.PushPacketToDecodeQueue(std::move(packet));",
            "Application drop downlink audio after abort")
    if 'Alert(Lang::Strings::ERROR, Lang::Strings::UPGRADE_FAILED,' in source:
        source = once(
            source,
            '        Alert(Lang::Strings::ERROR, Lang::Strings::UPGRADE_FAILED, "cancel",\n'
            '              Lang::Sounds::OGG_EXCLAMATION);\n'
            '        vTaskDelay(pdMS_TO_TICKS(3000));\n'
            '        return false;',
            '        Alert(Lang::Strings::ERROR, Lang::Strings::UPGRADE_FAILED, "cancel",\n'
            '              Lang::Sounds::OGG_EXCLAMATION);\n'
            '        vTaskDelay(pdMS_TO_TICKS(3000));\n'
            '        SetDeviceState(kDeviceStateIdle);\n'
            '        return false;',
            "Application restore Idle after failed OTA upgrade",
        )
    return source


def patch_afe_engine_cc(source: str) -> str:
    """Use speech-recognition AEC (AFE_TYPE_SR / AEC_MODE_SR_HIGH_PERF), gate
    AEC on device_aec_enabled_ so idle/listening mic audio stays 100% raw, add
    speaking-mode residual-echo suppression + realtime barge-in detection, and
    enable local-VAD hands-free direct-talk wake-up during Idle."""
    has_full_afe = '#include "afe_audio_engine.h"\n' in source
    if has_full_afe:
        source = once(
            source,
            '#include "afe_audio_engine.h"\n',
            '#include "afe_audio_engine.h"\n#include "kid_app/voice_duplex_gate.h"\n',
            "AfeAudioEngine duplex gate include",
        )
    source = once(source,
        "afe_config_init(input_format.c_str(), models_, AFE_TYPE_FD, AFE_MODE_LOW_COST);",
        "afe_config_init(input_format.c_str(), models_, AFE_TYPE_SR, AFE_MODE_LOW_COST);",
        "AfeAudioEngine SR AFE type")
    source = once(source,
        "    afe_config->aec_mode = AEC_MODE_FD_LOW_COST;\n"
        "    afe_config->aec_nlp_level = AEC_NLP_LEVEL_VERYAGGR;",
        "    afe_config->aec_mode = AEC_MODE_SR_HIGH_PERF;\n"
        "    afe_config->aec_filter_length = 5;\n"
        "    afe_config->aec_nlp_level = AEC_NLP_LEVEL_NORMAL;",
        "AfeAudioEngine SR AEC config")
    source = once(source,
        "        const bool enable_aec = (bits & kWakeWordEnabled) ||\n"
        "                                (device_aec_enabled_.load() && (bits & kVoiceProcessingEnabled));",
        "        const bool enable_aec = device_aec_enabled_.load() &&\n"
        "                                ((bits & kWakeWordEnabled) || (bits & kVoiceProcessingEnabled));",
        "AfeAudioEngine speaking-only AEC gate")
    if "custom_wake_word_->FeedMono(result->data, result->data_size / sizeof(int16_t));" in source:
        hands_free_tail = (
            "            const uint32_t now_ms = static_cast<uint32_t>(esp_timer_get_time() / 1000);\n"
            "            if ((xEventGroupGetBits(event_group_) & kWakeWordEnabled) == 0) {\n"
            "                kid_app::SharedVoiceDuplexGate().ResetIdleHandsFree(now_ms, true);\n"
            "            } else if (samples > 0 && kid_app::SharedVoiceDuplexGate().IsHandsFreeArmed()) {\n"
            "                const uint16_t raw_rms = kid_app::VoiceDuplexGate::ComputeRms(result->data, samples);\n"
            "                if (kid_app::SharedVoiceDuplexGate().FeedIdleHandsFree(\n"
            "                        result->vad_state == VAD_SPEECH, raw_rms, true, now_ms)) {\n"
            "                    ESP_LOGI(TAG, \"PET_HANDS_FREE_TRIGGER rms=%u floor=%u thr=%u\", "
            "static_cast<unsigned>(raw_rms), "
            "static_cast<unsigned>(kid_app::SharedVoiceDuplexGate().NoiseFloorRms()), "
            "static_cast<unsigned>(kid_app::SharedVoiceDuplexGate().DynamicHandsFreeThreshold()));\n"
            "                    last_detected_wake_word_ = kid_app::kHandsFreeWakeToken;\n"
            "                    custom_wake_word_->Stop();\n"
            "                    xEventGroupClearBits(event_group_, kWakeWordEnabled);\n"
            "                    UpdateActiveState();\n"
            "                    if (wake_word_detected_callback_) {\n"
            "                        wake_word_detected_callback_(last_detected_wake_word_);\n"
            "                    }\n"
            "                }\n"
            "            }\n"
            if has_full_afe
            else ""
        )
        source = once(
            source,
            "    if (wake_detector_ == WakeDetector::kMultiNet) {\n"
            "        custom_wake_word_->FeedMono(result->data, result->data_size / sizeof(int16_t));\n"
            "        return;\n"
            "    }",
            "    if (wake_detector_ == WakeDetector::kMultiNet) {\n"
            "        static bool was_aec = false;\n"
            "        static size_t aec_out_n = 0;\n"
            "        static int32_t aec_out_pk = 0;\n"
            "        static int32_t aec_boost_pk = 0;\n"
            "        static uint64_t aec_out_sq = 0;\n"
            "        const bool now_aec = device_aec_enabled_.load();\n"
            "        if (now_aec != was_aec) {\n"
            "            was_aec = now_aec;\n"
            "            aec_out_n = 0;\n"
            "            aec_out_pk = 0;\n"
            "            aec_boost_pk = 0;\n"
            "            aec_out_sq = 0;\n"
            "        }\n"
            "        const size_t samples = result->data_size / sizeof(int16_t);\n"
            "        if (now_aec && samples > 0) {\n"
            "            int16_t boosted[512];\n"
            "            size_t offset = 0;\n"
            "            while (offset < samples) {\n"
            "                const size_t chunk = (samples - offset > 512) ? 512 : (samples - offset);\n"
            "                for (size_t i = 0; i < chunk; ++i) {\n"
            "                    const int32_t raw = static_cast<int32_t>(result->data[offset + i]);\n"
            "                    const int32_t araw = raw < 0 ? -raw : raw;\n"
            "                    if (araw > aec_out_pk) aec_out_pk = araw;\n"
            "                    aec_out_sq += static_cast<uint64_t>(araw) * static_cast<uint64_t>(araw);\n"
            "                    int32_t v = raw * 16;\n"
            "                    if (v > 32767) v = 32767;\n"
            "                    if (v < -32768) v = -32768;\n"
            "                    const int32_t av = v < 0 ? -v : v;\n"
            "                    if (av > aec_boost_pk) aec_boost_pk = av;\n"
            "                    boosted[i] = static_cast<int16_t>(v);\n"
            "                }\n"
            "                custom_wake_word_->FeedMono(boosted, chunk);\n"
            "                aec_out_n += chunk;\n"
            "                offset += chunk;\n"
            "            }\n"
            "            if (aec_out_n >= 16000) {\n"
            "                const unsigned out_rms = static_cast<unsigned>(\n"
            "                    __builtin_sqrtf(static_cast<float>(aec_out_sq) / static_cast<float>(aec_out_n)));\n"
            "                ESP_LOGI(TAG, \"PET_AEC_OUT out_pk=%d out_rms=%u boost_pk=%d\",\n"
            "                         static_cast<int>(aec_out_pk), out_rms, static_cast<int>(aec_boost_pk));\n"
            "                aec_out_n = 0;\n"
            "                aec_out_pk = 0;\n"
            "                aec_boost_pk = 0;\n"
            "                aec_out_sq = 0;\n"
            "            }\n"
            + (
                "            if (kid_app::SharedVoiceDuplexGate().IsLocalPlaybackActive() &&\n"
                "                kid_app::SharedVoiceDuplexGate().IsHandsFreeArmed() &&\n"
                "                (xEventGroupGetBits(event_group_) & kWakeWordEnabled) != 0) {\n"
                "                const uint32_t now_ms = static_cast<uint32_t>(esp_timer_get_time() / 1000);\n"
                "                const uint16_t post_rms = kid_app::VoiceDuplexGate::ComputeRms(result->data, samples);\n"
                "                if (kid_app::SharedVoiceDuplexGate().FeedLocalPlaybackBargeIn(\n"
                "                        result->vad_state == VAD_SPEECH, post_rms, now_ms)) {\n"
                "                    ESP_LOGI(TAG, \"PET_LOCAL_BARGE_IN_TRIGGER rms=%u\", static_cast<unsigned>(post_rms));\n"
                "                    last_detected_wake_word_ = kid_app::kHandsFreeWakeToken;\n"
                "                    custom_wake_word_->Stop();\n"
                "                    xEventGroupClearBits(event_group_, kWakeWordEnabled);\n"
                "                    UpdateActiveState();\n"
                "                    if (wake_word_detected_callback_) {\n"
                "                        wake_word_detected_callback_(last_detected_wake_word_);\n"
                "                    }\n"
                "                }\n"
                "            }\n"
                if has_full_afe
                else ""
            ) +
            "        } else {\n"
            "            aec_out_n = 0;\n"
            "            aec_out_pk = 0;\n"
            "            aec_boost_pk = 0;\n"
            "            aec_out_sq = 0;\n"
            "            custom_wake_word_->FeedMono(result->data, samples);\n"
            + hands_free_tail +
            "        }\n"
            "        return;\n"
            "    }",
            "AfeAudioEngine post-AEC MultiNet makeup gain",
        )
    if has_full_afe and "    size_t samples = result->data_size / sizeof(int16_t);\n    output_buffer_.insert(output_buffer_.end(), result->data, result->data + samples);" in source:
        source = once(
            source,
            "    size_t samples = result->data_size / sizeof(int16_t);\n"
            "    output_buffer_.insert(output_buffer_.end(), result->data, result->data + samples);",
            "    size_t samples = result->data_size / sizeof(int16_t);\n"
            "    if (device_aec_enabled_.load() && samples > 0) {\n"
            "        const uint32_t now_ms = static_cast<uint32_t>(esp_timer_get_time() / 1000);\n"
            "        int16_t proc[512];\n"
            "        size_t offset = 0;\n"
            "        while (offset < samples) {\n"
            "            const size_t chunk = (samples - offset > 512) ? 512 : (samples - offset);\n"
            "            const auto res = kid_app::SharedVoiceDuplexGate().ProcessSpeakingFrame(\n"
            "                result->data + offset, proc, chunk, result->vad_state == VAD_SPEECH, now_ms);\n"
            "            if (res.barge_in_triggered) {\n"
            "                ESP_LOGI(TAG, \"PET_VOICE_BARGE_IN raw_rms=%u out_rms=%u\",\n"
            "                         static_cast<unsigned>(res.raw_rms), static_cast<unsigned>(res.out_rms));\n"
            "                kid_app::SharedVoiceDuplexGate().NotifyBargeInIfSet();\n"
            "            }\n"
            "            output_buffer_.insert(output_buffer_.end(), proc, proc + chunk);\n"
            "            offset += chunk;\n"
            "        }\n"
            "    } else {\n"
            "        if (samples > 0) {\n"
            "            const uint16_t listen_rms = kid_app::VoiceDuplexGate::ComputeRms(result->data, samples);\n"
            "            kid_app::SharedVoiceDuplexGate().FeedListeningFrame(\n"
            "                result->vad_state == VAD_SPEECH, listen_rms,\n"
            "                static_cast<uint32_t>(esp_timer_get_time() / 1000));\n"
            "        }\n"
            "        output_buffer_.insert(output_buffer_.end(), result->data, result->data + samples);\n"
            "    }",
            "AfeAudioEngine speaking AEC gate and realtime barge-in",
        )
    return source


def patch_websocket_protocol_cc(source: str) -> str:
    """Advertise features.aec=true when Device AEC is enabled so xiaozhi-esp32-server
    enables immediate realtime SileroVAD barge-in while TTS is playing."""
    return once(
        source,
        "#if CONFIG_USE_SERVER_AEC\n"
        '    cJSON_AddBoolToObject(features, "aec", true);\n'
        "#endif",
        "#if CONFIG_USE_SERVER_AEC || CONFIG_USE_DEVICE_AEC\n"
        '    cJSON_AddBoolToObject(features, "aec", true);\n'
        "#endif",
        "WebsocketProtocol advertise Device AEC feature",
    )


def patch_kconfig_projbuild(source: str) -> str:
    """Allow Waveshare ESP32-S3 ePaper 3.97 to enable USE_DEVICE_AEC via its
    single-ES8311 hardware DACL+ADC loopback (SoftRefEs8311AudioCodec)."""
    return once(
        source,
        "|| BOARD_TYPE_ATK_DNESP32S3_BOX3)",
        "|| BOARD_TYPE_ATK_DNESP32S3_BOX3 || BOARD_TYPE_WAVESHARE_ESP32_S3_ePaper_3_97)",
        "Kconfig USE_DEVICE_AEC Waveshare 3.97 board support",
    )
