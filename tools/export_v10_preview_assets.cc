// V10 host-side firmware preview exporter: links real kid_app C++17 modules
// to export 800x480 e-Paper PBMs + 24 kHz mono PCM16 WAVs + manifest_raw.json.
#include "kid_app/action_guide.h"
#include "kid_app/activity_list.h"
#include "kid_app/activity_recommend.h"
#include "kid_app/book_reader.h"
#include "kid_app/book_shelf.h"
#include "kid_app/care_calendar.h"
#include "kid_app/care_phrases.h"
#include "kid_app/care_session.h"
#include "kid_app/care_store.h"
#include "kid_app/english_cards.h"
#include "kid_app/game_rules.h"
#include "kid_app/growth_stage.h"
#include "kid_app/melody_synth.h"
#include "kid_app/memory_store.h"
#include "kid_app/mic_game.h"
#include "kid_app/mini_game.h"
#include "kid_app/motion_game.h"
#include "kid_app/parent_menu.h"
#include "kid_app/parrot_session.h"
#include "kid_app/play_content.h"
#include "kid_app/play_game.h"
#include "kid_app/quiz_result_menu.h"
#include "kid_app/rhythm_game.h"
#include "kid_app/routine_timer.h"
#include "kid_app/scene_model.h"
#include "kid_app/song_player.h"
#include "kid_app/sound_bank.h"
#include "kid_app/sound_guess.h"
#include "kid_app/sound_pack_reader.h"
#include "kid_app/sound_view.h"
#include "kid_app/story_pack_file_port.h"
#include "kid_app/story_pack_reader.h"
#include "kid_app/thinking_course.h"
#include "kid_app/wav_clip.h"

#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>

namespace fs = std::filesystem;
using namespace kid_app;

namespace kid_app {
void RenderShelfBookmarkPreview(const SceneModel& model,
                                const std::array<uint8_t, 3>& resume_pages,
                                MonoFrame& output);
void RenderParentArchivePage2Preview(const SceneModel& base_model, uint8_t save_slot,
                                     uint8_t save_status, uint8_t active_row, bool editing,
                                     MonoFrame& output);
}  // namespace kid_app

namespace {

constexpr double kPi = 3.14159265358979323846;

class MemoryPackFile final : public StoryPackFile {
public:
    explicit MemoryPackFile(std::vector<uint8_t> bytes) : bytes_(std::move(bytes)) {}
    uint64_t Size() const override { return bytes_.size(); }
    bool ReadAt(uint32_t offset, void* out, size_t size) override {
        if (!out || static_cast<uint64_t>(offset) + size > bytes_.size()) return false;
        std::memcpy(out, bytes_.data() + offset, size);
        return true;
    }

private:
    std::vector<uint8_t> bytes_;
};

void Put16(std::vector<uint8_t>& b, size_t at, uint32_t v) {
    b[at] = static_cast<uint8_t>(v & 0xFFu);
    b[at + 1] = static_cast<uint8_t>((v >> 8) & 0xFFu);
}

void Put32(std::vector<uint8_t>& b, size_t at, uint32_t v) {
    for (size_t i = 0; i < 4; ++i) b[at + i] = static_cast<uint8_t>((v >> (8u * i)) & 0xFFu);
}

std::vector<uint8_t> BuildInMemoryKps(size_t clip_count) {
    std::map<uint16_t, std::vector<int16_t>> clips;
    for (size_t c = 1; c <= clip_count; ++c) {
        std::vector<int16_t> pcm(4800, static_cast<int16_t>(1200 + c * 50));
        clips[static_cast<uint16_t>(c)] = std::move(pcm);
    }
    const uint32_t count = static_cast<uint32_t>(clips.size());
    const uint32_t data = 32u + 16u * count;
    std::vector<uint8_t> b(data, 0);
    uint32_t idx = 0;
    for (const auto& kv : clips) {
        while (b.size() % 4u != 0) b.push_back(0);
        const uint32_t offset = static_cast<uint32_t>(b.size());
        const uint32_t bytes = static_cast<uint32_t>(kv.second.size() * 2u);
        for (int16_t s : kv.second) {
            b.push_back(static_cast<uint8_t>(static_cast<uint16_t>(s) & 0xFFu));
            b.push_back(static_cast<uint8_t>((static_cast<uint16_t>(s) >> 8) & 0xFFu));
        }
        const size_t r = 32u + 16u * idx++;
        Put16(b, r, kv.first);
        Put32(b, r + 4u, offset);
        Put32(b, r + 8u, bytes);
        Put32(b, r + 12u, SoundPackReader::Crc32(b.data() + offset, bytes));
    }
    std::memcpy(b.data(), "KPS1", 4);
    Put16(b, 4u, 1u);
    Put16(b, 6u, count);
    Put32(b, 8u, 24000u);
    Put32(b, 12u, 1u);
    Put32(b, 16u, data);
    Put32(b, 20u, static_cast<uint32_t>(b.size()));
    Put32(b, 24u, SoundPackReader::Crc32(b.data() + 32u, 16u * count));
    Put32(b, 28u, SoundPackReader::Crc32(b.data(), 28u));
    return b;
}

std::string JsonEscape(const std::string& s) {
    std::ostringstream oss;
    for (unsigned char c : s) {
        switch (c) {
            case '"': oss << "\\\""; break;
            case '\\': oss << "\\\\"; break;
            case '\b': oss << "\\b"; break;
            case '\f': oss << "\\f"; break;
            case '\n': oss << "\\n"; break;
            case '\r': oss << "\\r"; break;
            case '\t': oss << "\\t"; break;
            default:
                if (c < 0x20u) {
                    char hex[8];
                    std::snprintf(hex, sizeof(hex), "\\u%04x", static_cast<unsigned>(c));
                    oss << hex;
                } else {
                    oss << static_cast<char>(c);
                }
                break;
        }
    }
    return oss.str();
}

bool WriteWavMonoPcm16(const fs::path& path, const std::vector<int16_t>& pcm, uint32_t rate_hz) {
    if (pcm.empty() || rate_hz == 0) return false;
    int32_t peak = 0;
    for (int16_t s : pcm) peak = std::max<int32_t>(peak, std::abs(static_cast<int>(s)));
    if (peak == 0) return false;

    fs::create_directories(path.parent_path());
    std::ofstream out(path, std::ios::binary);
    if (!out) return false;

    const uint32_t data_bytes = static_cast<uint32_t>(pcm.size() * sizeof(int16_t));
    const uint32_t riff_size = 36u + data_bytes;
    const uint32_t byte_rate = rate_hz * 2u;
    const uint16_t block_align = 2u;
    const uint16_t bits_per_sample = 16u;
    const uint16_t pcm_format = 1u;
    const uint16_t channels = 1u;
    const uint32_t fmt_size = 16u;

    auto w16 = [&](uint16_t v) {
        char buf[2] = {static_cast<char>(v & 0xFFu), static_cast<char>((v >> 8) & 0xFFu)};
        out.write(buf, 2);
    };
    auto w32 = [&](uint32_t v) {
        char buf[4] = {
            static_cast<char>(v & 0xFFu),
            static_cast<char>((v >> 8) & 0xFFu),
            static_cast<char>((v >> 16) & 0xFFu),
            static_cast<char>((v >> 24) & 0xFFu),
        };
        out.write(buf, 4);
    };

    out.write("RIFF", 4);
    w32(riff_size);
    out.write("WAVE", 4);
    out.write("fmt ", 4);
    w32(fmt_size);
    w16(pcm_format);
    w16(channels);
    w32(rate_hz);
    w32(byte_rate);
    w16(block_align);
    w16(bits_per_sample);
    out.write("data", 4);
    w32(data_bytes);
    for (int16_t s : pcm) w16(static_cast<uint16_t>(s));
    return static_cast<bool>(out);
}

int CountInk(const MonoFrame& frame) {
    int count = 0;
    for (int y = 0; y < MonoFrame::kHeight; ++y) {
        for (int x = 0; x < MonoFrame::kWidth; ++x) {
            if (frame.IsBlack(x, y)) ++count;
        }
    }
    return count;
}

bool WritePbm(const fs::path& path, const MonoFrame& frame) {
    fs::create_directories(path.parent_path());
    std::ofstream out(path, std::ios::binary);
    if (!out) return false;
    out << "P4\n" << MonoFrame::kWidth << " " << MonoFrame::kHeight << "\n";
    for (uint8_t b : frame.Data()) out.put(static_cast<char>(~b));
    return static_cast<bool>(out);
}

struct SceneRecord {
    std::string id;
    std::string category;
    std::string tab_group;
    std::string title_zh;
    std::string subtitle_zh;
    std::string guide_tip_zh;
    std::string pbm_rel;
    std::string image_rel;
    std::string audio_rel;
    std::string action_hint;
    int action_hint_id = 0;
    bool guide_emphasis = false;
    int black_pixels = 0;
    uint16_t game_id = 0;
    uint16_t rule_kps_id = 0;
    std::string spoken_rule_zh;
    uint8_t stars = 0;
};

struct AudioRecord {
    std::string id;
    std::string category;
    std::string synth_engine;
    std::string title_zh;
    std::string subtitle_zh;
    std::string guide_tip_zh;
    std::string image_rel;
    std::string audio_rel;
    uint32_t sample_rate_hz = 24000;
    uint32_t duration_ms = 0;
    uint32_t samples = 0;
};

class Exporter {
public:
    explicit Exporter(fs::path out_dir, fs::path books_dir, fs::path english_dir = {})
        : out_dir_(std::move(out_dir)),
          books_dir_(std::move(books_dir)),
          english_dir_(std::move(english_dir)) {}

    bool Run() {
        fs::create_directories(out_dir_ / "pbm");
        fs::create_directories(out_dir_ / "audio");

        if (!ExportAllAudio()) return false;
        if (!ExportHomeAndGrowthScenes()) return false;
        if (!ExportActionGuideScenes()) return false;
        if (!ExportGameMenuAndBrainScenes()) return false;
        if (!ExportRhythmAndSoundScenes()) return false;
        if (!ExportCareRitualAndShelfScenes()) return false;
        if (!ExportParentMenuScenes()) return false;
        return WriteRawManifest();
    }

private:
    StatusBar DefaultStatus(uint8_t hour = 9, uint8_t minute = 30, int8_t temp_c = 24) const {
        StatusBar s{};
        s.hour = hour;
        s.minute = minute;
        s.temp_c = temp_c;
        s.battery_bars = 3;
        s.charging = false;
        s.quiet = false;
        s.network = NetworkState::Online;
        return s;
    }

    std::string GuideAudioForHint(ActionHint hint, bool emphasis = false) const {
        if (emphasis) {
            const uint16_t cid = CorrectionGuideClip(hint);
            if (cid != 0) return "audio/guide/guide_" + std::to_string(cid) + ".wav";
        }
        const uint16_t fid = FirstEntryGuideClip(hint);
        if (fid != 0) return "audio/guide/guide_" + std::to_string(fid) + ".wav";
        return "";
    }

    bool AddScene(const std::string& id, const std::string& category,
                  const std::string& tab_group, const std::string& title_zh,
                  const std::string& subtitle_zh, const std::string& guide_tip_zh,
                  const SceneModel& model, std::string audio_rel = "",
                  uint16_t game_id = 0, const std::string& spoken_rule_zh = "",
                  uint8_t stars = 0, const MonoFrame* pre_rendered = nullptr) {
        MonoFrame local_frame;
        if (!pre_rendered) SceneComposer::Render(model, local_frame);
        const MonoFrame& frame = pre_rendered ? *pre_rendered : local_frame;
        const int ink = CountInk(frame);
        if (ink <= 0) {
            std::cerr << "Scene produced empty ink: " << id << "\n";
            return false;
        }
        const std::string pbm_rel = "pbm/" + id + ".pbm";
        const std::string img_rel = "images/" + id + ".png";
        if (!WritePbm(out_dir_ / pbm_rel, frame)) {
            std::cerr << "Failed to write PBM: " << pbm_rel << "\n";
            return false;
        }

        const ActionHint inferred = model.hint != ActionHint::None
                                        ? model.hint
                                        : InferSceneActionHint(model);
        if (audio_rel.empty()) {
            audio_rel = GuideAudioForHint(inferred, model.guide_emphasis);
        }
        if (audio_rel.empty() && model.kind != SceneKind::Sleep) {
            audio_rel = "audio/tones/game_prompt.wav";
        }

        SceneRecord rec{};
        rec.id = id;
        rec.category = category;
        rec.tab_group = tab_group;
        rec.title_zh = title_zh;
        rec.subtitle_zh = subtitle_zh;
        rec.guide_tip_zh = guide_tip_zh;
        rec.pbm_rel = pbm_rel;
        rec.image_rel = img_rel;
        rec.audio_rel = audio_rel;
        rec.action_hint = ActionHintName(inferred);
        rec.action_hint_id = static_cast<int>(inferred);
        rec.guide_emphasis = model.guide_emphasis;
        rec.black_pixels = ink;
        rec.game_id = game_id;
        rec.rule_kps_id = GameRuleKpsId(game_id);
        rec.spoken_rule_zh = spoken_rule_zh;
        rec.stars = stars;
        scenes_.push_back(std::move(rec));
        return true;
    }

    bool AddAudio(const std::string& id, const std::string& category,
                  const std::string& synth_engine, const std::string& subdir,
                  const std::string& title_zh, const std::string& subtitle_zh,
                  const std::string& guide_tip_zh, const std::string& image_rel,
                  const std::vector<int16_t>& pcm, uint32_t rate_hz = 24000) {
        const std::string rel = "audio/" + subdir + "/" + id + ".wav";
        if (!WriteWavMonoPcm16(out_dir_ / rel, pcm, rate_hz)) {
            std::cerr << "Failed to write WAV: " << rel << "\n";
            return false;
        }
        AudioRecord rec{};
        rec.id = id;
        rec.category = category;
        rec.synth_engine = synth_engine;
        rec.title_zh = title_zh;
        rec.subtitle_zh = subtitle_zh;
        rec.guide_tip_zh = guide_tip_zh;
        rec.image_rel = image_rel;
        rec.audio_rel = rel;
        rec.sample_rate_hz = rate_hz;
        rec.samples = static_cast<uint32_t>(pcm.size());
        rec.duration_ms = static_cast<uint32_t>((static_cast<uint64_t>(pcm.size()) * 1000ULL) / rate_hz);
        audios_.push_back(std::move(rec));
        return true;
    }

    static void ApplyTailFadeOut(std::vector<int16_t>& pcm, uint32_t rate_hz, uint32_t fade_ms) {
        const size_t fade_samples = std::min(pcm.size(), static_cast<size_t>(rate_hz * fade_ms / 1000u));
        if (fade_samples == 0) return;
        const size_t start = pcm.size() - fade_samples;
        for (size_t i = 0; i < fade_samples; ++i) {
            const double frac = static_cast<double>(fade_samples - i) / static_cast<double>(fade_samples);
            const double gain = 0.5 * (1.0 - std::cos(kPi * frac));
            pcm[start + i] = static_cast<int16_t>(std::lround(pcm[start + i] * gain));
        }
    }

