#pragma once

#include "kid_app/personality.h"
#include "kid_app/sound_pack_reader.h"
#include "kid_app/wav_clip.h"

#include <cstddef>
#include <cstdint>

namespace kid_app {

// Clip ids shared by tools/sound_pack.py, the TF sound pack and firmware:
// home item i -> 1 + i (HomeItem order); pet lines use their Personality
// phrase id (100..999).
constexpr uint16_t kOptionClipBase = 1;
constexpr uint16_t OptionClipId(uint8_t index) {
    return static_cast<uint16_t>(kOptionClipBase + index);
}

// One clip to stream: same Copy() contract as WavClip, whatever its source.
class SoundClip {
public:
    enum class Source : uint8_t { None, Pack, Embedded, Chime, GuideTone };

    Source source = Source::None;
    size_t samples = 0;
    // Copies up to max samples from offset; 0 at the end or when the TF
    // card can no longer be read.
    size_t Copy(size_t offset, int16_t* out, size_t max);

private:
    friend class SoundBank;
    WavClip wav_{};
    SoundPackReader* pack_ = nullptr;
    SoundClipInfo info_{};
    PhraseContext chime_ = PhraseContext::Greeting;
    uint16_t guide_id_ = 0;
};

const char* SoundSourceName(SoundClip::Source source);

// Built-in placeholder for a pet line while no recording exists: a short,
// quiet, deterministic motif per context (generated, nothing in flash).
size_t ChimeSamples(PhraseContext context);
size_t RenderChime(PhraseContext context, size_t offset, int16_t* out, size_t max);

// V2-08: where each clip comes from. A verified TF pack wins clip by clip;
// otherwise option names use the clips embedded in the app image and pet
// lines a chime. Single owner (the board's pet_prompt task).
class SoundBank {
public:
    using EmbeddedLoader = bool (*)(uint8_t index, WavClip* clip);

    explicit SoundBank(EmbeddedLoader embedded = nullptr) : embedded_(embedded) {}
    // nullptr or a pack that is not Ready(): built-in sounds only.
    void UsePack(SoundPackReader* pack) { pack_ = pack && pack->Ready() ? pack : nullptr; }
    bool HasPack() const { return pack_ != nullptr; }

    bool LoadOption(uint8_t index, SoundClip* out) const;
    bool LoadPhrase(uint16_t phrase_id, SoundClip* out) const;
    // V8 care line (care_phrases.h, ids 1000..1999): the pack clip, else the
    // chime of the nearest pet context. False for an unknown id.
    bool LoadCareLine(uint16_t care_id, SoundClip* out) const;
    // V9 1E: the spoken rule of a play game (game_rules.h), only when the
    // pack really holds it. False without a pack, for a game that has no
    // rule, or when not recorded: the game then plays its old prompt tone.
    bool LoadGameRule(uint16_t game_id, SoundClip* out) const;
    // V10 UX guide (action_guide.h, KPS1 ids 750..799): loads the reviewed TF
    // pack clip when present, otherwise falls back to a gentle two-syllable
    // built-in synth cue so offline / cardless play still hears the rhythm.
    bool LoadGuideClip(uint16_t guide_id, SoundClip* out) const;
    // V10+ spoken menu/card/book/wish prompt (action_guide.h, KPS1 ids 800..949):
    // loads from the verified TF sound pack when present; returns false when
    // absent so cardless / partial-pack play stays quiet without error logs.
    bool LoadMenuPrompt(uint16_t menu_id, SoundClip* out) const;

private:
    bool FromPack(uint16_t id, SoundClip* out) const;

    EmbeddedLoader embedded_ = nullptr;
    SoundPackReader* pack_ = nullptr;
};

}  // namespace kid_app
