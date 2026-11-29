#pragma once

#include "kid_app/activity_list.h"
#include "kid_app/mini_game.h"
#include "kid_app/sound_pack_reader.h"

#include <array>
#include <cstddef>
#include <cstdint>

namespace kid_app {

// V9-3C Sound Guess ("声音猜猜看", docs/V9_MENU_DEEPENING_PROPOSAL.md §2.2 G3).
//
// Four themed cards in the Sound play category (GameChoice 51..54, growth
// memory ids 40..43):
//  - Animals  (51, id 40, /sounds/guess_animals.kps)
//  - Vehicles (52, id 41, /sounds/guess_vehicles.kps)
//  - Music    (53, id 42, /sounds/guess_music.kps + built-in instrument synth)
//  - Home     (54, id 43, /sounds/guess_daily.kps)
//
// Asset compliance:
//  - Animals, Vehicles and Home require real recordings in their KPS1 pack;
//    without at least 3 clips in the pack the session refuses to start with
//    SoundGuessRefusal::NoContent (never faking animal/vehicle/daily sounds
//    with beeps).
//  - Music prefers clips from guess_music.kps when present, and falls back to
//    deterministic procedural instrument synthesis (drum, piano, violin,
//    guitar, trumpet, bell, flute, xylophone, triangle, wind chime) so the
//    instrument card works offline with no TF card at all.
enum class SoundGuessCategory : uint8_t {
    Animals = 0,
    Vehicles = 1,
    Music = 2,
    Home = 3,
};
constexpr size_t kSoundGuessCategoryCount = 4;

constexpr uint16_t kSoundAnimalsGameId = 40;
constexpr uint16_t kSoundVehiclesGameId = 41;
constexpr uint16_t kSoundMusicGameId = 42;
constexpr uint16_t kSoundHomeGameId = 43;

constexpr uint16_t SoundGuessGameId(SoundGuessCategory category) {
    return static_cast<uint16_t>(kSoundAnimalsGameId + static_cast<uint8_t>(category));
}

const char* SoundGuessCategoryName(SoundGuessCategory category);
const char* SoundGuessPackName(SoundGuessCategory category);
const char* SoundGuessPromptText(SoundGuessCategory category);
uint8_t SoundGuessMinAge(SoundGuessCategory category);

struct SoundGuessItem {
    uint16_t clip_id;   // 1-based id in /sounds/<pack>.kps (tools/sound_extras.py)
    uint16_t art;       // GameArt or PlayArt (514..544)
    const char* name;   // stable stem matching tools/sound_extras.py
};

const SoundGuessItem* SoundGuessItems(SoundGuessCategory category, size_t* count);
size_t TotalSoundGuessQuestionCount();  // >= 32 distinct sound items across 4 themes

// Bitmask of items playable right now (bit i = item i of SoundGuessItems).
// Music always returns all items enabled thanks to InstrumentSynth; the other
// three categories set bits only for clips verified in `pack`.
uint16_t SoundGuessAvailableMask(SoundGuessCategory category, const SoundPackReader* pack);
bool SoundGuessPlayable(SoundGuessCategory category, const SoundPackReader* pack);

// Procedural 24 kHz mono PCM16 synthesiser for the 10 musical instruments of
// SoundGuessCategory::Music (clip_id 1..10). Stateless per-sample rendering:
// deterministic and independent of the chunk size.
class InstrumentSynth {
public:
    static size_t TotalSamples(uint16_t instrument_clip_id);
    static size_t Render(uint16_t instrument_clip_id, size_t offset, int16_t* out, size_t max,
                         uint8_t volume_pct = 100);
};

// Unified audio handle for one SoundGuess item: reads from the KPS1 pack when
// present, or synthesises the instrument for SoundGuessCategory::Music.
class SoundGuessClip {
public:
    enum class Source : uint8_t { None = 0, Pack = 1, Synth = 2 };

