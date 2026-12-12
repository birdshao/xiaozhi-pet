"""Pinned upstream source contracts for ePaper reader speech output.

Only XiaoZhi's AudioOutputTask may write ES8311/I2S. Real firmware build
compiles the patch against locked upstream; these tests reject source drift.
"""
from pathlib import Path
import unittest

from scripts.p4_audio_queue_patch import (
    patch_audio_h, patch_audio_cc, patch_application_cc, patch_afe_engine_cc,
    patch_websocket_protocol_cc, patch_kconfig_projbuild,
)
from scripts.p1_integrate import BOARD_WORKER

ROOT=Path(__file__).resolve().parents[1]

class StoryAudioContract(unittest.TestCase):
    def test_pinned_audio_header_patch(self):
        source=(
            "    kAudioTaskTypeDecodeToPlaybackQueue,\n"
            "    uint32_t media_position_ms = 0;\n};\n"
            "    bool PushPacketToDecodeQueue(std::unique_ptr<AudioStreamPacket> packet, bool wait = false);\n"
            "    uint32_t playback_generation_ = 0;\n"
        )
        new=patch_audio_h(source)
        self.assertIn("kAudioTaskTypeLocalStoryPcm",new)
        self.assertIn("BeginLocalStoryPcm",new)
        self.assertIn("TryQueueLocalStoryPcm",new)
        self.assertIn("CancelLocalStoryPcm",new)
        self.assertIn("uint64_t story_session",new)
        with self.assertRaisesRegex(RuntimeError,"expected 1 anchor"):
            patch_audio_h(new)

    def test_only_original_output_task_writes_codec(self):
        source=(
            "void AudioService::AudioOutputTask() {\n"
            "        if (!codec_->output_enabled()) {\n"
            "        codec_->OutputData(task.pcm);\n"
            "    playback_drained_notified_ = false;\n"
            "    audio_decode_queue_.push_back(std::move(packet));\n"
        )
        new=patch_audio_cc(source)
        self.assertEqual(new.count("codec_->OutputData(task.pcm)"),1)
        self.assertIn("if (may_output) codec_->OutputData(task.pcm);",new)
        self.assertIn("audio_playback_queue_.push_back(std::move(task))",new)
        self.assertIn("local_story_session_ == task.story_session",new)
        self.assertIn("audio_playback_queue_.full()",new)
        self.assertIn("samples > 480",new)
        self.assertIn("decode_in_flight_",new)
        self.assertIn("local_story_session_ = 0;\n    playback_drained_notified_",new)
        self.assertIn("if (!audio_playback_queue_.empty() || output_in_flight_)",new)
        with self.assertRaisesRegex(RuntimeError,"expected 1 anchor"):
            patch_audio_cc(new)

    def test_voice_state_always_invalidates_story(self):
        source="bool Application::SetDeviceState(DeviceState state) { return state_machine_.TransitionTo(state); }\n"
        new=patch_application_cc(source)
        self.assertIn("state != kDeviceStateIdle",new)
        self.assertIn("audio_service_.CancelLocalStoryPcm();",new)
        self.assertIn("EnableDeviceAec(state == kDeviceStateSpeaking",new)
        with self.assertRaisesRegex(RuntimeError,"expected 1 anchor"):
            patch_application_cc(new)

    def test_afe_engine_sr_aec_only_when_speaking(self):
        source=(
            "afe_config_init(input_format.c_str(), models_, AFE_TYPE_FD, AFE_MODE_LOW_COST);\n"
            "    afe_config->aec_mode = AEC_MODE_FD_LOW_COST;\n"
            "    afe_config->aec_nlp_level = AEC_NLP_LEVEL_VERYAGGR;\n"
            "        const bool enable_aec = (bits & kWakeWordEnabled) ||\n"
            "                                (device_aec_enabled_.load() && (bits & kVoiceProcessingEnabled));\n"
            "    if (wake_detector_ == WakeDetector::kMultiNet) {\n"
            "        custom_wake_word_->FeedMono(result->data, result->data_size / sizeof(int16_t));\n"
            "        return;\n"
            "    }\n"
        )
        new=patch_afe_engine_cc(source)
        self.assertIn("AFE_TYPE_SR",new)
        self.assertIn("AEC_MODE_SR_HIGH_PERF",new)
        self.assertIn("AEC_NLP_LEVEL_NORMAL",new)
        self.assertIn("device_aec_enabled_.load() &&",new)
        self.assertIn("int16_t boosted[512];",new)
        self.assertIn("* 16;",new)
        self.assertIn("PET_AEC_OUT",new)
        with self.assertRaisesRegex(RuntimeError,"expected 1 anchor"):
            patch_afe_engine_cc(new)

    def test_enable_device_aec_switches_codec_mic_headroom(self):
        source=(
            "void AudioService::AudioOutputTask() {\n"
            "        if (!codec_->output_enabled()) {\n"
            "        codec_->OutputData(task.pcm);\n"
            "    playback_drained_notified_ = false;\n"
            "    audio_decode_queue_.push_back(std::move(packet));\n"
            "void AudioService::EnableDeviceAec(bool enable) {\n"
            '    ESP_LOGI(TAG, "%s device AEC", enable ? "Enabling" : "Disabling");\n'
            "    device_aec_enabled_ = enable;\n"
            "}\n"
        )
        new=patch_audio_cc(source)
        self.assertIn("codec_->SetInputGain(enable ? 12.0f : 30.0f);",new)

    def test_manual_chat_toggle_plays_listening_popup(self):
        source=(
            "bool Application::SetDeviceState(DeviceState state) { return state_machine_.TransitionTo(state); }\n"
            "protocol_->OnIncomingAudio([this](std::unique_ptr<AudioStreamPacket> packet) {\n"
            "        if (GetDeviceState() == kDeviceStateSpeaking) {\n"
            "            audio_service_.PushPacketToDecodeQueue(std::move(packet));\n"
            "        }\n"
            "});\n"
            "void Application::HandleToggleChatEvent() {\n"
            "    if (state == kDeviceStateIdle) {\n"
            "        ListeningMode mode = GetDefaultListeningMode();\n"
            "    } else if (state == kDeviceStateSpeaking) {\n"
            "        AbortSpeaking(kAbortReasonNone);\n"
            "    } else if (state == kDeviceStateListening) {\n"
            "        protocol_->CloseAudioChannel();\n"
            "    }\n"
            "}\n"
            "void Application::AbortSpeaking(AbortReason reason) {\n"
            "    ESP_LOGI(TAG, \"Abort speaking\");\n"
            "    aborted_ = true;\n"
            "}\n"
        )
        new=patch_application_cc(source)
        self.assertEqual(new.count("play_popup_on_listening_ = true;"),2)
        self.assertIn("audio_service_.ResetDecoder();",new)
        self.assertIn("GetDeviceState() == kDeviceStateSpeaking && !aborted_",new)
        with self.assertRaisesRegex(RuntimeError,"expected 1 anchor"):
            patch_application_cc(new)

    def test_real_board_queues_audio_after_screen_and_stops_on_exit(self):
        self.assertIn("StoryAudioBegin", BOARD_WORKER)
        self.assertIn("StoryAudioPush", BOARD_WORKER)
        self.assertIn("StoryAudioCancel", BOARD_WORKER)
        self.assertIn("GetAudioService().TryQueueLocalStoryPcm",BOARD_WORKER)
        # V2-09 / V4-05: still only after a shown page (the EPD task reports
        # it, BookReader::OnShown starts the narration), never while going
        # to sleep, and a page that cannot be shown stops the old one.
        self.assertIn("if (okay) book_shown_.store(PackPetScene(scene));",BOARD_WORKER)
        self.assertIn("else if (story_pcm_.Ready()) story_pcm_.Stop();",BOARD_WORKER)
        play=BOARD_WORKER[BOARD_WORKER.index("void PlayBookClip("):]
        play=play[:play.index("\n    }\n")]
        self.assertIn("if (sleep_active_.load()) return;",play)
        self.assertIn("story_pcm_.RequestClip(",play)
        self.assertNotIn("RequestPage(scene.book_page)",BOARD_WORKER)
        self.assertIn("story_pcm_.Stop()",BOARD_WORKER)
        src=(ROOT/"firmware/components/kid_app/src/freertos_story_pcm_worker.cc").read_text()
        self.assertIn("kFrameSamples = 480",src)
        self.assertIn("reader_.ReadPcm",src)
        self.assertIn("hooks_.cancel",src)
        self.assertIn("for (unsigned attempt = 0; attempt < 250; ++attempt)",src)
        self.assertIn("STORY_PLAY_START",src)
        self.assertIn("xTaskCreateWithCaps",src)
        self.assertIn("if (xQueueReceive(queue_, &queued, 0) == pdPASS)",src)
        self.assertNotIn("OutputData",src)
        self.assertNotIn("i2s_channel_write",src)

    def test_websocket_protocol_advertises_device_aec(self):
        source=(
            "    cJSON* features = cJSON_CreateObject();\n"
            "#if CONFIG_USE_SERVER_AEC\n"
            '    cJSON_AddBoolToObject(features, "aec", true);\n'
            "#endif\n"
        )
        new=patch_websocket_protocol_cc(source)
        self.assertIn("#if CONFIG_USE_SERVER_AEC || CONFIG_USE_DEVICE_AEC",new)
        with self.assertRaisesRegex(RuntimeError,"expected 1 anchor"):
            patch_websocket_protocol_cc(new)
        kc=patch_kconfig_projbuild("|| BOARD_TYPE_ATK_DNESP32S3_BOX3)\n")
        self.assertIn("BOARD_TYPE_WAVESHARE_ESP32_S3_ePaper_3_97)",kc)

    def test_full_duplex_and_hands_free_preroll_patches(self):
        app_src=(
            '#include "application.h"\n'
            "bool Application::SetDeviceState(DeviceState state) { return state_machine_.TransitionTo(state); }\n"
            "            if (pending_listening_start_ && GetDeviceState() == kDeviceStateListening &&\n"
            "                audio_service_.IsPlaybackIdle()) {\n"
            "                pending_listening_start_ = false;\n"
            "                StartListeningAudio();\n"
            "            }\n"
            "            if (listening_mode_ != kListeningModeRealtime) {\n"
            "                audio_service_.EnableVoiceProcessing(false);\n"
            "                // Only AFE wake word can be detected in speaking mode\n"
            "                audio_service_.EnableWakeWordDetection(audio_service_.IsAfeWakeWord());\n"
            "            }\n"
            '    ESP_LOGI(TAG, "Wake word detected: %s", wake_word.c_str());\n'
            "    // Send the start listening command\n"
            "    protocol_->SendStartListening(listening_mode_);\n"
            "    audio_service_.EnableVoiceProcessing(true);\n"
        )
        patched_app=patch_application_cc(app_src)
        self.assertIn("PET_REALTIME_BARGE_IN_CUT",patched_app)
        self.assertIn("g_pending_aec_off",patched_app)
        self.assertIn("kHandsFreeWakeToken",patched_app)
        self.assertIn("PET_HANDS_FREE_PREROLL_SENT",patched_app)
        self.assertGreater(
            patched_app.index("PET_HANDS_FREE_PREROLL_SENT"),
            patched_app.index("protocol_->SendStartListening(listening_mode_);"),
        )

        afe_src=(
            '#include "afe_audio_engine.h"\n'
            "afe_config_init(input_format.c_str(), models_, AFE_TYPE_FD, AFE_MODE_LOW_COST);\n"
            "    afe_config->aec_mode = AEC_MODE_FD_LOW_COST;\n"
            "    afe_config->aec_nlp_level = AEC_NLP_LEVEL_VERYAGGR;\n"
            "        const bool enable_aec = (bits & kWakeWordEnabled) ||\n"
            "                                (device_aec_enabled_.load() && (bits & kVoiceProcessingEnabled));\n"
            "    if (wake_detector_ == WakeDetector::kMultiNet) {\n"
            "        custom_wake_word_->FeedMono(result->data, result->data_size / sizeof(int16_t));\n"
            "        return;\n"
            "    }\n"
            "    size_t samples = result->data_size / sizeof(int16_t);\n"
            "    output_buffer_.insert(output_buffer_.end(), result->data, result->data + samples);\n"
        )
        patched_afe=patch_afe_engine_cc(afe_src)
        self.assertIn("PET_HANDS_FREE_TRIGGER",patched_afe)
        self.assertIn("ProcessSpeakingFrame(",patched_afe)
        self.assertIn("PET_VOICE_BARGE_IN",patched_afe)

if __name__=="__main__":
    unittest.main()