    bool ExportAllAudio() {
        // 1. All 10 built-in public-domain songs via MelodySynth (17-25s each).
        struct SongMeta {
            const char* id;
            const char* title_zh;
            const char* timbre_zh;
        };
        const SongMeta kSongMeta[10] = {
            {"song_00_xiaoxingxing", "儿歌 #1：《一闪一闪亮晶晶（小星星）》", "钟琴音色 Bell"},
            {"song_01_liangzhilaohu", "儿歌 #2：《两只老虎》", "柔和泛音 Soft"},
            {"song_02_xiaoyanggao", "儿歌 #3：《玛丽有只小羊羔》", "拨弦音色 Pluck"},
            {"song_03_xiaoyazi", "儿歌 #4：《小鸭子（数鸭子旋律）》", "柔和泛音 Soft"},
            {"song_04_lullaby_bolamusi", "睡前摇篮曲 #5：《勃拉姆斯摇篮曲》", "轻柔安眠 Soft"},
            {"song_05_lundunqiao", "儿歌 #6：《伦敦桥要塌下来》", "拨弦音色 Pluck"},
            {"song_06_huanlesong", "儿歌 #7：《欢乐颂》（贝多芬第九交响曲）", "温暖合奏 Soft"},
            {"song_07_huaxiaochuan", "儿歌 #8：《划呀划小船》", "钟琴音色 Bell"},
            {"song_08_wanglaoxiansheng", "儿歌 #9：《王老先生有块地》", "欢快拨弦 Pluck"},
            {"song_09_lullaby_shubote", "睡前摇篮曲 #10：《舒伯特摇篮曲》", "静谧安眠 Soft"},
        };
        if (BuiltinMelodyCount() < 10) {
            std::cerr << "Expected >= 10 built-in melodies\n";
            return false;
        }
        for (size_t i = 0; i < 10; ++i) {
            const BuiltinMelody& bm = BuiltinMelodyAt(i);
            const uint32_t pass_samples = MelodySynth::TotalSamples(bm.melody);
            std::vector<int16_t> full;
            auto append_pass = [&]() -> bool {
                MelodySynth synth;
                if (!synth.Start(bm.melody, bm.timbre, 100)) return false;
                std::vector<int16_t> chunk(1024);
                while (const size_t got = synth.Render(chunk.data(), chunk.size())) {
                    full.insert(full.end(), chunk.begin(), chunk.begin() + static_cast<std::ptrdiff_t>(got));
                }
                return true;
            };
            if (!append_pass()) return false;
            // Repeat short folk rounds once so every song is 17-25s for rich listening.
            if (pass_samples < 15u * kSynthSampleRate) {
                full.insert(full.end(), kSynthSampleRate * 35u / 100u, 0);
                if (!append_pass()) return false;
            }
            const size_t max_samples = static_cast<size_t>(kSynthSampleRate * 248u / 10u);  // 24.8 s
            if (full.size() > max_samples) {
                full.resize(max_samples);
                ApplyTailFadeOut(full, kSynthSampleRate, 450);
            }
            const std::string sub = std::string(kSongMeta[i].timbre_zh) + " · " +
                                    std::to_string(bm.melody.bpm) + " BPM · " + bm.source;
            const std::string img = bm.lullaby ? "images/care_bedtime_3cards.png"
                                               : "images/sound_songs_player.png";
            const std::string tip = bm.lullaby
                                        ? "睡前仪式或儿歌点播台选择摇篮曲 → 自动开启 10/20/30 分钟渐弱伴睡"
                                        : "声音乐园 → 儿歌点播台：上下拨轮选曲，短按播放/停止，长按返回";
            if (!AddAudio(kSongMeta[i].id, "melody_song", "MelodySynth", "songs",
                          kSongMeta[i].title_zh, sub, tip, img, full, kSynthSampleRate)) {
                return false;
            }
        }

        // 2. All 10 PercussionSynth rhythm demo patterns.
        if (RhythmPatternCount() < 10) {
            std::cerr << "Expected >= 10 rhythm patterns\n";
            return false;
        }
        const char* kTierNames[4] = {"入门稳拍", "轻快交替", "四拍合奏", "切分进阶"};
        for (size_t i = 0; i < 10; ++i) {
            const RhythmPattern& pat = RhythmPatternAt(i);
            PercussionSynth synth;
            if (!synth.StartDemo(pat, 100, /*with_cue=*/true)) return false;
            std::vector<int16_t> pcm(synth.TotalSamples());
            if (synth.Render(pcm.data(), pcm.size()) != pcm.size()) return false;

            std::ostringstream beat_desc;
            for (uint8_t b = 0; b < pat.beat_count; ++b) {
                if (b > 0) beat_desc << " → ";
                beat_desc << (pat.beats[b].voice == DrumVoice::Shaker ? "沙(沙锤)" : "咚(鼓)");
                beat_desc << "@" << pat.beats[b].offset_ms << "ms";
            }
            char id_buf[32];
            std::snprintf(id_buf, sizeof(id_buf), "rhythm_%02zu", i);
            const std::string title = "节奏乐队示范 #" + std::to_string(i + 1) + "（" +
                                      std::to_string(pat.beat_count) + " 拍 · " +
                                      kTierNames[pat.tier < 4 ? pat.tier : 3] + "）";
            const std::string sub = beat_desc.str() + " + 双音节『轮到你啦』提示音";
            if (!AddAudio(id_buf, "rhythm_demo", "PercussionSynth", "rhythm", title, sub,
                          "先听团团敲击示范，听到双音提示后短按拨轮或轻轻摇晃机身跟拍（±200ms 宽容判定）",
                          "images/rhythm_phase1_demo.png", pcm, kSynthSampleRate)) {
                return false;
            }
        }

        // 3. All 10 InstrumentSynth voices for SoundGuess::Music.
        struct InstMeta {
            uint16_t clip_id;
            const char* slug;
            const char* name_zh;
            const char* detail_zh;
        };
        const InstMeta kInst[10] = {
            {1, "inst_01_drum", "小小乐器 #1：行进小军鼓", "底鼓+军鼓沙响四连拍合成"},
            {2, "inst_02_piano", "小小乐器 #2：三角钢琴", "C4-E4-G4-C5 温暖锤击泛音琶音"},
            {3, "inst_03_violin", "小小乐器 #3：小提琴", "G4-B4-D5 弓弦渐强与 5.5Hz 揉弦"},
            {4, "inst_04_guitar", "小小乐器 #4：原声木吉他", "C 大调和弦拨弦扫弦泛音"},
            {5, "inst_05_trumpet", "小小乐器 #5：明亮小号", "铜管号角起音包络与明亮谐波"},
            {6, "inst_06_bell", "小小乐器 #6：清脆摇铃", "非谐波金属泛音双连摇铃"},
            {7, "inst_07_flute", "小小乐器 #7：竹笛/长笛", "柔和气息起音与纯净泛音旋律"},
            {8, "inst_08_xylophone", "小小乐器 #8：木琴滑音", "清脆木槌敲击五声音阶上行"},
            {9, "inst_09_triangle", "小小乐器 #9：三角铁", "高频清亮泛音长尾余韵"},
            {10, "inst_10_wind_chime", "小小乐器 #10：微风风铃", "多根金属风铃管错落轻响"},
        };
        for (const auto& im : kInst) {
            const size_t total = InstrumentSynth::TotalSamples(im.clip_id);
            std::vector<int16_t> pcm(total);
            if (InstrumentSynth::Render(im.clip_id, 0, pcm.data(), total, 100) != total) {
                return false;
            }
            if (!AddAudio(im.slug, "instrument_synth", "InstrumentSynth", "instruments",
                          im.name_zh, std::string(im.detail_zh) + " · 无卡离线实时 C++ 合成",
                          "声音乐园 → 声音猜猜看：小小乐器，听音色后上下拨轮选出对应乐器图卡",
                          "images/sound_guess_music.png", pcm, kSynthSampleRate)) {
                return false;
            }
        }

        // 4. All 19 GuideTone fallback two-syllable cues (750..781).
        size_t phrase_count = 0;
        const GuidePhrase* phrases = GuidePhrases(&phrase_count);
        for (size_t i = 0; i < phrase_count; ++i) {
            const GuidePhrase& gp = phrases[i];
            const size_t total = GuideFallbackSamples(gp.id);
            std::vector<int16_t> pcm(total);
            if (RenderGuideFallbackPcm(gp.id, 0, pcm.data(), total) != total) return false;
            const GuideTonePair pair = GuideFallbackTones(gp.id);
            const char* kind_zh = gp.kind == GuidePhraseKind::FirstEntry  ? "首次进入引导"
                                  : gp.kind == GuidePhraseKind::WrongInput ? "误操作温和纠偏"
                                                                           : "10秒静置轻提醒";
            const std::string id = "guide_" + std::to_string(gp.id);
            const std::string title = std::string("操作引导双音回退 #") + std::to_string(gp.id) +
                                      "（" + kind_zh + "）";
            const std::string sub = std::to_string(pair.hz1) + "Hz → " + std::to_string(pair.hz2) +
                                    "Hz 柔和双音节 · 对应语音包台词：「" + gp.text + "」";
            if (!AddAudio(id, "guide_tone", "GuideTone", "guide", title, sub,
                          "无 TF 语音包时自动播放柔和双音节回退音，插入语音包后自动升级为真人/TTS 中文引导",
                          "images/guide_12_emphasis_coaching.png", pcm, WavClip::kSampleRate)) {
                return false;
            }
        }

        // 5. Core UI & celebration chimes (GameTone & PercussionSynth Cheer).
        {
            const size_t n_prompt = GameToneSamples(kGameTonePrompt);
            std::vector<int16_t> pcm_prompt(n_prompt);
            RenderGameTone(kGameTonePrompt, 0, pcm_prompt.data(), n_prompt);
            if (!AddAudio("game_prompt", "ui_tone", "GameTone", "tones",
                          "内置游戏开场提示音（无包回退）",
                          "kGameTonePrompt (0x4000) · 清脆双音开题提示",
                          "进入任意卡片游戏且未装载 KPS1 规则包时的温和提示音",
                          "images/v10_addsub_easy.png", pcm_prompt, WavClip::kSampleRate)) {
                return false;
            }

            const size_t n_right = GameToneSamples(kGameClipRight);
            std::vector<int16_t> pcm_right(n_right);
            RenderGameTone(kGameClipRight, 0, pcm_right.data(), n_right);
            if (!AddAudio("game_right", "ui_tone", "GameTone", "tones",
                          "答对欢呼和弦音效",
                          "kGameClipRight · 上行大三和弦奖励音",
                          "小朋友用拨轮选对卡片或完成体感目标时伴随爱心表情响起",
                          "images/rhythm_phase3_cheer.png", pcm_right, WavClip::kSampleRate)) {
                return false;
            }

            PercussionSynth cheer_synth;
            cheer_synth.StartHit(DrumVoice::Cheer, 100);
            std::vector<int16_t> pcm_cheer(cheer_synth.TotalSamples());
            cheer_synth.Render(pcm_cheer.data(), pcm_cheer.size());
            if (!AddAudio("rhythm_cheer", "ui_tone", "PercussionSynth", "tones",
                          "节奏乐队全中欢呼鼓铃花",
                          "DrumVoice::Cheer · 底鼓+沙锤+C5-E5-G5 三连钟琴欢呼",
                          "节奏乐队跟拍全部命中 ±200ms 窗口时触发欢呼音效",
                          "images/rhythm_phase3_cheer.png", pcm_cheer, kSynthSampleRate)) {
                return false;
            }

            std::vector<int16_t> pcm_reveal(kBookRevealChimeSamples);
            if (RenderBookRevealChime(0, pcm_reveal.data(), kBookRevealChimeSamples) !=
                kBookRevealChimeSamples) {
                return false;
            }
            if (!AddAudio("book_reveal_chime", "ui_tone", "BookRevealChime", "tones",
                          "KPB2 v4 互动绘本揭晓惊喜音效",
                          "RenderBookRevealChime · 420ms 愉悦上行钟琴揭晓旋律",
                          "在 KPB2 v4 互动绘本页完成摇一摇、翻转扣下或拨轮寻找动作后触发画面变化与惊喜音",
                          "images/bookshelf_daytime.png", pcm_reveal, kSynthSampleRate)) {
                return false;
            }
        }
        return true;
    }