    Source source = Source::None;
    size_t samples = 0;
    size_t Copy(size_t offset, int16_t* out, size_t max);

private:
    friend bool LoadSoundGuessClip(SoundGuessCategory category, uint16_t clip_id,
                                   SoundPackReader* pack, SoundGuessClip* out);
    uint16_t clip_id_ = 0;
    SoundPackReader* pack_ = nullptr;
    SoundClipInfo info_{};
};

bool LoadSoundGuessClip(SoundGuessCategory category, uint16_t clip_id, SoundPackReader* pack,
                        SoundGuessClip* out);
const char* SoundGuessClipSourceName(SoundGuessClip::Source source);

enum class SoundGuessRefusal : uint8_t { None = 0, NoContent = 1, InvalidArgs = 2 };

struct SoundGuessOutput {
    bool redraw = false;
    uint16_t clip = 0;            // spoken rule, card tone, right/try_again/reveal/bye
    uint16_t play_sound = 0;      // 1-based SoundGuessItem::clip_id to play (0 = none)
    bool sound_after_clip = false;// wait for `clip` to finish before playing `play_sound`
    bool stop_sound = false;      // cancel any in-flight mystery sound
    bool right = false;           // correct dial press
    bool finished = false;        // session ended
    SoundGuessRefusal refusal = SoundGuessRefusal::None;
};

class SoundGuessSession {
public:
    static constexpr uint8_t kDefaultRounds = GameSession::kDefaultRounds;
    static constexpr uint8_t kMaxRounds = GameSession::kMaxRounds;
    static constexpr size_t kMaxItems = 12;
    static constexpr uint8_t kMaxTries = GameSession::kMaxTries;
    static constexpr uint32_t kRightMs = GameSession::kRightMs;
    static constexpr uint32_t kRevealMs = GameSession::kRevealMs;
    static constexpr uint32_t kRepeatPromptMs = GameSession::kRepeatPromptMs;
    static constexpr uint32_t kIdleExitMs = GameSession::kIdleExitMs;

    // `pack` may be nullptr (Music plays its built-in synthesised instruments;
    // Animals / Vehicles / Home refuse with SoundGuessRefusal::NoContent).
    bool Start(SoundGuessCategory category, const SoundPackReader* pack, uint32_t seed,
               uint32_t now_ms, SoundGuessOutput* out, uint8_t stars = 0);
    SoundGuessOutput Input(GameInput input, uint32_t now_ms);
    SoundGuessOutput Tick(uint32_t now_ms);
    void Interrupt();

    bool Active() const { return phase_ != Phase::Idle && phase_ != Phase::Done; }
    SoundGuessCategory Category() const { return category_; }
    GameView View() const;
    uint16_t CurrentSoundClipId() const { return current_clip_id_; }
    uint8_t CorrectOption() const { return correct_; }
    const std::array<uint16_t, 3>& OptionArt() const { return option_art_; }
    const GameResult& Result() const { return result_; }

private:
    enum class Phase : uint8_t { Idle, Asking, Right, Reveal, Done };
    static bool Reached(uint32_t now_ms, uint32_t at_ms) {
        return static_cast<int32_t>(now_ms - at_ms) >= 0;
    }
    uint32_t NextRng();
    void BeginRound(uint32_t now_ms, bool first_round, SoundGuessOutput* out);
    void Finish(GameEnd end, SoundGuessOutput* out);

    SoundGuessCategory category_ = SoundGuessCategory::Animals;
    uint16_t available_mask_ = 0;
    std::array<uint8_t, kMaxRounds> targets_{};  // item indices in SoundGuessItems
    std::array<uint16_t, 3> option_art_{};
    uint16_t current_clip_id_ = 0;
    uint8_t correct_ = 0;
    GameResult result_{};
    Phase phase_ = Phase::Idle;
    GameFeedback feedback_ = GameFeedback::None;
    IconChoice choice_{};
    uint8_t tries_ = 0;
    bool repeated_ = false;
    uint32_t rng_ = 1;
    uint32_t phase_until_ms_ = 0;
    uint32_t last_input_ms_ = 0;
};

}  // namespace kid_app