    bool ExportHomeAndGrowthScenes() {
        const std::string home_tip =
            "上下拨动右侧三向拨轮切换底部 5 个功能图标 → 短按进入（故事/喂食/游戏/休息）→ 侧边圆键 BOOT 与团团语音聊天";

        // 4 Growth stages (0..3)
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Happy;
            m.home_selection = 1;
            m.status = DefaultStatus(8, 30, 24);
            m.look.stage = 0;
            if (!AddScene("home_stage0_little", "home_growth", "tab1_firmware",
                          "首页成长阶段 1/4：小小团团（初遇期）",
                          "积分 0+ · 圆润稚嫩身形 · 顶部状态栏（时间/Wi-Fi/温度/电量）四角净空",
                          home_tip, m, "audio/guide/guide_750.wav")) return false;
        }
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Happy;
            m.pose = ScenePose::Wave;
            m.home_selection = 2;
            m.status = DefaultStatus(9, 15, 24);
            m.look.stage = 1;
            m.look.worn = {1, 0, 0, 0, 0};
            if (!AddScene("home_stage1_tuantuan", "home_growth", "tab1_firmware",
                          "首页成长阶段 2/4：团团（相伴一周）",
                          "积分 25+ · 挥爪打招呼姿态 · 解锁第一顶小帽子装扮",
                          home_tip, m, "audio/guide/guide_750.wav")) return false;
        }
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Curious;
            m.home_selection = 2;
            m.status = DefaultStatus(15, 20, 25);
            m.look.stage = 2;
            m.look.worn = {1, 1, 0, 1, 1};
            if (!AddScene("home_stage2_big", "home_growth", "tab1_firmware",
                          "首页成长阶段 3/4：大大团团（满月伙伴）",
                          "积分 120+ · 耳朵与身形长大 · 穿戴帽子围巾并布置温馨小窝床与台灯",
                          home_tip, m, "audio/guide/guide_750.wav")) return false;
        }
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Happy;
            m.pose = ScenePose::Hearts2;
            m.home_selection = 0;
            m.status = DefaultStatus(16, 45, 23);
            m.look.stage = 3;
            m.look.worn = {2, 2, 1, 2, 2};
            if (!AddScene("home_stage3_captain", "home_growth", "tab1_firmware",
                          "首页成长阶段 4/4：团长团团（百日满阶）",
                          "积分 380+ · 满阶荣耀形态 + 全套衣帽眼镜与房间装饰 + 双爱心互动",
                          home_tip, m, "audio/tones/game_right.wav")) return false;
        }

        // Seasonal wish bubbles: dumpling (7), zongzi (8), mooncake (9)
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Happy;
            m.status = DefaultStatus(11, 30, 20);
            m.look.stage = 2;
            m.look.worn = {2, 1, 0, 1, 0};
            m.look.festival = static_cast<uint8_t>(Festival::SpringFestival);
            m.look.wish = WishPicture(Food::Dumpling, Treat::None);
            if (!AddScene("home_wish_dumpling", "home_growth", "tab1_firmware",
                          "应季心愿气泡：春节想吃热腾腾饺子",
                          "农历腊月廿三至元宵节自动触发节日装饰与饺子心愿气泡（喂食命中获三颗爱心）",
                          "看到心愿气泡后 → 拨轮选『喂食』卡片 → 为团团挑热饺子满足心愿",
                          m, "audio/tones/game_right.wav")) return false;
        }
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Happy;
            m.status = DefaultStatus(12, 0, 26);
            m.look.stage = 2;
            m.look.worn = {1, 0, 1, 1, 1};
            m.look.festival = static_cast<uint8_t>(Festival::DragonBoat);
            m.look.wish = WishPicture(Food::FestiveTreat, Treat::Zongzi);
            if (!AddScene("home_wish_zongzi", "home_growth", "tab1_firmware",
                          "应季心愿气泡：端午节想吃香甜粽子",
                          "农历五月初五前后自动解锁端午粽子图素与节日氛围点缀",
                          "看到粽子心愿气泡后 → 进入『喂食』首位即可找到应季粽子卡片",
                          m, "audio/tones/game_right.wav")) return false;
        }
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Happy;
            m.status = DefaultStatus(19, 30, 22);
            m.look.stage = 3;
            m.look.worn = {2, 2, 0, 2, 2};
            m.look.festival = static_cast<uint8_t>(Festival::MidAutumn);
            m.look.wish = WishPicture(Food::FestiveTreat, Treat::Mooncake);
            if (!AddScene("home_wish_mooncake", "home_growth", "tab1_firmware",
                          "应季心愿气泡：中秋赏月想吃圆月饼",
                          "农历八月十五前后自动切换团圆月饼心愿气泡与中秋主题装扮",
                          "看到月饼心愿气泡后 → 进入『喂食』首位即可分享中秋月饼",
                          m, "audio/tones/game_right.wav")) return false;
        }

        // Morning, charging, low-battery, hot/cold tips
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Happy;
            m.pose = ScenePose::Sunrise;
            m.status = DefaultStatus(7, 15, 22);
            m.look.stage = 1;
            if (!AddScene("home_morning_sunrise", "home_growth", "tab1_firmware",
                          "早安唤醒第 1 帧：朝阳初升伸懒腰",
                          "RTC 晨间闹钟唤醒 · 太阳从云朵后探出，团团舒展双爪打哈欠",
                          "早晨拿起团团或拨动任意键，团团播报早安问候、室内体感与今日好习惯提醒",
                          m, "audio/guide/guide_750.wav")) return false;
        }
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Happy;
            m.pose = ScenePose::Morning;
            m.status = DefaultStatus(7, 30, 23);
            m.look.stage = 2;
            m.look.worn = {1, 1, 0, 0, 0};
            if (!AddScene("home_morning_wave", "home_growth", "tab1_firmware",
                          "早安唤醒第 2 帧：太阳升起挥爪早安",
                          "若昨日或今日刚跨入新成长阶段，早安问候还会惊喜播报成长升级喜讯",
                          home_tip, m, "audio/tones/game_right.wav")) return false;
        }
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Happy;
            m.pose = ScenePose::Charging;
            m.status = DefaultStatus(18, 10, 24);
            m.status.charging = true;
            m.status.battery_bars = 2;
            m.look.stage = 1;
            if (!AddScene("home_charging", "home_growth", "tab1_firmware",
                          "充电趣味反馈：团团抱闪电『吃电电』",
                          "插入 Type-C 充电线防抖确认后，右上角显示闪电标志，团团开心捧闪电补充能量",
                          "充电期间仍可安全阅读绘本与安静陪伴",
                          m, "audio/tones/game_prompt.wav")) return false;
        }
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Sleepy;
            m.pose = ScenePose::Yawn;
            m.status = DefaultStatus(20, 5, 23);
            m.status.battery_bars = 0;
            m.look.stage = 1;
            if (!AddScene("home_low_battery", "home_growth", "tab1_firmware",
                          "低电量温和提醒：打哈欠请大人帮忙充电",
                          "无恐吓不焦虑：团团闭眼打大哈欠并浮现空电池小气泡，引导孩子找家长充电",
                          "请爸爸妈妈插上 Type-C 电源线帮团团补充能量吧",
                          m, "audio/guide/guide_750.wav")) return false;
        }
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Curious;
            m.pose = ScenePose::TipHot;
            m.status = DefaultStatus(14, 0, 31);
            m.look.stage = 2;
            if (!AddScene("home_tip_hot", "home_growth", "tab1_firmware",
                          "SHTC3 室温贴士：屋里有点热（31°C）",
                          "扣除主板温升偏置与迟滞滤波后 ≥30°C 触发清凉喝水贴士气泡（每日限频不打扰）",
                          "听到团团提醒后记得喝口温水、穿凉快一点哦",
                          m, "audio/tones/game_prompt.wav")) return false;
        }
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Curious;
            m.pose = ScenePose::TipCold;
            m.status = DefaultStatus(8, 10, 12);
            m.look.stage = 2;
            m.look.worn = {1, 2, 0, 0, 0};
            if (!AddScene("home_tip_cold", "home_growth", "tab1_firmware",
                          "SHTC3 室温贴士：屋里有点凉（12°C）",
                          "室温偏低时浮现雪花保暖气泡，温柔提醒小朋友添件外衣别着凉",
                          "天冷记得让爸爸妈妈帮忙加件温暖小外套",
                          m, "audio/tones/game_prompt.wav")) return false;
        }
        return true;
    }

    bool ExportActionGuideScenes() {
        // All 12 ActionHint values (0..11) on their canonical scenes + 1 guide_emphasis coaching scene.
        // 0: ActionHint::None (Sleep screen)
        {
            SceneModel m{};
            m.kind = SceneKind::Sleep;
            m.hint = ActionHint::None;
            if (!AddScene("guide_00_none_sleep", "action_guide", "tab1_firmware",
                          "引导角标 0/11：无角标静息态（ActionHint::None）",
                          "安睡关机保持画面（Zzz）与纯净阅读态零多余角标，墨水屏断电常显不刺眼",
                          "长按电源键或等待晚安倒计时结束进入安睡画面；短按任意键即可唤醒",
                          m, "")) return false;
        }
        // 1: DialSelectPress (Home rail)
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Happy;
            m.home_selection = 2;
            m.status = DefaultStatus(9, 40, 24);
            m.look.stage = 1;
            m.hint = ActionHint::DialSelectPress;
            if (!AddScene("guide_01_dial_select_press", "action_guide", "tab1_firmware",
                          "引导角标 1/11：拨轮选卡 + 短按确认（DialSelectPress）",
                          "右上安全区 (754,86) 放大绘制 56×58 加粗上下箭头+拨轮角标 · 首次进入自动播报 750 号引导语",
                          "上下拨动右侧拨轮移动高亮框 → 轻轻短按一下拨轮中心确认选择",
                          m, "audio/guide/guide_750.wav")) return false;
        }
        // 2: DialPressHoldBack (Level-1 game menu)
        {
            GameMenu menu;
            menu.SetRecommendation({GameChoice::AddSub, GameChoice::RhythmBand, GameChoice::OddOneOut});
            (void)menu.Start(1000, 0, ActivityGroup::Play);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = menu.View();
            m.hint = ActionHint::DialPressHoldBack;
            if (!AddScene("guide_02_dial_press_hold_back", "action_guide", "tab1_firmware",
                          "引导角标 2/11：选卡进入 + 长按返回（DialPressHoldBack）",
                          "左侧拨轮点按 + 右侧加粗弯折返回箭头 · 用于二级游戏菜单、贴纸相册与绘本书架",
                          "上下拨动挑卡片 → 短按打开该分类/游戏 → 长按 1 秒返回上一级或回家",
                          m, "audio/guide/guide_751.wav")) return false;
        }
        // 3: BootTalk (Home side BOOT talk cue, slot 0 selected)
        {
            SceneModel m{};
            m.kind = SceneKind::Home;
            m.emotion = Emotion::Listening;
            m.home_selection = 0;
            m.status = DefaultStatus(10, 15, 24);
            m.look.stage = 2;
            m.hint = ActionHint::BootTalk;
            if (!AddScene("guide_03_boot_talk", "action_guide", "tab1_firmware",
                          "引导角标 3/11：侧边圆键语音对话（BootTalk）",
                          "首页第 0 格默认联动侧键语音波纹角标 · 引导孩子按机身侧边 BOOT 圆键跟小智团团说话",
                          "短按机身右侧独立小圆键（BOOT）开始语音聊天，团团竖起耳朵认真倾听",
                          m, "audio/guide/guide_752.wav")) return false;
        }
        // 4: HoldDialRecord (Parrot voice changer)
        {
            int16_t parrot_buf[1600]{};
            ParrotSession ps;
            ps.Bind(parrot_buf, 1600);
            ParrotOutput po{};
            (void)ps.Open(1000, ParrotContext{}, &po);
            (void)ps.Input(GameInput::Down, 1100);  // Chipmunk voice selected
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = ParrotGameView(ps.View());
            m.hint = ActionHint::HoldDialRecord;
            if (!AddScene("guide_04_hold_dial_record", "action_guide", "tab1_firmware",
                          "引导角标 4/11：按住中心说话录音（HoldDialRecord）",
                          "实心长按圆心 + 麦克风声波 · 小鹦鹉纯内存变声学舌（5 种音色，退出即清零绝不落盘）",
                          "上下拨轮切换小鹦鹉/花栗鼠/大狗熊/机器人/回声 → 按住拨轮中心说话（最长5秒）→ 松手听团团变声学你",
                          m, "audio/guide/guide_753.wav")) return false;
        }
        // 5: PressToStart (Toothbrush hourglass ready)
        {
            RoutineTimer timer;
            RoutineOutput ro{};
            (void)timer.Open(RoutineKind::Brush, 1000, false, &ro, true);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = RoutineGameView(timer.View(1000));
            m.hint = ActionHint::PressToStart;
            if (!AddScene("guide_05_press_to_start", "action_guide", "tab1_firmware",
                          "引导角标 5/11：短按一下开始沙漏（PressToStart）",
                          "向下箭头轻触圆环 · 确保刷牙/洗手必须由真实物理按键确认启动（防语音误记账）",
                          "挤好牙膏准备好后 → 轻轻短按一下拨轮中心，启动 2 分钟流沙陪伴计时",
                          m, "audio/guide/guide_754.wav")) return false;
        }
        // 6: TiltBoard (Motion ball track)
        {
            MotionGameSession ball;
            GameOutput go{};
            (void)ball.Start(MotionKind::Ball, 42, 3, 1000, &go);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = ball.View();
            m.hint = ActionHint::TiltBoard;
            if (!AddScene("guide_06_tilt_board", "action_guide", "tab1_firmware",
                          "引导角标 6/11：左右轻轻歪一歪（TiltBoard）",
                          "微倾机身外框 + 左右双向箭头 · 用于体感滚球与四向重力迷宫",
                          "双手拿稳团团，慢慢向左或向右倾斜约 17°，让小球一格一格滚进圆洞（剧烈摇晃不计分）",
                          m, "audio/guide/guide_755.wav")) return false;
        }
        // 7: ShakeGentle (Shake dice)
        {
            PlaySession dice;
            GameOutput go{};
            (void)dice.Start(PlayGame::Dice, 108, 1000, &go, 0);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = dice.View();
            m.hint = ActionHint::ShakeGentle;
            if (!AddScene("guide_07_shake_gentle", "action_guide", "tab1_firmware",
                          "引导角标 7/11：轻轻摇一摇机身（ShakeGentle）",
                          "直立小机身 + 两侧双道律动弧 · 用于摇骰子、摇果树、洗澡搓泡泡与挠痒痒",
                          "轻轻摇晃团团投出骰子（切勿用力猛甩），看清点数后用拨轮选出一样多的圆点卡",
                          m, "audio/guide/guide_756.wav", 24, PlayGamePromptText(PlayGame::Dice))) {
                return false;
            }
        }
        // 8: FlipFaceDown (Peekaboo hide)
        {
            MotionGameSession peek;
            GameOutput go{};
            (void)peek.Start(MotionKind::Peekaboo, 7, 3, 1000, &go);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = peek.View();
            m.hint = ActionHint::FlipFaceDown;
            if (!AddScene("guide_08_flip_face_down", "action_guide", "tab1_firmware",
                          "引导角标 8/11：翻转屏幕朝下趴好（FlipFaceDown）",
                          "翻转弧线箭头 + 实心朝下机身 · 用于躲猫猫藏身、天黑请闭眼与洗澡冲水",
                          "把团团翻过来屏幕朝下平放在桌面藏好至少 2 秒钟，和团团玩躲猫猫",
                          m, "audio/guide/guide_757.wav", kPeekabooGameId)) return false;
        }
        // 9: FlipFaceUp (Peekaboo hidden -> turn back up)
        {
            MotionGameSession peek;
            GameOutput go{};
            (void)peek.Start(MotionKind::Peekaboo, 7, 3, 1000, &go);
            (void)peek.OnGesture(Gesture::FaceDown, 1200);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = peek.View();
            m.hint = ActionHint::FlipFaceUp;
            if (!AddScene("guide_09_flip_face_up", "action_guide", "tab1_firmware",
                          "引导角标 9/11：翻回正面面对宝宝（FlipFaceUp）",
                          "空心正面小屏 + 向上翻转箭头 · 引导把扣下的团团重新翻回正面揭晓惊喜",
                          "数两秒后把团团翻回正面面对你，『找到你啦！』团团开心冒爱心",
                          m, "audio/guide/guide_758.wav", kPeekabooGameId)) return false;
        }
        // 10: MicBlow (Blow birthday candles)
        {
            MicGameSession candle;
            GameOutput go{};
            (void)candle.Start(MicGameKind::Candle, 1000, &go);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = candle.View();
            m.hint = ActionHint::MicBlow;
            if (!AddScene("guide_10_mic_blow", "action_guide", "tab1_firmware",
                          "引导角标 10/11：对着麦克风轻轻吹气（MicBlow）",
                          "鼓腮小圆环 + 三缕微风流线 · 仅检测 10ms RMS 气流包络，绝不录制或保存任何音频",
                          "对着麦克风小孔连续轻轻呼气约 0.7 秒，一朵一朵吹灭 3 支生日小蜡烛",
                          m, "audio/guide/guide_759.wav", kMicCandleGameId)) return false;
        }
        // 11: MicClap (Clap rhythm back)
        {
            MicGameSession clap;
            GameOutput go{};
            (void)clap.Start(MicGameKind::ClapRhythm, 1000, &go);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = clap.View();
            m.hint = ActionHint::MicClap;
            if (!AddScene("guide_11_mic_clap", "action_guide", "tab1_firmware",
                          "引导角标 11/11：跟着节拍拍拍小手（MicClap）",
                          "双掌相击 + 顶部星芒火花 · 纯包络脉冲间隔识别，无录音零隐私风险",
                          "先安静听团团示范 3 声节拍，听到提示音后按相同快慢节奏拍拍手回应",
                          m, "audio/guide/guide_760.wav", kMicClapGameId)) return false;
        }
        // 12: Anti-stuck coaching emphasis pill (guide_emphasis = true)
        {
            PlaySession maze;
            GameOutput go{};
            (void)maze.Start(PlayGame::Maze, 2026, 1000, &go, 1);
            ActionGuideTracker tracker;
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = maze.View();
            (void)tracker.OnScene(m, 1000);
            (void)tracker.OnInput(InputKind::DialPress, 12000);
            const GuideDecision coaching = tracker.OnInput(InputKind::DialUp, 12500);
            m.hint = coaching.hint;
            m.guide_emphasis = coaching.emphasis;
            if (!AddScene("guide_12_emphasis_coaching", "action_guide", "tab1_firmware",
                          "防卡壳温和纠偏：误按拨轮双层高亮胶囊（guide_emphasis）",
                          "当体感/麦克风场景连续误触拨轮 ≥2 次，右上角浮现双层圆角胶囊与星芒，并播放 770 号温和纠偏提示（≥10s 冷却不唠叨）",
                          "『不用按啦，把团团轻轻歪一歪就好』—— 长按拨轮 1 秒永远允许随时安全退回主页",
                          m, "audio/guide/guide_770.wav", 23, PlayGamePromptText(PlayGame::Maze), 1)) {
                return false;
            }
        }
        return true;
    }

    bool ExportOneCardRound(const std::string& id, const std::string& category,
                            PlayGame pg, uint8_t stars, uint32_t seed,
                            const std::string& title_zh, const std::string& subtitle_zh,
                            uint8_t highlight = 1, GameFeedback fb = GameFeedback::None) {
        const PlayGameInfo* info = FindPlayGame(pg);
        if (!info) return false;
        const StarCardPool scp = PlayPoolForStars(pg, stars);
        if (!scp.pool || scp.count == 0) return false;
        GameSession gs;
        GameOutput go{};
        if (!gs.Start(scp.pool, scp.count, info->id, seed, scp.rounds, 1000, &go)) return false;
        if (highlight == 1) (void)gs.Input(GameInput::Down, 1100);
        if (highlight == 2) {
            (void)gs.Input(GameInput::Down, 1100);
            (void)gs.Input(GameInput::Down, 1200);
        }
        SceneModel m{};
        m.kind = SceneKind::Game;
        m.game = gs.View();
        if (fb != GameFeedback::None) m.game.feedback = fb;
        const std::string rule = PlayGamePromptText(pg) ? PlayGamePromptText(pg) : "";
        const std::string tip = "开局自动播报中文口头规则：「" + rule +
                                "」→ 上下拨轮选图卡，短按作答，12 秒无操作自动重播一次规则";
        const std::string audio = fb == GameFeedback::Right ? "audio/tones/game_right.wav"
                                                            : "audio/tones/game_prompt.wav";
        return AddScene(id, category, "tab2_games", title_zh, subtitle_zh, tip, m, audio,
                        info->id, rule, stars);
    }

    bool ExportGameMenuAndBrainScenes() {
        // 1. Level-1 & Level-2 Play Menus with 0/1/2/3 stars & 3-star double border
        {
            GameMenu menu;
            menu.SetRecommendation({GameChoice::EmotionMatch, GameChoice::RhythmBand, GameChoice::AddSub});
            menu.SetCourseAvailability(3);
            (void)menu.Start(1000, 0, ActivityGroup::Play);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = menu.View();
            if (!AddScene("menu_top_categories", "games_menu", "tab2_games",
                          "游戏大本营一级菜单：今日推荐 / 思维课 / 学英语",
                          "V21 统一导航：原动脑筋与小课堂合并为『思维课』，根据时间段与年龄段智能推荐首卡",
                          "上下拨轮切换分类大卡片 -> 短按进入思维课目录 -> 长按返回团团首页",
                          m, "audio/guide/guide_751.wav")) return false;
        }
        {
            GameMenu menu;
            menu.SetRecommendation({GameChoice::EmotionMatch, GameChoice::RhythmBand, GameChoice::AddSub});
            menu.SetCourseAvailability(3);
            (void)menu.Start(1000, 3, ActivityGroup::Play);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = menu.View();
            if (!AddScene("menu_top_album_courses", "games_menu", "tab2_games",
                          "游戏大本营一级菜单：动一动 / 听声音 / 贴纸册",
                          "TF 卡 KPG1 课程包自动合入『思维课』统一管理；贴纸册直达 25 枚贴纸相册",
                          "上下拨轮浏览分类 -> 短按打开对应乐园 -> 长按 1 秒返回首页",
                          m, "audio/guide/guide_751.wav")) return false;
        }
        {
            GameMenu menu;
            menu.SetGameStar(66, 0);  // EmotionMatch: 0 stars
            menu.SetGameStar(62, 1);  // OddOneOut: 1 star
            menu.SetGameStar(65, 2);  // WhereIsIt: 2 stars
            (void)menu.StartOn(1000, GameChoice::OddOneOut);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = menu.View();
            if (!AddScene("menu_stars_0_1_2", "games_menu", "tab2_games",
                          "二级游戏卡片星级递进：0 星 / 1 星 / 2 星角标对照",
                          "左卡懂情绪（0星无角标）· 中卡找不同类（1星）· 右卡空间方位（2星，自动抽取后半高阶题库）",
                          "每局自然通关且答对 ≥1 题自动升 1 颗星（只升不降无惩罚），上下拨轮选游戏短按开玩",
                          m, "audio/guide/guide_751.wav")) return false;
        }
        {
            GameMenu menu;
            menu.SetGameStar(61, 1);  // CountCompare: 1 star
            menu.SetGameStar(63, 2);  // HalfMatch: 2 stars
            menu.SetGameStar(60, 3);  // AddSub: 3 stars (double border!)
            (void)menu.StartOn(1000, GameChoice::AddSub);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = menu.View();
            if (!AddScene("menu_stars_3_double_border", "games_menu", "tab2_games",
                          "二级游戏卡片满星特效：1 星 / 2 星 / 3 星双层金边",
                          "右卡『加一加少一少』达成 3 星满贯：自动绘制三颗实心星与专属内嵌双层荣耀边框（满星局升级为 4 轮挑战）",
                          "获得 3 星后卡片永久保留双层荣耀框，并计入团团成长阶段总积分与『十星小达人』贴纸",
                          m, "audio/tones/game_right.wav", 60, PlayGamePromptText(PlayGame::AddSub), 3)) {
                return false;
            }
        }
        // 1a. V21 Thinking Course Level Picker, 1-10 Math Lesson, New Symmetry & Next-Level Result!
        {
            ThinkingProgressStore prog;
            prog.RecordLevelComplete(60, 0, 6, 3);
            prog.RecordLevelComplete(60, 1, 6, 2);
            uint8_t stars[kThinkingMaxLevels]{};
            prog.CopyLevelStars(60, stars);
            ThinkingLevelMenu lm;
            (void)lm.Open(GameChoice::AddSub, PlayAddSubArt(2, false, 1, 0), 6,
                          prog.NextRecommendedLevel(60, 6), prog.ClearedMask(60), stars, 1000);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = lm.View();
            if (!AddScene("v21_thinking_level_select", "games_v10_brain", "tab2_games",
                          "V21 思维课选关页：加减法 第1关-第6关（每关8题共48题）",
                          "自动定位下一未通关关卡，已完成关卡显示对勾勋章与1-3星成绩，长按返回选课目录",
                          "上下拨轮选关卡 -> 短按直接开课 -> 掉电自动保存关卡进度",
                          m, "audio/guide/guide_751.wav")) return false;
        }
        {
            GameView v{};
            v.rounds = 8;
            v.round = 4;
            v.option_count = 3;
            v.highlight = 1;
            v.question_art = PlayAddSub10Art(6, false, 4);
            v.options = {static_cast<uint16_t>(PlayArt::Dots8),
                         static_cast<uint16_t>(PlayArt::Dots10),
                         static_cast<uint16_t>(PlayArt::Dots9)};
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = v;
            if (!AddScene("v21_addsub_10_lesson", "games_v10_brain", "tab2_games",
                          "V21 思维课 10以内加减法：6+4=10 凑十法 + 8题进度列",
                          "数域从6以内扩充至1-10，右侧紧凑进度列清晰显示 4/8 进度与十格阵点卡",
                          "关内答错的题目将在末尾自动温和复现重练，巩固学会再通关",
                          m, "audio/tones/game_right.wav", 60, PlayGamePromptText(PlayGame::AddSub), 3)) {
                return false;
            }
        }
        {
            GameView v{};
            v.rounds = 8;
            v.round = 6;
            v.option_count = 3;
            v.highlight = 0;
            v.question_art = PlayHalfArt(11, false);  // V21 Rocket symmetry motif!
            v.options = {PlayHalfArt(11, true), PlayHalfArt(10, true), PlayHalfArt(15, true)};
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = v;
            if (!AddScene("v21_halfmatch_rocket", "games_v10_brain", "tab2_games",
                          "V21 思维课拼一半进阶：新增火箭/皇冠/瓢虫等20种对称图形",
                          "对称图库从10种翻倍至20种（6关共48题），激发孩子空间镜像观察力",
                          "拨轮切换右半边轮廓 -> 短按确认拼合",
                          m, "audio/tones/game_right.wav", 63, PlayGamePromptText(PlayGame::HalfMatch), 2)) {
                return false;
            }
        }
        {
            QuizResultMenu rm;
            rm.OpenThinking(2000, /*has_next_level=*/true, 3);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = rm.View();
            if (!AddScene("v21_thinking_result_next", "games_v10_brain", "tab2_games",
                          "V21 思维课通关结算页：下一关 / 再玩一次 / 换一门课",
                          "每关8题完成后不再踢回主页，默认高亮『下一关』方便连续闯关学习",
                          "短按直接进入下一关 -> 拨轮可选再练一次或换一门课",
                          m, "audio/tones/game_right.wav")) return false;
        }
        // 1b. Categorized English Learning Flashcards (500-word KEP1 shelf + unit picker + OpenMoji cards)
        {
            GameMenu top;
            top.SetRecommendation({GameChoice::Shapes, GameChoice::Ball, GameChoice::Parrot});
            (void)top.Start(1000, 2);  // Highlight "学英语" on level-1 Play menu
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = top.View();
            if (!AddScene("english_menu_top", "games_menu", "tab2_games",
                          "学英语一级入口：游乐园首屏直达 ABC 卡片",
                          "一级游戏菜单首屏并列『今日推荐 / 动脑筋 / 学英语』，大号圆体 ABC 卡片清晰醒目",
                          "上下拨轮选中学英语，短按直接打开 15 大分类 500 词 TF 卡词库书架",
                          m, "audio/guide/guide_751.wav")) return false;
        }
        if (!english_dir_.empty() && fs::is_directory(english_dir_)) {
            EnglishProgressStore prog;
            prog.MarkUnitCompleted("animals", 0, 4);  // Show Unit 1 star + auto-resume Unit 2
            EnglishCardSession es;
            EnglishCardOutput eout{};
            if (es.StartShelf(english_dir_.string().c_str(), &prog, 777, 1000, &eout)) {
                SceneModel m{};
                m.kind = SceneKind::Game;
                m.game = es.View();
                if (!AddScene("english_menu_categories", "games_menu", "tab2_games",
                              "学英语 15 大分类书架（共 500 词 / 50 单元）",
                              "TF 卡 KEP1 词包动态加载，上方展示分类封面大图与词量，下方三张滑动分类卡带中文标题与完成度",
                              "拨轮选分类短按进入单元选关，后续拷入新词包无需重刷固件",
                              m, "audio/guide/guide_751.wav")) return false;

                // Enter Animals UnitSelect (4 units, Unit 1 starred, Unit 2 auto-highlighted!)
                (void)es.Input(GameInput::Press, 1200);
                m.game = es.View();
                if (!AddScene("english_unit_select_animals", "games_menu", "tab2_games",
                              "动物世界单元选关（每单元 10 词 + 听音闯关）",
                              "每类自动拆分为每组 10 词的小单元并记住上次学习进度，已完成单元点亮五角星",
                              "拨轮选单元短按开始点读，长按返回 15 大分类书架",
                              m, "audio/guide/guide_751.wav")) return false;

                // Navigate to Unit 3 (Zoo: Lion = card 0) and export EN + ZH states + Quiz!
                (void)es.Input(GameInput::Down, 1300);  // Unit 3 (index 2)
                (void)es.Input(GameInput::Press, 1400);  // Browse Unit 3 card 0 = Lion
                m.game = es.View();
                if (!AddScene("english_card_food_apple_en", "games_menu", "tab2_games",
                              "英语闪卡（动物世界 U3 1/10 纯英文态）：Lion",
                              "OpenMoji 黑白粗线绘本插画 + 46px 粗圆体英文 + 趣味短句，翻卡自动播报纯正儿童英文",
                              "拨轮翻卡（2x5 十格进度点阵），短按朗读中文释义",
                              m, "audio/tones/game_prompt.wav")) return false;

                (void)es.Input(GameInput::Press, 1500);  // Toggle Chinese pill ON
                m.game = es.View();
                if (!AddScene("english_card_food_apple_zh", "games_menu", "tab2_games",
                              "英语闪卡（短按读中文态）：Lion / 狮子",
                              "短按拨轮朗读中文释义『狮子』，22px 粗体中文胶囊反黑高亮并显示声波，零固件字库扩容",
                              "再次短按可重听英文原句，长按退回单元列表",
                              m, "audio/tones/game_prompt.wav")) return false;

                // Wrap Up -> Quiz entry card -> start 3-option Quiz
                (void)es.Input(GameInput::Up, 1600);
                m.game = es.View();
                if (!AddScene("english_card_quiz_entry", "games_menu", "tab2_games",
                              "单元听音小挑战入口卡（Quiz!）",
                              "学完本单元 10 张词卡（或首页向上一键直达）即可短按进入本单元三选一听音找卡挑战",
                              "短按立即开启 3 轮听音找卡，通关自动点亮本单元五角星",
                              m, "audio/tones/game_prompt.wav")) return false;

                (void)es.Input(GameInput::Press, 1700);
                m.game = es.View();
                if (!AddScene("english_quiz_round", "games_menu", "tab2_games",
                              "单元三选一听音找卡挑战（Where is ...?）",
                              "团团竖耳聆听并发出英文提问，下方三张 144x112 绘本插画图卡拨轮选择短按作答",
                              "每局 3 轮，通关自动解锁并跳转到下一单元",
                              m, "audio/tones/game_right.wav")) return false;

                // Additional showcase cards across Categories (Fruits, Vehicles, Colors, Numbers, Actions)
                struct KepShowcase {
                    uint8_t deck;
                    uint8_t unit;
                    uint8_t card;
                    const char* id;
                    const char* title;
                    const char* sub;
                };
                const KepShowcase kShowcase[] = {
                    {0, 0, 0, "english_card_animals_cat",
                     "英语闪卡（动物世界 U1 1/10）：Cat",
                     "V19 写实自然百科绘本灰阶网点小猫大图 + 英文例句 + 预渲染中文胶囊，黑白墨水屏细腻易认"},
                    {3, 1, 6, "english_card_vehicles_firetruck",
                     "英语闪卡（交通出行 U2 7/10）：Rocket",
                     "航天火箭矢量插画配合圆润英文字体，覆盖 30 种海陆空交通工具词汇"},
                    {8, 0, 0, "english_card_daily_book",
                     "英语闪卡（颜色形状 U1 1/10）：Red",
                     "黑白墨水屏专属颜色徽章设计：标志性具象物（苹果）+ 色彩标签，黑白屏也能轻松学颜色"},
                    {9, 0, 5, "english_card_num_three",
                     "英语闪卡（数字时间 U1 6/10）：Five",
                     "超大圆体数字配合对应数量实心五角星，兼顾英文启蒙与数感认知"},
                    {10, 0, 4, "english_card_nature_cloud",
                     "英语闪卡（开心动作 U1 5/10）：Swim",
                     "40 个高频日常动作词汇配合生动人物动作简笔画，亲子可边看边比划"},
                };
                for (const auto& sc : kShowcase) {
                    EnglishCardSession s2;
                    EnglishCardOutput o2{};
                    if (!s2.StartShelf(english_dir_.string().c_str(), &prog, 55, 2000, &o2)) continue;
                    for (uint8_t d = 0; d < sc.deck; ++d) (void)s2.Input(GameInput::Down, 2100 + d * 200);
                    (void)s2.Input(GameInput::Press, 6000);  // UnitSelect
                    for (int guard = 0; s2.UnitIndex() != sc.unit && guard < 16; ++guard) {
                        (void)s2.Input(GameInput::Down, 6400 + guard * 200);
                    }
                    (void)s2.Input(GameInput::Press, 10000);  // Browse
                    for (uint8_t c = 0; c < sc.card; ++c) (void)s2.Input(GameInput::Down, 10400 + c * 200);
                    m.game = s2.View();
                    if (!AddScene(sc.id, "games_menu", "tab2_games", sc.title, sc.sub,
                                  "拨轮翻卡自动播报英文，短按听中文，长按返回单元选关",
                                  m, "audio/tones/game_prompt.wav")) return false;
                }
            }
        } else {
            // Offline fallback previews (used when KEP1 directory is not supplied in CI).
            EnglishCardSession es;
            EnglishCardOutput eout{};
            if (es.StartShelf(nullptr, nullptr, 777, 1000, &eout)) {
                SceneModel m{};
                m.kind = SceneKind::Game;
                m.game = es.View();
                if (!AddScene("english_menu_categories", "games_menu", "tab2_games",
                              "学英语分类书架（无卡离线内置 6 大分类 / 48 词）",
                              "插入 TF 卡自动扩展至 15 大分类 500 词，无卡时优雅回退至内置 48 词离线启蒙包",
                              "拨轮选分类短按进入点读闪卡，长按返回游戏菜单",
                              m, "audio/guide/guide_751.wav")) return false;
            }
            struct EngSample {
                const char* id;
                EnglishCategory cat;
                uint8_t idx;
                bool zh;
                const char* title;
                const char* sub;
            };
            const EngSample kSamples[] = {
                {"english_card_food_apple_en", EnglishCategory::Food, 0, false,
                 "英语闪卡（美味食物 1/8 纯英文态）：Apple",
                 "翻卡自动播放纯正美式儿童英文单词与趣味短句，大图 + 46px 粗圆体英文醒目易认"},
                {"english_card_food_apple_zh", EnglishCategory::Food, 0, true,
                 "英语闪卡（短按读中文态）：Apple / 苹果",
                 "短按拨轮即时朗读中文释义『苹果』，底部中文胶囊反黑高亮并显示声波，再按可重听英文"},
                {"english_card_animals_cat", EnglishCategory::Animals, 0, false,
                 "英语闪卡（动物朋友 1/8）：Cat",
                 "左侧重绘坐姿小猫团团陪伴点读，右侧大画幅插画搭配圆体英文与进度点阵"},
                {"english_card_vehicles_firetruck", EnglishCategory::Vehicles, 6, false,
                 "英语闪卡（交通工具 7/8）：Fire Truck",
                 "多词短语自动居中排版，高对比轮廓在 1-bit 墨水屏上无模糊锐利呈现"},
                {"english_card_daily_book", EnglishCategory::Daily, 6, false,
                 "英语闪卡（日常物品 7/8）：Book",
                 "专为英语闪卡新增的翻开绘本 / 小床 / 云朵 / 立体数字等专属高对比矢量图素"},
                {"english_card_nature_cloud", EnglishCategory::Nature, 3, false,
                 "英语闪卡（自然天气 4/8）：Cloud",
                 "全黑白友好选词，自然天气形象生动"},
                {"english_card_num_three", EnglishCategory::NumShape, 2, false,
                 "英语闪卡（数字形状 3/8）：Three",
                 "2 倍放大粗圆数字配合对应数量实心五角星，兼顾英文启蒙与数感认知"},
                {"english_card_quiz_entry", EnglishCategory::Food, kEnglishQuizCardIndex, false,
                 "英语听音小挑战入口卡（Quiz!）",
                 "学完词卡（或首页向上一键直达）即可短按进入本分类三选一听音找卡小挑战"},
            };
            for (const auto& s : kSamples) {
                SceneModel m{};
                m.kind = SceneKind::Game;
                m.game.sound = kSoundEnglish;
                m.game.sa = static_cast<uint8_t>(s.cat);
                m.game.sb = s.idx;
                m.game.sc = s.zh ? 1 : 0;
                if (!AddScene(s.id, "games_menu", "tab2_games", s.title, s.sub,
                              "拨轮翻卡自动播纯英文，短按听中文，长按返回分类列表",
                              m, "audio/tones/game_right.wav")) return false;
            }
            EnglishCardSession qs;
            EnglishCardOutput qout{};
            (void)qs.Start(EnglishCategory::Food, 777, 1000, &qout);
            (void)qs.Input(GameInput::Up, 1100);
            (void)qs.Input(GameInput::Press, 1200);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = qs.View();
            if (!AddScene("english_quiz_round", "games_menu", "tab2_games",
                          "英语分类三选一听音找卡挑战（Where is the ...?）",
                          "团团语音提问英文单词，下方三张大画幅图卡拨轮选择短按作答，答对欢呼并重读英文巩固记忆",
                          "每局 3 轮，长按随时退回闪卡点读模式，轻松无压力巩固词汇",
                          m, "audio/tones/game_right.wav")) return false;
        }

        // 2. All 8 NEW V10 cognitive/math/logic/emotion/safety games x 2 difficulty levels = 16 scenes!
        struct V10Pair {
            PlayGame pg;
            const char* id_easy;
            const char* title_easy;
            const char* sub_easy;
            uint32_t seed_easy;
            const char* id_hard;
            const char* title_hard;
            const char* sub_hard;
            uint32_t seed_hard;
        };
        const V10Pair kV10Games[8] = {
            {PlayGame::AddSub,
             "v10_addsub_easy", "V10 新游戏 ① 加一加少一少（入门加法题）",
             "PlayAddSubArt 复合图素 · 盘中直观展示水果/星星 +1 添入，选出合并后总数点卡（30 题库前段）", 1,
             "v10_addsub_hard", "V10 新游戏 ① 加一加少一少（3 星减法挑战）",
             "3 星高阶池（4 轮）· 盘中 4~5 个物品划去 -1/-2 拿走标记，推理剩余数量", 19},
            {PlayGame::CountCompare,
             "v10_compare_easy", "V10 新游戏 ② 比多少（入门悬殊对比）",
             "PlayBasketArt 果篮图素 · 题干提示『找更多』，在三只果篮中直观找出数量最多的一篮", 2,
             "v10_compare_hard", "V10 新游戏 ② 比多少（3 星相近数量求少）",
             "3 星高阶池 · 题干切换『找更少』且果篮数量相近（4 vs 5 vs 6），锻炼数感目测比较", 23},
            {PlayGame::OddOneOut,
             "v10_oddone_easy", "V10 新游戏 ③ 谁和大家不一样（入门找异类）",
             "PlayOddRowArt 三联图 · 同类果蔬中混入一只小动物，培养基础分类与观察力", 3,
             "v10_oddone_hard", "V10 新游戏 ③ 谁和大家不一样（3 星跨类辨析）",
             "3 星高阶池 · 交通工具与日常穿戴用品混合排列，找出属性不同的一项", 27},
            {PlayGame::HalfMatch,
             "v10_halfmatch_easy", "V10 新游戏 ④ 拼出另一半（入门对称图形）",
             "PlayHalfArt 对称轴切分 · 观察左侧半颗心/五角星轮廓，选出能拼合完整的右半边", 4,
             "v10_halfmatch_hard", "V10 新游戏 ④ 拼出另一半（3 星复杂轮廓）",
             "3 星高阶池 · 蝴蝶翅膀/松树/雪人等精细凹凸轮廓左右镜像配对", 29},
            {PlayGame::SequenceNext,
             "v10_seq_easy", "V10 新游戏 ⑤ 先做什么再做什么（入门生长顺序）",
             "PlaySeqStripArt 三步故事条 · 种子 → 发芽 → ？，顺向推理自然生长第三步", 5,
             "v10_seq_hard", "V10 新游戏 ⑤ 先做什么再做什么（3 星中间步推理）",
             "3 星高阶池 · 隐藏第 1 步或中间第 2 步问号格，逆向/补全洗手或蝴蝶蜕变生活链条", 31},
            {PlayGame::WhereIsIt,
             "v10_where_easy", "V10 新游戏 ⑥ 空间方位小侦探（入门上下与盒内方位）",
             "统一开口小木箱参照系 · 认识『在木箱上面 / 下面 / 里面』，题干与三张选项卡容器造型完全一致", 4,
             "v10_where_hard", "V10 新游戏 ⑥ 空间方位小侦探（3 星里外左右）",
             "3 星高阶池 · 同一开口小木箱参照物下辨析『在木箱里面 / 在上面 / 在左边』精细空间方位", 50},
            {PlayGame::EmotionMatch,
             "v10_emotion_easy", "V10 新游戏 ⑦ 懂情绪好朋友（收到蝴蝶结礼物→开心）",
             "具象小故事配大五官表情 · 丝带蝴蝶结礼物盒情境配对笑弯眼开心/落泪难过/圆眼惊讶表情卡", 58,
             "v10_emotion_hard", "V10 新游戏 ⑦ 懂情绪好朋友（3 星共情反向配对：难过→积木倒了）",
             "3 星高阶池 · 看到撇嘴泪珠难过表情反推倒塌积木小故事，培养同理心与情绪表达", 1},
            {PlayGame::DailySafety,
             "v10_safety_easy", "V10 新游戏 ⑧ 安全好习惯小卫士（红绿灯小人与斑马线）",
             "儿童安全具象简笔画 · 红灯小人站立停步 vs 斑马线行走，告别抽象符号秒懂交通规则", 58,
             "v10_safety_hard", "V10 新游戏 ⑧ 安全好习惯小卫士（3 星防烫水壶与收玩具）",
             "3 星高阶池 · 滚烫冒热气水壶摆手不碰、玩完积木收回玩具箱等居家安全习惯", 48},
        };
        for (const auto& vp : kV10Games) {
            if (!ExportOneCardRound(vp.id_easy, "games_v10_brain", vp.pg, 0, vp.seed_easy,
                                    vp.title_easy, vp.sub_easy, 0)) {
                return false;
            }
            if (!ExportOneCardRound(vp.id_hard, "games_v10_brain", vp.pg, 3, vp.seed_hard,
                                    vp.title_hard, vp.sub_hard, 1)) {
                return false;
            }
        }
        // Extra showcase scenes for redrawn sun-hat/scarf/mittens, thundercloud emotion & half-body cheer!
        if (!ExportOneCardRound("v10_safety_sunny_gear", "games_v10_brain", PlayGame::DailySafety,
                                0, 8, "V10 安全常识特写：烈日防晒戴宽檐遮阳帽",
                                "具象穿戴简笔画 · 太阳晒晒选蝴蝶结宽檐太阳帽（对比流苏针织围巾与保暖连指手套）", 0)) {
            return false;
        }
        if (!ExportOneCardRound("v10_emotion_thunder", "games_v10_brain", PlayGame::EmotionMatch,
                                0, 7, "V10 情绪故事特写：乌云闪电轰隆隆（吓一跳）",
                                "具象乌云大闪电取代抽象感叹号 · 引导宝宝识别打雷害怕情绪并获得温暖安抚", 0)) {
            return false;
        }
        if (!ExportOneCardRound("v10_seq_cheer_right", "games_v10_brain", PlayGame::SequenceNext,
                                2, 5, "答对欢呼姿态特写：半身团团高举双爪笑弯眼",
                                "半身灵动团团 · 答对瞬间双爪高举欢呼 + 笑弯眼冒爱心，严格守住 y < 296 局刷边界",
                                0, GameFeedback::Right)) {
            return false;
        }

        // 3. All 9 expanded classic card games (36-52 rounds each) + Clock & Weather
        struct ClassicCard {
            PlayGame pg;
            const char* id;
            const char* title_zh;
            const char* sub_zh;
            uint8_t stars;
            uint32_t seed;
        };
        const ClassicCard kClassicCards[9] = {
            {PlayGame::Shapes, "classic_shapes", "经典扩充卡片：找形状（36 题库）",
             "大小与形状识别 · 从 3 张几何卡片中找出与题干一致的形状", 1, 11},
            {PlayGame::Counting, "classic_counting", "经典扩充卡片：数一数（36 题库）",
             "积木堆与圆点数数对应 · 建立 1~5 数量守恒概念", 1, 12},
            {PlayGame::SpotDiff, "classic_spot_diff", "经典扩充卡片：找不同（36 题库）",
             "上下两排图形比对 · 找出第 1 / 第 2 / 第 3 个位置哪一格偷偷变了样", 2, 13},
            {PlayGame::MamaBaby, "classic_mama_baby", "经典扩充卡片：妈妈找宝宝（36 题库）",
             "动物亲子配对 · 帮猫咪、小狗、小鸭、小兔妈妈找到自己的宝宝", 1, 14},
            {PlayGame::SizeOrder, "classic_size_order", "经典扩充卡片：大小排队（40 题库）",
             "大中小递增/递减序列 · 判断问号空缺处该放多大尺寸的图形", 2, 15},
            {PlayGame::Pattern, "classic_pattern", "经典扩充卡片：找规律（52 题库）",
             "ABAB / AABAAB / ABCABC 序列推理 · 猜猜问号格下一个是谁", 3, 16},
            {PlayGame::Classify, "classic_classify", "经典扩充卡片：能不能吃分类（36 题库）",
             "生活常识分类 · 根据餐具『能吃/不能吃』提示选出食物或日用品", 1, 17},
            {PlayGame::Shadow, "classic_shadow", "经典扩充卡片：找影子（39 题库）",
             "棋盘格剪影轮廓辨识 · 找出物品对应的黑色剪影形状", 2, 18},
            {PlayGame::LeftRight, "classic_left_right", "经典扩充卡片：左右与中间（36 题库）",
             "箭头方向结合图形 · 选出图形位于盒子左侧、中间或右侧的卡片", 2, 21},
        };
        for (const auto& cc : kClassicCards) {
            if (!ExportOneCardRound(cc.id, "games_classic", cc.pg, cc.stars, cc.seed,
                                    cc.title_zh, cc.sub_zh, 1)) {
                return false;
            }
        }

        // Live Clock & Weather rounds
        {
            GameRound clock_pool[4]{};
            const size_t n = BuildClockPool(true, 8, 0, 2, clock_pool);
            GameSession gs;
            GameOutput go{};
            (void)gs.Start(clock_pool, n, 38, 9, 3, 1000, &go);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = gs.View();
            const std::string rule = PlayGamePromptText(PlayGame::Clock);
            if (!AddScene("classic_clock", "games_classic", "tab2_games",
                          "实时时钟卡片：认时钟（结合 RTC 当前时间）",
                          "表盘指针 + 日月晨昏图标 · 首题实时读取设备时钟，问小朋友这个时间该吃饭、玩耍还是睡觉",
                          "开局播报：「" + rule + "」→ 拨轮选出对应作息活动图卡",
                          m, "audio/tones/game_prompt.wav", 38, rule, 2)) return false;
        }
        {
            GameRound weather_pool[4]{};
            const size_t n = BuildWeatherPool(true, 120, 2, weather_pool);  // 12.0 C cold
            GameSession gs;
            GameOutput go{};
            (void)gs.Start(weather_pool, n, 39, 10, 3, 1000, &go);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = gs.View();
            const std::string rule = PlayGamePromptText(PlayGame::Weather);
            if (!AddScene("classic_weather", "games_classic", "tab2_games",
                          "实时温湿度卡片：天气穿衣（联动 SHTC3 传感器）",
                          "首题自动依据当前室温冷热生成穿衣问答（天冷选围巾手套、天热选短袖太阳镜、下雨选雨伞）",
                          "开局播报：「" + rule + "」→ 拨轮帮团团挑出合适的衣物卡片",
                          m, "audio/tones/game_prompt.wav", 39, rule, 2)) return false;
        }

        // Non-card board & motion games: Memory4, Memory6 (6 cards), 6x5 Maze, Ball, Statue, DayNight, Tree
        {
            PlaySession mem4;
            GameOutput go{};
            (void)mem4.Start(PlayGame::Memory4, 301, 1000, &go, 0);
            (void)mem4.Input(GameInput::Press, 1100);  // flip card 0
            (void)mem4.Input(GameInput::Down, 1200);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = mem4.View();
            const std::string rule = PlayGamePromptText(PlayGame::Memory4);
            if (!AddScene("classic_memory4", "games_classic", "tab2_games",
                          "记忆翻牌（入门 4 牌对对碰）",
                          "2×2 大牌面 · 翻开一张记住图案，再翻出相同图案即可配对消除",
                          "上下拨动移动光标框 → 短按翻开牌面（满 2 星后自动进阶升级为 6 牌模式）",
                          m, "audio/tones/game_prompt.wav", 21, rule, 0)) return false;
        }
        {
            PlaySession mem6;
            GameOutput go{};
            (void)mem6.Start(PlayGame::Memory6, 302, 1000, &go, 3);
            (void)mem6.Input(GameInput::Press, 1100);  // flip card 0
            (void)mem6.Input(GameInput::Down, 1200);
            (void)mem6.Input(GameInput::Down, 1300);
            (void)mem6.Input(GameInput::Press, 1400);  // flip second card
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = mem6.View();
            const std::string rule = PlayGamePromptText(PlayGame::Memory6);
            if (!AddScene("classic_memory6", "games_classic", "tab2_games",
                          "6 牌进阶记忆翻牌（3×2 双排翻开配对）",
                          "3×2 六张牌阵 · 展示两张牌同时翻开比对瞬间（若不同保留 1.5 秒供记忆后自动合上）",
                          "拨动拨轮在 6 张牌间移动选框 → 短按翻牌找出全部 3 对相同图案",
                          m, "audio/tones/game_prompt.wav", 22, rule, 3)) return false;
        }
        {
            PlaySession maze6x5;
            GameOutput go{};
            (void)maze6x5.Start(PlayGame::Maze, 2026, 1000, &go, 3);
            // Advance to round 2 or verify 6x5 promoted grid!
            // With stars >= 2, round 2 (or promoted maze) reaches 6x5 (cols=6, rows=5):
            // Let's solve round 1 or inspect cols/rows; if round 1 is 5x4, let's check or step to round 2!
            for (int guard = 0; guard < 64 && (maze6x5.Cols() < 6 || maze6x5.Rows() < 5); ++guard) {
                // BFS shortest path from Pos() to Goal() to reach round 2 cleanly!
                const uint8_t cols = maze6x5.Cols();
                const uint8_t rows = maze6x5.Rows();
                const uint8_t total = static_cast<uint8_t>(cols * rows);
                const uint8_t start = maze6x5.Pos();
                const uint8_t goal = maze6x5.Goal();
                std::vector<int> prev(total, -1);
                std::vector<Gesture> move_g(total, Gesture::None);
                std::vector<uint8_t> q = {start};
                prev[start] = start;
                for (size_t qi = 0; qi < q.size(); ++qi) {
                    const uint8_t cur = q[qi];
                    if (cur == goal) break;
                    const uint8_t w = maze6x5.Walls(cur);
                    const int cx = cur % cols;
                    const int cy = cur / cols;
                    const struct { uint8_t bit; int dx; int dy; Gesture g; } dirs[4] = {
                        {1, 0, -1, Gesture::TiltUp},
                        {2, 1, 0, Gesture::TiltRight},
                        {4, 0, 1, Gesture::TiltDown},
                        {8, -1, 0, Gesture::TiltLeft},
                    };
                    for (const auto& d : dirs) {
                        if (!(w & d.bit)) continue;
                        const int nx = cx + d.dx, ny = cy + d.dy;
                        if (nx < 0 || nx >= cols || ny < 0 || ny >= rows) continue;
                        const uint8_t nxt = static_cast<uint8_t>(ny * cols + nx);
                        if (prev[nxt] == -1) {
                            prev[nxt] = cur;
                            move_g[nxt] = d.g;
                            q.push_back(nxt);
                        }
                    }
                }
                if (prev[goal] == -1) break;
                std::vector<Gesture> path;
                for (uint8_t cur = goal; cur != start; cur = static_cast<uint8_t>(prev[cur])) {
                    path.push_back(move_g[cur]);
                }
                std::reverse(path.begin(), path.end());
                uint32_t t = 2000;
                for (Gesture g : path) {
                    (void)maze6x5.OnGesture(Gesture::Level, t);
                    t += 100;
                    go = maze6x5.OnGesture(g, t);
                    t += 100;
                }
                t += PlaySession::kRightMs + 100;
                (void)maze6x5.Tick(t);
                break;
            }
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = maze6x5.View();
            const std::string rule = PlayGamePromptText(PlayGame::Maze);
            const std::string dims = std::to_string(maze6x5.Cols()) + "×" + std::to_string(maze6x5.Rows());
            if (!AddScene("classic_maze_6x5", "games_classic", "tab2_games",
                          "重力倾斜大迷宫（" + dims + " 满星拓展棋盘）",
                          "生成树算法保证 100% 可解 · 上下左右四向微倾机身，每回正一次走一格去吃胡萝卜",
                          "向想去的方向轻轻倾斜机身一格 → 平放回正后再倾下一步，避免溜滑失控",
                          m, "audio/guide/guide_755.wav", 23, rule, 3)) return false;
        }
        {
            MotionGameSession ball;
            GameOutput go{};
            (void)ball.Start(MotionKind::Ball, 88, 3, 1000, &go);
            (void)ball.OnGesture(Gesture::TiltRight, 1500);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = ball.View();
            if (!AddScene("classic_ball_roll", "games_classic", "tab2_games",
                          "体感游戏：滚球进洞（7 格平衡轨道）",
                          "底部 7 格物理轨道 · 倾斜机身让实心小球稳稳滚入目标圆环洞口",
                          "左右轻轻歪一歪机身让球滚动 → 进洞即获团团开心欢呼",
                          m, "audio/guide/guide_755.wav", kBallGameId)) return false;
        }
        {
            PlaySession statue;
            GameOutput go{};
            (void)statue.Start(PlayGame::Statue, 55, 1000, &go, 1);
            MotionStats::Summary moving{};
            moving.samples = 10;
            moving.max_dev_mg = 180;
            uint32_t t = 1500;
            for (int i = 0; i < PlaySession::kMoveWindows; ++i) {
                (void)statue.OnWindow(moving, t);
                t += 500;
            }
            MotionStats::Summary still{};
            still.samples = 10;
            still.max_dev_mg = 20;
            (void)statue.OnWindow(still, t);
            (void)statue.OnWindow(still, t + 500);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = statue.View();
            const std::string rule = PlayGamePromptText(PlayGame::Statue);
            if (!AddScene("classic_statue_freeze", "games_classic", "tab2_games",
                          "体感游戏：我们都是木头人（定格保持 3 秒）",
                          "先随音乐摆动身体 2 秒，看到木头人定格图标后立刻端稳不动坚持 3 秒过关",
                          "听到『一二三木头人』提示后稳稳拿住团团别动，集满定格点即获胜",
                          m, "audio/tones/game_prompt.wav", 26, rule, 1)) return false;
        }
        {
            PlaySession dn;
            GameOutput go{};
            (void)dn.Start(PlayGame::DayNight, 77, 1000, &go, 1);
            (void)dn.OnGesture(Gesture::FaceDown, 1500);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = dn.View();
            const std::string rule = PlayGamePromptText(PlayGame::DayNight);
            if (!AddScene("classic_day_night", "games_classic", "tab2_games",
                          "体感游戏：天黑天亮（弯月夜空翻面互动）",
                          "天黑把团团扣下盖好被子，等 3~5 秒听到『天亮啦』再把团团翻回正面迎太阳",
                          "配合昼夜提示翻转机身，锻炼听觉专注与动作抑制力",
                          m, "audio/guide/guide_758.wav", 27, rule, 1)) return false;
        }
        {
            PlaySession tree;
            GameOutput go{};
            (void)tree.Start(PlayGame::Tree, 99, 1000, &go, 1);
            (void)tree.OnGesture(Gesture::GentleShake, 1500);  // apples fell!
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = tree.View();
            const std::string rule = PlayGamePromptText(PlayGame::Tree);
            if (!AddScene("classic_shake_tree", "games_classic", "tab2_games",
                          "体感+点数游戏：摇果树数苹果",
                          "轻轻摇晃果树掉下苹果后，数一数地上有几颗果子并用拨轮选出对应圆点卡",
                          "第一步轻摇机身摇落苹果 → 第二步上下拨轮点数选出正确数字卡",
                          m, "audio/guide/guide_756.wav", 25, rule, 1)) return false;
        }
        return true;
    }

    bool ExportRhythmAndSoundScenes() {
        const std::string rhythm_rule = RhythmBandPromptText();
        // Rhythm Band 3 phases: Demo, Listen, Cheer
        {
            const GameView gv = RhythmGameView({RhythmPhase::Demo, 1, 3, 4, 0b1010, false, GameFeedback::None});
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = gv;
            if (!AddScene("rhythm_phase1_demo", "rhythm_and_sound", "tab2_games",
                          "节奏乐队阶段 1/3：团团敲鼓与沙锤示范",
                          "4 拍鼓/沙锤交替谱面（实心鼓点+沙锤纹理）· 仅在阶段切换时局刷一次墨水屏，绝不频闪",
                          "安静听团团敲出『咚—沙—咚—沙』示范节奏，等待双音提示切换跟拍",
                          m, "audio/rhythm/rhythm_06.wav", kRhythmBandGameId, rhythm_rule, 2)) return false;
        }
        {
            const GameView gv = RhythmGameView({RhythmPhase::Listen, 1, 3, 4, 0b1010, false, GameFeedback::None});
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = gv;
            if (!AddScene("rhythm_phase2_listen", "rhythm_and_sound", "tab2_games",
                          "节奏乐队阶段 2/3：轮到宝宝跟拍（双鼓槌节拍专属角标）",
                          "右上自动浮现双鼓槌敲鼓专属节奏角标 + 半身团团拢耳倾听 · 每次按键或轻摇实时合成零延迟鼓/沙锤音反馈",
                          "按刚才听到的快慢节奏短按拨轮中心（或轻轻摇晃机身），±200ms 宽容窗口呵护小手",
                          m, "audio/rhythm/rhythm_01.wav", kRhythmBandGameId, rhythm_rule, 2)) return false;
        }
        {
            const GameView gv = RhythmGameView({RhythmPhase::Cheer, 2, 3, 4, 0b0110, false, GameFeedback::Right});
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = gv;
            if (!AddScene("rhythm_phase3_cheer", "rhythm_and_sound", "tab2_games",
                          "节奏乐队阶段 3/3：节拍命中团团欢呼",
                          "团团笑脸冒爱心 + 播放底鼓沙锤三连钟琴欢呼花（若拍错则温和重示范一次，零扣分）",
                          "完成 3 轮节奏合奏即可赢得游戏星级与陪伴成长值",
                          m, "audio/tones/rhythm_cheer.wav", kRhythmBandGameId, rhythm_rule, 2)) return false;
        }

        // Sound Guess 4 themes: Animals, Vehicles, Music, Home
        MemoryPackFile mem_kps(BuildInMemoryKps(10));
        SoundPackReader pack_reader;
        if (!pack_reader.Open(mem_kps)) return false;

        struct GuessCase {
            SoundGuessCategory cat;
            const char* id;
            const char* title_zh;
            const char* sub_zh;
            const char* audio_rel;
            uint32_t seed;
        };
        const GuessCase kGuess[4] = {
            {SoundGuessCategory::Animals, "sound_guess_animals",
             "声音猜猜看 ① 小动物叫声（10 种动物题库）",
             "PlayArt 小猫/小牛/公鸡/青蛙/小马等简笔卡 · 须装载真实审核录音包 guess_animals.kps（无包安全拒绝不拿蜂鸣冒充）",
             "audio/tones/game_prompt.wav", 101},
            {SoundGuessCategory::Vehicles, "sound_guess_vehicles",
             "声音猜猜看 ② 交通工具声（8 种车船飞机题库）",
             "汽车喇叭/火车/消防车/轮船/单车铃铛图卡 · 装载 guess_vehicles.kps 后开启听声辨车挑战",
             "audio/tones/game_prompt.wav", 202},
            {SoundGuessCategory::Music, "sound_guess_music",
             "声音猜猜看 ③ 小小乐器声（10 种乐器无卡离线可玩！）",
             "内置 InstrumentSynth 实时合成军鼓/钢琴/小提琴/木吉他/小号/长笛/木琴/风铃等 10 种音色，零 SD 卡即可畅玩",
             "audio/instruments/inst_02_piano.wav", 303},
            {SoundGuessCategory::Home, "sound_guess_home",
             "声音猜猜看 ④ 生活常见声（8 种居家声音题库）",
             "门铃/电话/水龙头/闹钟/敲门/雨声/烧水壶图卡 · 帮助低龄宝宝熟悉日常生活环境声",
             "audio/tones/game_prompt.wav", 404},
        };
        for (const auto& gc : kGuess) {
            SoundGuessSession sgs;
            SoundGuessOutput sgo{};
            const SoundPackReader* p = gc.cat == SoundGuessCategory::Music ? nullptr : &pack_reader;
            if (!sgs.Start(gc.cat, p, gc.seed, 1000, &sgo, 1)) return false;
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = sgs.View();
            const uint16_t gid = SoundGuessGameId(gc.cat);
            const std::string rule = SoundGuessPromptText(gc.cat);
            if (!AddScene(gc.id, "rhythm_and_sound", "tab2_games", gc.title_zh, gc.sub_zh,
                          "开局播报：「" + rule + "」→ 仔细听声音，上下拨轮选中对应图卡并短按确认",
                          m, gc.audio_rel, gid, rule, 1)) {
                return false;
            }
        }

        // Built-in song player playing screen
        {
            SongCatalog cat;
            for (size_t i = 0; i < BuiltinMelodyCount(); ++i) {
                (void)cat.OfferBuiltin(static_cast<uint8_t>(i), BuiltinMelodyAt(i).id);
            }
            SongPlayer sp;
            SongOutput so{};
            (void)sp.Open(1000, SongContext{}, cat, &so);
            (void)sp.Input(GameInput::Press, 1100);
            (void)sp.Loaded(1, 1200);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = SongGameView(sp.View(7500));
            if (!AddScene("sound_songs_player", "rhythm_and_sound", "tab2_games",
                          "内置儿歌与摇篮曲点播器（10 首公有领域旋律离线合成）",
                          "无需插卡内置 8 首经典童谣 + 2 首古典摇篮曲 · 播放时团团每 6 秒轻柔左右摇摆（达上限后静坐防闪屏）",
                          "列表态上下拨轮选歌短按播放 → 播放中短按返回曲目列表 → 长按退回主页",
                          m, "audio/songs/song_00_xiaoxingxing.wav")) return false;
        }
        return true;
    }

    bool ExportCareRitualAndShelfScenes() {
        // 1. Care menu
        {
            GameMenu care_menu;
            (void)care_menu.Start(1000, 1, ActivityGroup::Care);
            SceneModel m{};
            m.kind = SceneKind::Game;
            m.game = care_menu.View();
            if (!AddScene("care_menu", "care_and_ritual", "tab1_firmware",
                          "日常照顾菜单（喂食 / 洗澡 / 梳毛 / 挠痒 / 换装 / 习惯 / 刷牙 / 洗手）",
                          "首页点击饭碗图标进入 · 汇集全部 8 项温暖养育与生活自理陪伴入口",
                          "上下拨轮挑照顾卡片 → 短按开始互动 → 长按返回团团主页",
                          m, "audio/guide/guide_751.wav")) return false;
        }
        // 2. Seasonal feed menu (Dumpling + Mooncake/Zongzi first)
        {
            CareContext ctx{};
            ctx.temperament = Temperament::Gentle;
            ctx.day = 20000;
            ctx.season.dumpling = true;
            ctx.season.treat = Treat::Zongzi;
            ctx.worn = {1, 1, 0, 0, 0};
            CareSession cs;
            CareOutput co{};
            (void)cs.Start(CareKind::Feed, ctx, 1000, &co);
            SceneModel m{};
            m.kind = SceneKind::Care;
            m.care = cs.View();
            if (!AddScene("care_feed_seasonal", "care_and_ritual", "tab1_firmware",
                          "应季选菜喂食（热饺子与端午粽子排在菜单首位）",
                          "节令期间自动把应季美食排在最前 · 每种食物至少『好吃』绝无挑食差评，喂中心愿食物冒三颗大爱心",
                          "上下拨轮挑选今日美食 → 短按喂给团团吃",
                          m, "audio/guide/guide_750.wav")) return false;
        }
        // 3. Bath mud spots & 4. Bath rinse
        {
            CareContext ctx{};
            ctx.temperament = Temperament::Lively;
            ctx.day = 20012;
            ctx.dirty = 3;  // 5 mud spots!
            CareSession cs;
            CareOutput co{};
            (void)cs.Start(CareKind::Bath, ctx, 1000, &co);
            (void)cs.OnGesture(Gesture::GentleShake, 1500);
            SceneModel m{};
            m.kind = SceneKind::Care;
            m.care = cs.View();
            if (!AddScene("care_bath_mud", "care_and_ritual", "tab1_firmware",
                          "洗澡搓泡泡：团团坐进大浴盆（轻摇搓洗泥点）",
                          "团团乖乖坐进中央偏左泡沫猫爪大浴盆（配小黄鸭）· 每轻摇一次冒出晶莹泡泡擦净一处泥点",
                          "拿着团团轻轻摇晃搓满泡泡 → 准备进入翻转花洒冲水环节",
                          m, "audio/guide/guide_756.wav")) return false;

            // Advance to rinse phase (phase == 1)
            while (cs.Active() && cs.View().phase == 0) {
                (void)cs.OnGesture(Gesture::GentleShake, 2500);
            }
            SceneModel mr{};
            mr.kind = SceneKind::Care;
            mr.care = cs.View();
            if (!AddScene("care_bath_rinse", "care_and_ritual", "tab1_firmware",
                          "洗澡冲水阶段：花洒洒水哗啦冲走泡沫",
                          "泡泡搓满后头顶花洒喷洒水珠星芒（右上角角标同步变为翻转扣下 FlipFaceDown）",
                          "把团团翻转朝下再翻回正面，哗啦一声冲干净泡泡香喷喷",
                          mr, "audio/guide/guide_757.wav")) return false;
        }
        // 5. Brush knots
        {
            CareContext ctx{};
            ctx.temperament = Temperament::Gentle;
            ctx.day = 20015;
            CareSession cs;
            CareOutput co{};
            (void)cs.Start(CareKind::Brush, ctx, 1000, &co);
            (void)cs.Input(GameInput::Up, 1200);
            (void)cs.Input(GameInput::Down, 1400);
            SceneModel m{};
            m.kind = SceneKind::Care;
            m.care = cs.View();
            if (!AddScene("care_brush_knots", "care_and_ritual", "tab1_firmware",
                          "给团团梳毛：往复拨轮理顺小毛结",
                          "根据日期确定性生成 2~4 个蓬松小毛结 · 上下一来一回交替拨动梳顺毛发",
                          "像拿小梳子一样上下交替拨动拨轮，把小毛结全部梳得顺滑蓬松",
                          m, "audio/guide/guide_750.wav")) return false;
        }
        // 6. Tickle feather target
        {
            CareContext ctx{};
            ctx.temperament = Temperament::Curious;
            ctx.day = 20018;
            CareSession cs;
            CareOutput co{};
            (void)cs.Start(CareKind::Tickle, ctx, 1000, &co);
            SceneModel m{};
            m.kind = SceneKind::Care;
            m.care = cs.View();
            if (!AddScene("care_tickle_feather", "care_and_ritual", "tab1_firmware",
                          "挠痒痒逗团团笑：拨轮移羽毛找怕痒处",
                          "头顶/肚皮/脚丫三处轮换发痒提示 · 每个性格有专属最怕痒部位，挠中哈哈大笑",
                          "先上下拨动拨轮把小羽毛移到发痒标记处 → 再轻轻摇一摇逗笑团团",
                          m, "audio/guide/guide_750.wav")) return false;
        }
        // 7. Dress wardrobe
        {
            CareContext ctx{};
            ctx.stickers = kAllStickers;
            ctx.worn = {2, 1, 1, 2, 1};
            CareSession cs;
            CareOutput co{};
            (void)cs.Start(CareKind::Dress, ctx, 1000, &co);
            (void)cs.Input(GameInput::Down, 1100);
            SceneModel m{};
            m.kind = SceneKind::Care;
            m.care = cs.View();
            if (!AddScene("care_dress_wardrobe", "care_and_ritual", "tab1_firmware",
                          "团团小衣柜：里程碑贴纸解锁穿戴与房间布置",
                          "无内购无金币：每件小帽、围巾、眼镜、小窝床与台灯均由真实陪伴贴纸一对一自然解锁",
                          "上下拨轮试穿预览不同服饰与家居 → 短按穿戴或取下 → 长按保存回家",
                          m, "audio/guide/guide_750.wav")) return false;
        }
        // 8. Bedtime tidy-up toys
        {
            CareContext ctx{};
            ctx.day = 20020;
            ctx.toy_art = GameToyArt(60);  // Today's game prop!
            CareSession cs;
            CareOutput co{};
            (void)cs.Start(CareKind::Tidy, ctx, 1000, &co);
            (void)cs.Input(GameInput::Press, 1200);
            SceneModel m{};
            m.kind = SceneKind::Care;
            m.care = cs.View();
            if (!AddScene("care_tidy_toys", "care_and_ritual", "tab1_firmware",
                          "睡前仪式第 1 步：收玩具进收纳箱（联动今日游戏道具）",
                          "第三件玩具自动变成小朋友今天刚玩过的游戏专属小道具，培养睡前自己收玩具好习惯",
                          "每短按一下拨轮中心收好一件玩具（共 3 件），收齐后翻开今日睡前日记",
                          m, "audio/guide/guide_754.wav")) return false;
        }
        // 9. Diary page 1 & 10. Sunday Diary page 2 (7x4 weekly review grid!)
        {
            CareContext ctx{};
            ctx.temperament = Temperament::Gentle;
            ctx.day = 20021;
            ctx.lullaby = true;
            ctx.bedtime_book = true;
            ctx.diary.day = 20021;
            ctx.diary.last_food = static_cast<uint8_t>(Food::Dumpling);
            ctx.diary.books = 2;
            ctx.diary.games = 3;
            ctx.diary.last_game = 60;
            ctx.diary.cares = 4;
            ctx.diary.habit = Habit::BrushTeeth;
            ctx.diary.habit_done = true;
            ctx.diary.grew = 2;
            ctx.week.enabled = true;
            ctx.week.sunday = 20021;
            ctx.week.days = {0x0F, 0x07, 0x0F, 0x0B, 0x0E, 0x0F, 0x0F};
            ctx.week.eat_days = 7;
            ctx.week.care_days = 6;
            ctx.week.play_days = 6;
            ctx.week.habit_days = 5;

            CareSession cs;
            CareOutput co{};
            (void)cs.Start(CareKind::Diary, ctx, 1000, &co);
            SceneModel mp1{};
            mp1.kind = SceneKind::Care;
            mp1.care = cs.View();
            if (!AddScene("care_diary_page1", "care_and_ritual", "tab1_firmware",
                          "睡前日记第 1 页：今日陪伴温馨小结",
                          "图文记录今天吃过的美食、读过的绘本、玩过的游戏、照顾次数与好习惯小勾（日记页角标自动移至左上安全袋 (54,82)）",
                          "听团团轻声回顾今天的一天 → 周日晚间短按或下拨翻到第 2 页『本周回顾』",
                          mp1, "audio/guide/guide_754.wav")) return false;

            (void)cs.Input(GameInput::Down, 1500);  // Flip to Sunday page 2!
            SceneModel mp2{};
            mp2.kind = SceneKind::Care;
            mp2.care = cs.View();
            if (!AddScene("care_diary_sunday_7x4", "care_and_ritual", "tab1_firmware",
                          "周日睡前日记第 2 页：7×4 一周陪伴回顾矩阵",
                          "周一至周日 7 列 × 吃饭/照顾/游戏/好习惯 4 行共 28 格点亮回顾 · 只夸奖点亮的日子，缺勤日绝不批评扣分",
                          "上拨可回看第 1 页今日日记 → 短按进入下一步『3 卡睡前仪式选择』",
                          mp2, "audio/tones/game_right.wav")) return false;
        }
        // 11-15. All 5 pages of the 25-sticker album (kAllStickers lit!)
        {
            CareContext ctx{};
            ctx.stickers = kAllStickers;  // All 25 stickers earned & illuminated!
            CareSession cs;
            CareOutput co{};
            (void)cs.Start(CareKind::Album, ctx, 1000, &co);
            const char* kAlbumSub[5] = {
                "第 1~6 枚里程碑贴纸：第一本书 / 五本书 / 十本书 / 第一个游戏 / 十次游戏 / 第一次喜欢",
                "第 7~12 枚里程碑贴纸：相伴七天 / 第一次喂食 / 十次喂食 / 第一次洗澡 / 第一次梳毛 / 第一次挠痒",
                "第 13~18 枚里程碑贴纸：第一次哄睡 / 习惯三天 / 习惯七天 / 习惯十四天 / 生日快乐 / 节日相伴",
                "第 19~24 枚 V9 新增贴纸：照顾之星 / 第一次刷牙 / 刷牙七天 / 十星小达人 / 全星分类 / 系列读完",
                "第 25 枚终极荣誉旗帜贴纸 + 5 格精致圆角虚线收藏卡槽与星花装饰（固定 3×2 收集册构图）",
            };
            for (uint8_t p = 0; p < kAlbumPages; ++p) {
                SceneModel m{};
                m.kind = SceneKind::Care;
                m.care = cs.View();
                const std::string id = "care_album_page" + std::to_string(p + 1);
                const std::string title = "贴纸相册第 " + std::to_string(p + 1) + "/" +
                                          std::to_string(kAlbumPages) + " 页（全亮展示 25 枚成长贴纸）";
                if (!AddScene(id, "care_and_ritual", "tab1_firmware", title, kAlbumSub[p],
                              "上下拨动拨轮在 5 页贴纸相册间翻页 → 短按或长按返回",
                              m, "audio/guide/guide_751.wav")) {
                    return false;
                }
                if (p + 1 < kAlbumPages) (void)cs.Input(GameInput::Down, 1200u + p * 100u);
            }
        }
        // 16. 3-card bedtime ritual (Lullaby / Bedtime Story / Direct Sleep)
        {
            CareContext ctx{};
            ctx.lullaby = true;
            ctx.bedtime_book = true;
            CareSession cs;
            CareOutput co{};
            (void)cs.Start(CareKind::Bedsong, ctx, 1000, &co);
            (void)cs.Input(GameInput::Down, 1200);  // Highlight middle card: bedtime book
            SceneModel m{};
            m.kind = SceneKind::Care;
            m.care = cs.View();
            if (!AddScene("care_bedtime_3cards", "care_and_ritual", "tab1_firmware",
                          "睡前仪式 3 卡选择：听摇篮曲 / 读睡前绘本 / 直接哄睡",
                          "V9 完整睡前闭环 · 左卡音符播内置摇篮曲、中卡书本打开无提问短篇晚安书、右卡月亮直接安静入睡",
                          "上下拨轮挑选今晚的入睡方式 → 短按开始（摇篮曲或睡前故事结束后自动柔和关机入睡）",
                          m, "audio/songs/song_04_lullaby_bolamusi.wav")) return false;
        }
        // 17. Toothbrush running hourglass & 18. Handwash praise
        {
            RoutineTimer brush;
            RoutineOutput ro{};
            (void)brush.Open(RoutineKind::Brush, 1000, false, &ro, true);
            (void)brush.Input(GameInput::Press, 1500);
            (void)brush.Tick(1500 + 48000);  // 4 steps into 2-minute brushing
            SceneModel mb{};
            mb.kind = SceneKind::Game;
            mb.game = RoutineGameView(brush.View(1500 + 48000));
            if (!AddScene("routine_toothbrush_running", "care_and_ritual", "tab1_firmware",
                          "刷牙 2 分钟陪伴沙漏（低频流沙动画进行中）",
                          "每 12 秒局刷一格流沙（全程仅 10 帧绝不闪屏），中途温馨提醒『刷刷里面哦』，完成后自动关联今日刷牙好习惯打卡",
                          "跟着团团沙漏认真刷满 2 分钟；中途长按可安静退出且不作任何批评",
                          mb, "audio/tones/game_prompt.wav")) return false;

            RoutineTimer wash;
            (void)wash.Open(RoutineKind::Wash, 1000, false, &ro, true);
            (void)wash.Input(GameInput::Press, 1200);
            (void)wash.Tick(1200 + RoutineTimer::kWashMs + 100);  // Completed -> Praise!
            SceneModel mw{};
            mw.kind = SceneKind::Game;
            mw.game = RoutineGameView(wash.View(1200 + RoutineTimer::kWashMs + 100));
            if (!AddScene("routine_handwash_praise", "care_and_ritual", "tab1_firmware",
                          "洗手 20 秒沙漏完成夸奖（搓搓小手洗干净）",
                          "七步洗手法 20 秒流沙落尽 → 团团开心鼓掌夸奖，若家长预设『饭前洗手』习惯可一键打勾",
                          "夸奖画面下短按确认好习惯打卡，或等待 5 秒自动返回主页",
                          mw, "audio/tones/game_right.wav")) return false;
        }
        // 19-20. Bookshelf (daytime & evening bedtime shelf with real downsampled 1-bit thumbnails!)
        {
            std::array<std::array<uint8_t, ShelfView::kThumbBytes>, 3> thumbs{};
            bool loaded_from_kpb = false;
            if (!books_dir_.empty() && fs::exists(books_dir_)) {
                size_t ti = 0;
                for (const auto& entry : fs::directory_iterator(books_dir_)) {
                    if (ti >= 3 || entry.path().extension() != ".kpb") continue;
                    char bid[kShelfIdBytes]{};
                    const std::string fname = entry.path().filename().string();
                    if (!ShelfBookId(fname.c_str(), bid)) continue;
                    StoryPackFilePort port;
                    StoryPackReader reader;
                    MonoFrame page1;
                    if (port.OpenBook(books_dir_.string().c_str(), bid) &&
                        reader.Open(port) && reader.ReadFrame(1, page1)) {
                        DownsampleThumb(page1.Data().data(), thumbs[ti].data());
                        ++ti;
                    }
                }
                loaded_from_kpb = (ti == 3);
            }
            if (!loaded_from_kpb) {
                // Render 3 clean, rail-free hardcover story cover scenes ("团团挥手太阳",
                // "团团围巾夜灯", "星空弯月酣睡") and downsample via real DownsampleThumb!
                auto scrub_ui_and_draw_cover_ground = [](MonoFrame& f, bool garden_flowers) {
                    // Remove Home 5-slot navigation rail (y >= 376) and top-right UI hint badge.
                    for (int y = 376; y < MonoFrame::kHeight; ++y) {
                        f.PaintSpan(0, MonoFrame::kWidth - 1, y, 0xFF, false);
                    }
                    for (int y = 42; y <= 130; ++y) {
                        f.PaintSpan(714, MonoFrame::kWidth - 1, y, 0xFF, false);
                    }
                    // Bold storybook horizon line (8 px thick -> 2 crisp rows in 200x120 thumb).
                    for (int y = 412; y < 420; ++y) {
                        f.PaintSpan(56, 744, y, 0xFF, true);
                    }
                    auto fill_disc = [&](int cx, int cy, int r, bool black) {
                        for (int dy = -r; dy <= r; ++dy) {
                            for (int dx = -r; dx <= r; ++dx) {
                                if (dx * dx + dy * dy <= r * r) f.SetPixel(cx + dx, cy + dy, black);
                            }
                        }
                    };
                    if (garden_flowers) {
                        // Garden blossoms & grass tufts along the meadow path.
                        for (int fx : {136, 232, 584, 676}) {
                            for (int y = 382; y < 412; ++y) f.PaintSpan(fx - 3, fx + 3, y, 0xFF, true);
                            for (int k = 0; k < 5; ++k) {
                                const double a = (-90 + 72 * k) * 3.14159265358979323846 / 180.0;
                                fill_disc(fx + static_cast<int>(std::lround(14.0 * std::cos(a))),
                                          374 + static_cast<int>(std::lround(14.0 * std::sin(a))),
                                          10, true);
                            }
                            fill_disc(fx, 374, 7, false);
                        }
                    } else {
                        // Twinkling evening stars + cozy woven rug band at bottom.
                        const int stars[][2] = {{148, 92}, {256, 76}, {588, 96}};
                        for (const auto& st : stars) {
                            for (int d = -18; d <= 18; ++d) {
                                f.PaintSpan(st[0] - 3, st[0] + 3, st[1] + d, 0xFF, true);
                                f.PaintSpan(st[0] + d, st[0] + d, st[1] - 3, 0xFF, true);
                                f.PaintSpan(st[0] - 18, st[0] + 18, st[1], 0xFF, true);
                            }
                            fill_disc(st[0], st[1], 7, true);
                        }
                        for (int y = 424; y < 448; ++y) {
                            f.PaintSpan(140, 660, y, (y % 4 < 2) ? 0xAA : 0x55, true);
                        }
                    }
                };
                SceneModel c0{}, c1{}, c2{};
                c0.kind = SceneKind::Home;
                c0.emotion = Emotion::Happy;
                c0.pose = ScenePose::Morning;
                c0.look.stage = 2;
                c1.kind = SceneKind::Home;
                c1.emotion = Emotion::Happy;
                c1.pose = ScenePose::Hearts2;
                c1.look.stage = 2;
                c1.look.worn = {2, 1, 0, 0, 1};
                c2.kind = SceneKind::Sleep;
                MonoFrame f0, f1, f2;
                SceneComposer::Render(c0, f0);
                SceneComposer::Render(c1, f1);
                SceneComposer::Render(c2, f2);
                scrub_ui_and_draw_cover_ground(f0, /*garden_flowers=*/true);
                scrub_ui_and_draw_cover_ground(f1, /*garden_flowers=*/false);
                DownsampleThumb(f0.Data().data(), thumbs[0].data());
                DownsampleThumb(f1.Data().data(), thumbs[1].data());
                DownsampleThumb(f2.Data().data(), thumbs[2].data());
            }

            BookShelf shelf;
            ShelfBook b1{}, b2{}, b3{}, b4{};
            std::snprintf(b1.id, sizeof(b1.id), "tuantuan_road");
            b1.entry.content_id = 301;
            b1.entry.series_id = 1;
            b1.entry.series_index = 1;
            b1.series_count = 3;
            b1.thumb = thumbs[0].data();

            std::snprintf(b2.id, sizeof(b2.id), "tuantuan_stars");
            b2.entry.content_id = 302;
            b2.entry.series_id = 1;
            b2.entry.series_index = 2;
            b2.series_count = 3;
            b2.thumb = thumbs[1].data();

            std::snprintf(b3.id, sizeof(b3.id), "tuantuan_sleep");
            b3.entry.content_id = 303;
            b3.entry.series_id = 1;
            b3.entry.series_index = 3;
            b3.series_count = 3;
            b3.thumb = thumbs[2].data();

            std::snprintf(b4.id, sizeof(b4.id), "rainy_post");
            b4.entry.content_id = 304;
            b4.entry.series_id = 0;
            b4.entry.series_index = 0;
            b4.series_count = 0;

            (void)shelf.Add(b1);
            (void)shelf.Add(b2);
            (void)shelf.Add(b3);
            (void)shelf.Add(b4);
            shelf.Sort();
            shelf.Enter("tuantuan_stars");

            const uint16_t recent[1] = {301};
            const SceneModel day_shelf = ShelfScene(shelf.View(recent, 1, /*bedtime=*/false));
            if (!AddScene("bookshelf_daytime", "care_and_ritual", "tab1_firmware",
                          "绘本书架（封面 1-bit 缩略图 + 系列进度圆点 + 已读标记）",
                          "每行展示 3 本绘本真实首页 200×120 缩略图 · 底部圆点指示系列分册序号，已读绘本带阅读标记",
                          "上下拨动拨轮挑绘本封面 → 短按翻开阅读并同步朗读 → 长按返回团团主页",
                          day_shelf, "audio/guide/guide_751.wav")) return false;

            const SceneModel night_shelf = ShelfScene(shelf.View(recent, 1, /*bedtime=*/true));
            if (!AddScene("bookshelf_bedtime", "care_and_ritual", "tab1_firmware",
                          "晚间睡前绘本书架（弯月夜读标志 · 无提问安静伴读）",
                          "傍晚/睡前时段顶部自动亮起弯月图标，打开任意绘本自动跳过理解题与互动摇晃，读完轻声道晚安",
                          "挑一本温暖短绘本短按翻开，伴随轻柔音量听故事入眠",
                          night_shelf, "audio/songs/song_09_lullaby_shubote.wav")) return false;

            SceneModel resume_shelf = day_shelf;
#ifdef KID_APP_HAS_SHELF_RESUME_PAGE
            resume_shelf.shelf.cards[1].resume_page = 8;
            resume_shelf.shelf.cards[2].resume_page = 5;
#endif
            MonoFrame resume_frame;
            RenderShelfBookmarkPreview(resume_shelf, {0, 8, 5}, resume_frame);
            if (!AddScene("bookshelf_bookmark_resume", "care_and_ritual", "tab1_firmware",
                          "绘本书架断点续读：左上角燕尾『续读』书签丝带",
                          "当绘本读到中途退出时自动记录页码书签，书架封面左上角悬挂醒目燕尾『续读』丝带，短按一键接着上次页码继续听读",
                          "选中带『续读』燕尾书签丝带的绘本 → 短按直接翻到上次未读完的一页继续阅读（读完末页自动归零并点亮右上已读勾）",
                          resume_shelf, "audio/guide/guide_751.wav", 0, "", 0, &resume_frame)) {
                return false;
            }
        }
        return true;
    }

    bool ExportParentMenuScenes() {
        ParentSettings ps{};
        ps.schedule.nap_enabled = true;
        ps.volume_cap_pct = 70;
        ps.quiet_volume_pct = 30;
        ps.motion_enabled = true;

        ParentCare pc{};
        pc.habit = static_cast<uint8_t>(Habit::BrushTeeth);
        pc.birth_month = 6;
        pc.birth_day = 1;
        pc.age_band = static_cast<uint8_t>(ChildAgeBand::Age4);
        pc.mic_enabled = true;

        ParentOverview ov{};
        ov.week_masks = {0x0F, 0x07, 0x0F, 0x0D, 0x0F, 0x0B, 0x0F};
        ov.books = 18;
        ov.games = 42;
        ov.cares = 65;
        ov.total_stars = 36;
        ov.growth_stage = 2;

        // Page 1: Schedule & Volume (rows 0..8)
        {
            ParentMenu pm;
            pm.Open(ps, 1000, pc, ov);
            (void)pm.OnInput(InputKind::DialDown, 1100);  // Evening
            (void)pm.OnInput(InputKind::DialDown, 1200);  // QuietStart
            (void)pm.OnInput(InputKind::DialDown, 1300);  // QuietEnd
            (void)pm.OnInput(InputKind::DialDown, 1400);  // Nap
            (void)pm.OnInput(InputKind::DialDown, 1500);  // Volume highlighted
            SceneModel m{};
            m.kind = SceneKind::Parent;
            m.parent = pm.View();
            if (!AddScene("parent_page1_schedule_vol", "parent_menu", "tab1_firmware",
                          "家长菜单第 1/3 页：作息时间、音量上限、体感开关与配网",
                          "同时按住侧边 BOOT + 拨轮中心 5 秒进入防儿童误触家长菜单 · 每次调节均实时校验作息合法性",
                          "上下拨动选设置项 → 短按进入编辑/切换开关 → 再短按保存落盘 → 长按 1 秒（或 30 秒无操作）退出",
                          m, "audio/tones/game_prompt.wav")) return false;
        }
        // Page 2a: Habit / Birthday / AgeBand P1 (editing ChildAgeBand!)
        {
            ParentMenu pm;
            pm.Open(ps, 1000, pc, ov);
            for (int i = 0; i < static_cast<int>(ParentItem::AgeBand); ++i) {
                (void)pm.OnInput(InputKind::DialDown, 1100u + static_cast<uint32_t>(i * 50));
            }
            (void)pm.OnInput(InputKind::DialPress, 2000);  // Editing AgeBand!
            SceneModel m{};
            m.kind = SceneKind::Parent;
            m.parent = pm.View();
            if (!AddScene("parent_page2_age_band_edit", "parent_menu", "tab1_firmware",
                          "家长菜单第 2/3 页（P1 年龄段编辑态）：好习惯 / 生日 / 年龄段 / 麦克风",
                          "支持设置未设/3岁/4岁/5岁/6+年龄段（智能影响『今日推荐』适龄游戏权重）及每日好习惯预设、宝宝生日",
                          "选中『年龄段』短按进入编辑态 → 上下拨轮切换 3/4/5/6+ 岁 → 短按原子写入 CareStore v5 账本",
                          m, "audio/tones/game_prompt.wav")) return false;
        }
        // Page 2b: MicActivity switch P2 highlighted (toggled off preview)
        {
            ParentCare pc_mic_off = pc;
            pc_mic_off.mic_enabled = false;
            ParentMenu pm;
            pm.Open(ps, 1000, pc_mic_off, ov);
            for (int i = 0; i < static_cast<int>(ParentItem::MicActivity); ++i) {
                (void)pm.OnInput(InputKind::DialDown, 1100u + static_cast<uint32_t>(i * 50));
            }
            SceneModel m{};
            m.kind = SceneKind::Parent;
            m.parent = pm.View();
            if (!AddScene("parent_page2_mic_toggle", "parent_menu", "tab1_firmware",
                          "家长菜单第 2/3 页（P2 麦克风互动开关）：一键管控本地声控活动",
                          "独立控制吹蜡烛、拍手跟节奏与小鹦鹉学舌开关；关闭后『今日推荐』自动过滤麦克风类游戏",
                          "选中麦克风互动行 → 短按一键切换开启/关闭并持久化保存",
                          m, "audio/tones/game_prompt.wav")) return false;
        }
        // Page 2c: Family Save Slot (1..3) + SD Card Backup / Restore (.ksav)
        {
            ParentMenu pm;
            pm.Open(ps, 1000, pc, ov);
            for (int i = 0; i < static_cast<int>(ParentItem::MicActivity); ++i) {
                (void)pm.OnInput(InputKind::DialDown, 1100u + static_cast<uint32_t>(i * 50));
            }
            SceneModel m{};
            m.kind = SceneKind::Parent;
            m.parent = pm.View();
            MonoFrame save_frame;
            RenderParentArchivePage2Preview(m, /*save_slot=*/2, /*save_status=*/1,
                                            /*active_row=*/14, /*editing=*/false, save_frame);
            if (!AddScene("parent_page2_save_archive", "parent_menu", "tab1_firmware",
                          "家长菜单第 2/3 页（记忆与存档管理）：3 档家庭槽位 + SD 卡备份恢复",
                          "支持大宝/二宝/访客 3 个独立家庭存档槽（Slot 1/2/3）一键切换，以及将当前存档导出备份至 SD 卡 .ksav（CRC32 完整性校验）或从卡恢复",
                          "选中『存档槽位』短按切换 1/2/3 号家庭存档 → 选中『备份到卡』或『从卡恢复』短按执行掉电安全备份与导入",
                          m, "audio/tones/game_right.wav", 0, "", 0, &save_frame)) {
                return false;
            }
        }
        // Page 3: Read-only Weekly Overview P3
        {
            ParentMenu pm;
            pm.Open(ps, 1000, pc, ov);
            for (int i = 0; i < static_cast<int>(kParentOverviewCursor); ++i) {
                (void)pm.OnInput(InputKind::DialDown, 1100u + static_cast<uint32_t>(i * 50));
            }
            SceneModel m{};
            m.kind = SceneKind::Parent;
            m.parent = pm.View();
            if (!AddScene("parent_page3_weekly_overview", "parent_menu", "tab1_firmware",
                          "家长菜单第 3/3 页（P3 本周只读概览）：无网离线一屏掌握成长",
                          "无需手机配网即可在机身查看近 7 天吃饭/照顾/游戏/习惯矩阵 + 累计读本(18)、游戏(42)、照顾(65)、总星数(36)与成长阶段",
                          "在第 2 页继续下拨即可进入第 3 页只读周报 → 上拨返回设置，长按退出回团团主页",
                          m, "audio/tones/game_right.wav")) return false;
        }
        return true;
    }

    bool WriteRawManifest() const {
        const fs::path manifest_path = out_dir_ / "manifest_raw.json";
        std::ofstream out(manifest_path, std::ios::binary);
        if (!out) return false;

        out << "{\n";
        out << "  \"schema\": \"xiaozhi-pet-v10-firmware-preview/1\",\n";
        out << "  \"generator\": \"tools/export_v10_preview_assets.cc\",\n";
        out << "  \"resolution\": {\"width\": " << MonoFrame::kWidth
            << ", \"height\": " << MonoFrame::kHeight << "},\n";
        out << "  \"scenes\": [\n";
        for (size_t i = 0; i < scenes_.size(); ++i) {
            const SceneRecord& s = scenes_[i];
            out << "    {\n";
            out << "      \"id\": \"" << JsonEscape(s.id) << "\",\n";
            out << "      \"category\": \"" << JsonEscape(s.category) << "\",\n";
            out << "      \"tab_group\": \"" << JsonEscape(s.tab_group) << "\",\n";
            out << "      \"title_zh\": \"" << JsonEscape(s.title_zh) << "\",\n";
            out << "      \"subtitle_zh\": \"" << JsonEscape(s.subtitle_zh) << "\",\n";
            out << "      \"guide_tip_zh\": \"" << JsonEscape(s.guide_tip_zh) << "\",\n";
            out << "      \"pbm\": \"" << JsonEscape(s.pbm_rel) << "\",\n";
            out << "      \"image\": \"" << JsonEscape(s.image_rel) << "\",\n";
            out << "      \"audio\": \"" << JsonEscape(s.audio_rel) << "\",\n";
            out << "      \"action_hint\": \"" << JsonEscape(s.action_hint) << "\",\n";
            out << "      \"action_hint_id\": " << s.action_hint_id << ",\n";
            out << "      \"guide_emphasis\": " << (s.guide_emphasis ? "true" : "false") << ",\n";
            out << "      \"black_pixels\": " << s.black_pixels << ",\n";
            out << "      \"game_id\": " << s.game_id << ",\n";
            out << "      \"rule_kps_id\": " << s.rule_kps_id << ",\n";
            out << "      \"spoken_rule_zh\": \"" << JsonEscape(s.spoken_rule_zh) << "\",\n";
            out << "      \"stars\": " << static_cast<unsigned>(s.stars) << "\n";
            out << "    }" << (i + 1 < scenes_.size() ? "," : "") << "\n";
        }
        out << "  ],\n";
        out << "  \"audios\": [\n";
        for (size_t i = 0; i < audios_.size(); ++i) {
            const AudioRecord& a = audios_[i];
            out << "    {\n";
            out << "      \"id\": \"" << JsonEscape(a.id) << "\",\n";
            out << "      \"category\": \"" << JsonEscape(a.category) << "\",\n";
            out << "      \"synth_engine\": \"" << JsonEscape(a.synth_engine) << "\",\n";
            out << "      \"title_zh\": \"" << JsonEscape(a.title_zh) << "\",\n";
            out << "      \"subtitle_zh\": \"" << JsonEscape(a.subtitle_zh) << "\",\n";
            out << "      \"guide_tip_zh\": \"" << JsonEscape(a.guide_tip_zh) << "\",\n";
            out << "      \"image\": \"" << JsonEscape(a.image_rel) << "\",\n";
            out << "      \"audio\": \"" << JsonEscape(a.audio_rel) << "\",\n";
            out << "      \"sample_rate_hz\": " << a.sample_rate_hz << ",\n";
            out << "      \"duration_ms\": " << a.duration_ms << ",\n";
            out << "      \"samples\": " << a.samples << "\n";
            out << "    }" << (i + 1 < audios_.size() ? "," : "") << "\n";
        }
        out << "  ]\n";
        out << "}\n";
        if (!out) return false;
        std::cout << "Exported " << scenes_.size() << " scenes (PBM) and "
                  << audios_.size() << " synth WAV clips to " << out_dir_.string() << "\n";
        return true;
    }

    fs::path out_dir_;
    fs::path books_dir_;
    fs::path english_dir_;
    std::vector<SceneRecord> scenes_;
    std::vector<AudioRecord> audios_;
};

}  // namespace

int main(int argc, char** argv) {
    fs::path out_dir;
    fs::path books_dir;
    fs::path english_dir;
    for (int i = 1; i < argc; ++i) {
        const std::string arg = argv[i];
        if (arg == "--output" && i + 1 < argc) {
            out_dir = argv[++i];
        } else if (arg == "--books-dir" && i + 1 < argc) {
            books_dir = argv[++i];
        } else if (arg == "--english-dir" && i + 1 < argc) {
            english_dir = argv[++i];
        } else if (out_dir.empty() && arg[0] != '-') {
            out_dir = arg;
        } else {
            std::cerr << "Usage: export_v10_preview_assets [--output <dir>] [--books-dir <dir>] [--english-dir <dir>]\n";
            return 2;
        }
    }
    if (out_dir.empty()) {
        std::cerr << "Usage: export_v10_preview_assets --output <dir> [--books-dir <dir>] [--english-dir <dir>]\n";
        return 2;
    }
    Exporter exporter(out_dir, books_dir, english_dir);
    if (!exporter.Run()) {
        std::cerr << "ERROR: export_v10_preview_assets failed\n";
        return 1;
    }
    return 0;
}
