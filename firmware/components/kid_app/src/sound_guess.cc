#include "kid_app/sound_guess.h"

#include "kid_app/game_rules.h"
#include "kid_app/melody_synth.h"
#include "kid_app/play_content.h"
#include "kid_app/rhythm_game.h"
#include "kid_app/selftest_clock.h"

#include <algorithm>
#include <cmath>

namespace kid_app {

namespace {

constexpr double kPi = 3.14159265358979323846;

constexpr uint16_t G(GameArt art) { return static_cast<uint16_t>(art); }
constexpr uint16_t P(PlayArt art) { return static_cast<uint16_t>(art); }

// Matches tools/sound_extras.py PACKS["guess_animals"] (ids 1..10).
constexpr SoundGuessItem kAnimalItems[] = {
    {1, G(GameArt::Cat), "cat"},
    {2, G(GameArt::Dog), "dog"},
    {3, P(PlayArt::Duck), "duck"},
    {4, P(PlayArt::Cow), "cow"},
    {5, P(PlayArt::Pig), "pig"},
    {6, P(PlayArt::Rooster), "rooster"},
    {7, P(PlayArt::Sheep), "sheep"},
    {8, P(PlayArt::Frog), "frog"},
    {9, G(GameArt::Bird), "bird"},
    {10, P(PlayArt::Horse), "horse"},
};

// Matches tools/sound_extras.py PACKS["guess_vehicles"] (ids 1..8).
constexpr SoundGuessItem kVehicleItems[] = {
    {1, P(PlayArt::VehCar), "car"},
    {2, P(PlayArt::Train), "train"},
    {3, P(PlayArt::VehBus), "bus"},
    {4, P(PlayArt::Ambulance), "ambulance"},
    {5, P(PlayArt::VehPlane), "plane"},
    {6, P(PlayArt::VehBoat), "boat"},
    {7, P(PlayArt::Bike), "bike_bell"},
    {8, P(PlayArt::FireTruck), "fire_truck"},
};

// Matches tools/sound_extras.py PACKS["guess_music"] (ids 1..10).
constexpr SoundGuessItem kMusicItems[] = {
    {1, P(PlayArt::InstDrum), "drum"},
    {2, P(PlayArt::InstPiano), "piano"},
    {3, P(PlayArt::InstViolin), "violin"},
    {4, P(PlayArt::InstGuitar), "guitar"},
    {5, P(PlayArt::InstTrumpet), "trumpet"},
    {6, P(PlayArt::InstBell), "bell"},
    {7, P(PlayArt::InstFlute), "flute"},
    {8, P(PlayArt::InstXylophone), "xylophone"},
    {9, P(PlayArt::InstTriangle), "triangle"},
    {10, P(PlayArt::InstWindChime), "wind_chime"},
};

// Matches tools/sound_extras.py PACKS["guess_daily"] (ids 1..8).
constexpr SoundGuessItem kHomeItems[] = {
    {1, P(PlayArt::Doorbell), "doorbell"},
    {2, P(PlayArt::Phone), "phone"},
    {3, P(PlayArt::Faucet), "water"},
    {4, P(PlayArt::AlarmClock), "alarm_clock"},
    {5, P(PlayArt::DoorKnock), "knock"},
    {6, P(PlayArt::ClapHands), "clap"},
    {7, P(PlayArt::Rain), "rain"},
    {8, P(PlayArt::Kettle), "kettle"},
};

constexpr size_t kTotalItems =
    sizeof(kAnimalItems) / sizeof(kAnimalItems[0]) +
    sizeof(kVehicleItems) / sizeof(kVehicleItems[0]) +
    sizeof(kMusicItems) / sizeof(kMusicItems[0]) +
    sizeof(kHomeItems) / sizeof(kHomeItems[0]);
static_assert(kTotalItems >= 32, "at least 32 distinct sound items across 4 themes");

uint8_t Popcount16(uint16_t mask) {
    uint8_t n = 0;
    while (mask) {
        n = static_cast<uint8_t>(n + (mask & 1u));
        mask = static_cast<uint16_t>(mask >> 1);
    }
    return n;
}

uint32_t MsSamples(uint32_t ms) {
    return ms * (kSynthSampleRate / 1000u);
}

int32_t Clamp16(int32_t v) {
    return v < -15200 ? -15200 : (v > 15200 ? 15200 : v);
}

constexpr int32_t DrumNoise(uint32_t index) {
    uint32_t x = (index + 17u) * 0x9E3779B1u;
    x ^= x >> 16;
    x *= 0x85EBCA6Bu;
    x ^= x >> 13;
    return static_cast<int32_t>(static_cast<int16_t>(x & 0xFFFFu));
}

double MidiHz(int midi) {
    return 440.0 * std::pow(2.0, (midi - 69) / 12.0);
}

// Stateless per-sample instrument voices (1..10) at 24 kHz.
int32_t InstrumentSampleAt(uint16_t id, uint32_t pos, uint32_t total) {
    if (pos == 0 || pos >= total) return 0;
    switch (id) {
        case 1: {  // Drum: 4-hit snare/kick march (0, 260, 480, 740 ms)
            const uint32_t starts[4] = {0, MsSamples(260), MsSamples(480), MsSamples(740)};
            const bool shaker[4] = {false, true, true, false};
            int32_t sum = 0;
            for (int k = 0; k < 4; ++k) {
                if (pos < starts[k]) continue;
                const uint32_t loc = pos - starts[k];
                const uint32_t len = MsSamples(shaker[k] ? 130 : 170);
                if (loc == 0 || loc >= len) continue;
                const double t = static_cast<double>(loc) / kSynthSampleRate;
                const double f = static_cast<double>(len - loc) / len;
                if (shaker[k]) {
                    const double att = std::min(1.0, static_cast<double>(loc) / MsSamples(6));
                    const double noise = static_cast<double>((DrumNoise(loc) - DrumNoise(loc - 1)) >> 1) / 32768.0;
                    const double snare = 0.68 * noise + 0.32 * std::sin(2.0 * kPi * 240.0 * t);
                    sum += static_cast<int32_t>(std::lround(10800.0 * att * f * f * snare));
                } else {
                    const double att = std::min(1.0, static_cast<double>(loc) / MsSamples(3));
                    const double turns = 58.0 * t + 102.0 * 0.030 * (1.0 - std::exp(-t / 0.030));
                    sum += static_cast<int32_t>(std::lround(12400.0 * att * f * f * std::sin(2.0 * kPi * turns)));
                }
            }
            return Clamp16(sum);
        }
        case 2: {  // Piano: warm hammer-struck C4 - E4 - G4 - C5 arpeggio (low to high)
            const int notes[4] = {60, 64, 67, 72};
            const uint32_t step = MsSamples(250);
            int32_t sum = 0;
            for (int k = 0; k < 4; ++k) {
                const uint32_t start = k * step;
                if (pos <= start) continue;
                const uint32_t loc = pos - start;
                const uint32_t len = MsSamples(k == 3 ? 450 : 310);
                if (loc >= len) continue;
                const double t = static_cast<double>(loc) / kSynthSampleRate;
                const double att = std::min(1.0, static_cast<double>(loc) / MsSamples(5));
                const double rel = std::min(1.0, static_cast<double>(len - loc) / MsSamples(25));
                const double decay = std::exp(-t / 0.24);
                const double hz = MidiHz(notes[k]);
                const double w = 0.62 * std::sin(2.0 * kPi * hz * t) +
                                 0.23 * std::sin(4.0 * kPi * hz * t) * std::exp(-t / 0.14) +
                                 0.10 * std::sin(6.0 * kPi * hz * t) * std::exp(-t / 0.09) +
                                 0.05 * std::sin(8.0 * kPi * hz * t) * std::exp(-t / 0.06);
                sum += static_cast<int32_t>(std::lround(10800.0 * att * rel * decay * w));
            }
            return Clamp16(sum);
        }
        case 3: {  // Violin: bowed G4 -> B4 -> D5 with slow swell and 5.5 Hz vibrato
            const int notes[3] = {67, 71, 74};
            const uint32_t lens[3] = {MsSamples(340), MsSamples(340), MsSamples(520)};
            uint32_t start = 0;
            for (int k = 0; k < 3; ++k) {
                if (pos >= start && pos < start + lens[k]) {
                    const uint32_t loc = pos - start;
                    const double t = static_cast<double>(loc) / kSynthSampleRate;
                    const double swell = std::min(1.0, static_cast<double>(loc) / MsSamples(65));
                    const double rel = std::min(1.0, static_cast<double>(lens[k] - loc) / MsSamples(45));
                    const double hz = MidiHz(notes[k]);
                    const double vib = 0.004 * hz * (1.0 - std::cos(2.0 * kPi * 5.5 * t)) / (2.0 * kPi * 5.5);
                    const double ph = 2.0 * kPi * (hz * t + vib);
                    const double bow = 0.52 * std::sin(ph) + 0.26 * std::sin(2.0 * ph) +
                                       0.14 * std::sin(3.0 * ph) + 0.08 * std::sin(4.0 * ph);
                    return static_cast<int32_t>(std::lround(10200.0 * swell * rel * bow));
                }
                start += lens[k];
            }
            return 0;
        }
        case 4: {  // Guitar: plucked 5-string C major chord strum (C3-G3-C4-E4-G4)
            const int chord[5] = {48, 55, 60, 64, 67};
            int32_t sum = 0;
            for (int k = 0; k < 5; ++k) {
                const uint32_t start = static_cast<uint32_t>(k) * MsSamples(50);
                if (pos <= start) continue;
                const uint32_t loc = pos - start;
                const uint32_t len = total - start;
                const double t = static_cast<double>(loc) / kSynthSampleRate;
                const double att = std::min(1.0, static_cast<double>(loc) / MsSamples(3));
                const double rel = std::min(1.0, static_cast<double>(len - loc) / MsSamples(30));
                const double hz = MidiHz(chord[k]);
                const double w = 0.60 * std::sin(2.0 * kPi * hz * t) * std::exp(-t / 0.36) +
                                 0.27 * std::sin(4.0 * kPi * hz * t) * std::exp(-t / 0.18) +
                                 0.13 * std::sin(6.0 * kPi * hz * t) * std::exp(-t / 0.09);
                sum += static_cast<int32_t>(std::lround(4600.0 * att * rel * w));
            }
            return Clamp16(sum);
        }
        case 5: {  // Trumpet: bright brass fanfare (G4 - C5 - E5 - G5)
            const int notes[4] = {67, 72, 76, 79};
            const uint32_t durs[4] = {MsSamples(190), MsSamples(190), MsSamples(190), MsSamples(430)};
            uint32_t start = 0;
            for (int k = 0; k < 4; ++k) {
                const uint32_t body = durs[k] - MsSamples(18);
                if (pos >= start && pos < start + body) {
                    const uint32_t loc = pos - start;
                    const double t = static_cast<double>(loc) / kSynthSampleRate;
                    const double att = std::min(1.0, static_cast<double>(loc) / MsSamples(14));
                    const double rel = std::min(1.0, static_cast<double>(body - loc) / MsSamples(22));
                    const double hz = MidiHz(notes[k]);
                    const double ph = 2.0 * kPi * hz * t;
                    const double brass = (0.30 * std::sin(ph) + 0.36 * std::sin(2.0 * ph) +
                                          0.22 * std::sin(3.0 * ph) + 0.12 * std::sin(4.0 * ph));
                    return static_cast<int32_t>(std::lround(11200.0 * att * rel * brass));
                }
                start += durs[k];
            }
            return 0;
        }
        case 6: {  // Bell: twin handbell ring (E5 -> C5) with 2.756x partial
            const int notes[2] = {76, 72};
            const uint32_t starts[2] = {0, MsSamples(460)};
            int32_t sum = 0;
            for (int k = 0; k < 2; ++k) {
                if (pos <= starts[k]) continue;
                const uint32_t loc = pos - starts[k];
                const uint32_t len = total - starts[k];
                const double t = static_cast<double>(loc) / kSynthSampleRate;
                const double att = std::min(1.0, static_cast<double>(loc) / MsSamples(4));
                const double rel = std::min(1.0, static_cast<double>(len - loc) / MsSamples(35));
                const double hz = MidiHz(notes[k]);
                const double w = 0.68 * std::sin(2.0 * kPi * hz * t) * std::exp(-t / 0.42) +
                                 0.32 * std::sin(2.0 * kPi * (hz * 2.756) * t) * std::exp(-t / 0.22);
                sum += static_cast<int32_t>(std::lround(9600.0 * att * rel * w));
            }
            return Clamp16(sum);
        }
        case 7: {  // Flute: airy woodwind phrase (G5 - A5 - G5 - E5)
            const int notes[4] = {79, 81, 79, 76};
            const uint32_t step = MsSamples(260);
            const uint32_t k = std::min<uint32_t>(3, pos / step);
            const uint32_t loc = pos - k * step;
            const uint32_t len = k == 3 ? total - 3 * step : step - MsSamples(10);
            if (loc >= len) return 0;
            const double t = static_cast<double>(loc) / kSynthSampleRate;
            const double att = std::min(1.0, static_cast<double>(loc) / MsSamples(28));
            const double rel = std::min(1.0, static_cast<double>(len - loc) / MsSamples(24));
            const double hz = MidiHz(notes[k]);
            const double vib = 0.0025 * hz * (1.0 - std::cos(2.0 * kPi * 5.0 * t)) / (2.0 * kPi * 5.0);
            const double ph = 2.0 * kPi * (hz * t + vib);
            const double flute = 0.88 * std::sin(ph) + 0.12 * std::sin(2.0 * ph);
            return static_cast<int32_t>(std::lround(9800.0 * att * rel * flute));
        }
        case 8: {  // Xylophone: crisp 5-bar wooden mallet scale (C5 D5 E5 G5 C6)
            const int notes[5] = {72, 74, 76, 79, 84};
            const uint32_t step = MsSamples(185);
            int32_t sum = 0;
            for (int k = 0; k < 5; ++k) {
                const uint32_t start = static_cast<uint32_t>(k) * step;
                if (pos <= start) continue;
                const uint32_t loc = pos - start;
                const uint32_t len = MsSamples(220);
                if (loc >= len) continue;
                const double t = static_cast<double>(loc) / kSynthSampleRate;
                const double att = std::min(1.0, static_cast<double>(loc) / MsSamples(3));
                const double frac = static_cast<double>(len - loc) / len;
                const double hz = MidiHz(notes[k]);
                const double w = 0.78 * std::sin(2.0 * kPi * hz * t) * std::exp(-t / 0.065) +
                                 0.22 * std::sin(2.0 * kPi * (hz * 3.0) * t) * std::exp(-t / 0.025);
                sum += static_cast<int32_t>(std::lround(11200.0 * att * frac * w));
            }
            return Clamp16(sum);
        }
        case 9: {  // Triangle: crystalline metallic strike + long shimmering ring
            const uint32_t starts[2] = {0, MsSamples(520)};
            int32_t sum = 0;
            for (int k = 0; k < 2; ++k) {
                if (pos <= starts[k]) continue;
                const uint32_t loc = pos - starts[k];
                const uint32_t len = total - starts[k];
                const double t = static_cast<double>(loc) / kSynthSampleRate;
                const double att = std::min(1.0, static_cast<double>(loc) / MsSamples(2));
                const double rel = std::min(1.0, static_cast<double>(len - loc) / MsSamples(40));
                constexpr double kF0 = 1318.5;  // E6
                const double w = 0.56 * std::sin(2.0 * kPi * kF0 * t) * std::exp(-t / 0.45) +
                                 0.28 * std::sin(2.0 * kPi * (kF0 * 2.73) * t) * std::exp(-t / 0.28) +
                                 0.16 * std::sin(2.0 * kPi * (kF0 * 3.91) * t) * std::exp(-t / 0.16);
                sum += static_cast<int32_t>(std::lround(9600.0 * att * rel * w));
            }
            return Clamp16(sum);
        }
        case 10: {  // Wind chime: cascading pentatonic tubes (E6 D6 C6 A5 G5)
            const int notes[5] = {88, 86, 84, 81, 79};
            const uint32_t starts[5] = {0, MsSamples(150), MsSamples(290), MsSamples(440), MsSamples(600)};
            int32_t sum = 0;
            for (int k = 0; k < 5; ++k) {
                if (pos <= starts[k]) continue;
                const uint32_t loc = pos - starts[k];
                const uint32_t len = total - starts[k];
                const double t = static_cast<double>(loc) / kSynthSampleRate;
                const double att = std::min(1.0, static_cast<double>(loc) / MsSamples(4));
                const double rel = std::min(1.0, static_cast<double>(len - loc) / MsSamples(30));
                const double hz = MidiHz(notes[k]);
                const double w = 0.74 * std::sin(2.0 * kPi * hz * t) * std::exp(-t / 0.34) +
                                 0.26 * std::sin(2.0 * kPi * (hz * 2.52) * t) * std::exp(-t / 0.18);
                sum += static_cast<int32_t>(std::lround(5600.0 * att * rel * w));
            }
            return Clamp16(sum);
        }
        default:
            break;
    }
    return 0;
}

}  // namespace

const char* SoundGuessCategoryName(SoundGuessCategory category) {
    switch (category) {
        case SoundGuessCategory::Animals: return "sound_animals";
        case SoundGuessCategory::Vehicles: return "sound_vehicles";
        case SoundGuessCategory::Music: return "sound_music";
        case SoundGuessCategory::Home: return "sound_home";
    }
    return "sound_unknown";
}

const char* SoundGuessPackName(SoundGuessCategory category) {
    switch (category) {
        case SoundGuessCategory::Animals: return "guess_animals";
        case SoundGuessCategory::Vehicles: return "guess_vehicles";
        case SoundGuessCategory::Music: return "guess_music";
        case SoundGuessCategory::Home: return "guess_daily";
    }
    return "";
}

const char* SoundGuessPromptText(SoundGuessCategory category) {
    switch (category) {
        case SoundGuessCategory::Animals: return "竖起小耳朵听一听，是哪只小动物在叫？";
        case SoundGuessCategory::Vehicles: return "听一听，这是什么车发出的声音？";
        case SoundGuessCategory::Music: return "仔细听，这是哪种好听的乐器？";
        case SoundGuessCategory::Home: return "听一听，这是家里的什么声音？";
    }
    return "";
}

uint8_t SoundGuessMinAge(SoundGuessCategory category) {
    return category == SoundGuessCategory::Home ? 4 : 3;
}

const SoundGuessItem* SoundGuessItems(SoundGuessCategory category, size_t* count) {
    switch (category) {
        case SoundGuessCategory::Animals:
            if (count) *count = sizeof(kAnimalItems) / sizeof(kAnimalItems[0]);
            return kAnimalItems;
        case SoundGuessCategory::Vehicles:
            if (count) *count = sizeof(kVehicleItems) / sizeof(kVehicleItems[0]);
            return kVehicleItems;
        case SoundGuessCategory::Music:
            if (count) *count = sizeof(kMusicItems) / sizeof(kMusicItems[0]);
            return kMusicItems;
        case SoundGuessCategory::Home:
            if (count) *count = sizeof(kHomeItems) / sizeof(kHomeItems[0]);
            return kHomeItems;
    }
    if (count) *count = 0;
    return nullptr;
}

size_t TotalSoundGuessQuestionCount() { return kTotalItems; }

uint16_t SoundGuessAvailableMask(SoundGuessCategory category, const SoundPackReader* pack) {
    size_t n = 0;
    const SoundGuessItem* items = SoundGuessItems(category, &n);
    if (!items || n == 0) return 0;
    if (category == SoundGuessCategory::Music) {
        // Music instruments always have procedural synthesis fallback.
        return static_cast<uint16_t>((1u << n) - 1u);
    }
    if (!pack || !pack->Ready()) return 0;
    uint16_t mask = 0;
    SoundClipInfo info{};
    for (size_t i = 0; i < n; ++i) {
        if (pack->Find(items[i].clip_id, &info) && info.Samples() > 0) {
            mask = static_cast<uint16_t>(mask | (1u << i));
        }
    }
    return mask;
}

bool SoundGuessPlayable(SoundGuessCategory category, const SoundPackReader* pack) {
    return Popcount16(SoundGuessAvailableMask(category, pack)) >= 3;
}

size_t InstrumentSynth::TotalSamples(uint16_t instrument_clip_id) {
    switch (instrument_clip_id) {
        case 1: return MsSamples(960);   // drum
        case 2: return MsSamples(1200);  // piano
        case 3: return MsSamples(1200);  // violin
        case 4: return MsSamples(1100);  // guitar
        case 5: return MsSamples(1000);  // trumpet
        case 6: return MsSamples(1050);  // bell
        case 7: return MsSamples(1060);  // flute
        case 8: return MsSamples(980);   // xylophone
        case 9: return MsSamples(1120);  // triangle
        case 10: return MsSamples(1150); // wind chime
        default: return 0;
    }
}

size_t InstrumentSynth::Render(uint16_t instrument_clip_id, size_t offset, int16_t* out,
                               size_t max, uint8_t volume_pct) {
    const size_t total = TotalSamples(instrument_clip_id);
    if (!out || max == 0 || offset >= total) return 0;
    const int32_t scale = volume_pct > 100 ? 100 : volume_pct;
    const size_t n = std::min(max, total - offset);
    for (size_t i = 0; i < n; ++i) {
        const int32_t s = InstrumentSampleAt(
            instrument_clip_id, static_cast<uint32_t>(offset + i), static_cast<uint32_t>(total));
        out[i] = static_cast<int16_t>(s * scale / 100);
    }
    return n;
}

bool LoadSoundGuessClip(SoundGuessCategory category, uint16_t clip_id, SoundPackReader* pack,
                        SoundGuessClip* out) {
    if (!out || clip_id == 0) return false;
    *out = SoundGuessClip{};
    out->clip_id_ = clip_id;
    if (pack && pack->Ready() && pack->Find(clip_id, &out->info_) && out->info_.Samples() > 0) {
        out->source = SoundGuessClip::Source::Pack;
        out->pack_ = pack;
        out->samples = out->info_.Samples();
        return true;
    }
    if (category == SoundGuessCategory::Music) {
        const size_t synth_samples = InstrumentSynth::TotalSamples(clip_id);
        if (synth_samples > 0) {
            out->source = SoundGuessClip::Source::Synth;
            out->samples = synth_samples;
            return true;
        }
    }
    // Animals, Vehicles and Home NEVER substitute a synthetic beep for missing recordings.
    return false;
}

size_t SoundGuessClip::Copy(size_t offset, int16_t* out, size_t max) {
    if (!out || offset >= samples || max == 0) return 0;
    const size_t n = std::min(max, samples - offset);
    switch (source) {
        case Source::Pack:
            return pack_ && pack_->ReadPcm(info_, static_cast<uint32_t>(offset * 2), out, n * 2)
                       ? n
                       : 0;
        case Source::Synth:
            return InstrumentSynth::Render(clip_id_, offset, out, n, 100);
        case Source::None:
            break;
    }
    return 0;
}

const char* SoundGuessClipSourceName(SoundGuessClip::Source source) {
    switch (source) {
        case SoundGuessClip::Source::Pack: return "pack";
        case SoundGuessClip::Source::Synth: return "synth";
        case SoundGuessClip::Source::None: break;
    }
    return "none";
}

// ---- SoundGuessSession ------------------------------------------------------

uint32_t SoundGuessSession::NextRng() {
    rng_ ^= rng_ << 13;
    rng_ ^= rng_ >> 17;
    rng_ ^= rng_ << 5;
    return rng_;
}

bool SoundGuessSession::Start(SoundGuessCategory category, const SoundPackReader* pack,
                              uint32_t seed, uint32_t now_ms, SoundGuessOutput* out,
                              uint8_t stars) {
    if (!out) return false;
    *out = {};
    size_t total_items = 0;
    const SoundGuessItem* items = SoundGuessItems(category, &total_items);
    if (!items || total_items < 3) {
        out->refusal = SoundGuessRefusal::InvalidArgs;
        return false;
    }
    const uint16_t mask = SoundGuessAvailableMask(category, pack);
    std::array<uint8_t, kMaxItems> avail{};
    size_t avail_count = 0;
    for (size_t i = 0; i < total_items && avail_count < kMaxItems; ++i) {
        if ((mask >> i) & 1u) avail[avail_count++] = static_cast<uint8_t>(i);
    }
    if (avail_count < 3) {
        out->refusal = SoundGuessRefusal::NoContent;
        return false;
    }

    category_ = category;
    available_mask_ = mask;
    rng_ = seed ? seed : 0x9E3779B9u;
    const uint8_t want_rounds = CardGameRoundsForStars(stars);
    const uint8_t rounds = static_cast<uint8_t>(
        std::min<size_t>(std::min<uint8_t>(want_rounds, kMaxRounds), avail_count));

    // At 1+ stars with >= 6 items, bias target selection towards the richer
    // back half first while keeping full determinism.
    std::array<uint8_t, kMaxItems> pool = avail;
    size_t pool_start = (stars >= 1 && avail_count >= 6 && avail_count / 2 >= rounds)
                            ? (avail_count / 2)
                            : 0;
    size_t pool_len = avail_count - pool_start;
    for (uint8_t i = 0; i < rounds; ++i) {
        const size_t pick = i + (NextRng() % (pool_len - i));
        std::swap(pool[pool_start + i], pool[pool_start + pick]);
        targets_[i] = pool[pool_start + i];
    }

    result_ = {};
    result_.game_id = SoundGuessGameId(category);
    result_.rounds = rounds;
    BeginRound(now_ms, /*first_round=*/true, out);
    return true;
}

void SoundGuessSession::BeginRound(uint32_t now_ms, bool first_round, SoundGuessOutput* out) {
    size_t total_items = 0;
    const SoundGuessItem* items = SoundGuessItems(category_, &total_items);
    const uint8_t target_idx = targets_[result_.played];
    current_clip_id_ = items[target_idx].clip_id;

    // Pick 2 distinct distractors from the category's picture catalogue.
    std::array<uint8_t, kMaxItems> others{};
    size_t other_count = 0;
    for (size_t i = 0; i < total_items && other_count < kMaxItems; ++i) {
        if (i != target_idx) others[other_count++] = static_cast<uint8_t>(i);
    }
    for (size_t i = 0; i < 2 && i < other_count; ++i) {
        const size_t pick = i + (NextRng() % (other_count - i));
        std::swap(others[i], others[pick]);
    }
    std::array<uint16_t, 3> cards = {
        items[target_idx].art,
        items[others[0]].art,
        items[others[1]].art,
    };
    uint8_t answer_pos = 0;
    for (uint8_t i = 2; i > 0; --i) {
        const uint8_t j = static_cast<uint8_t>(NextRng() % (i + 1u));
        std::swap(cards[i], cards[j]);
        if (answer_pos == i) answer_pos = j;
        else if (answer_pos == j) answer_pos = i;
    }

    option_art_ = cards;
    correct_ = answer_pos;
    choice_.Open(3, 0);
    phase_ = Phase::Asking;
    feedback_ = GameFeedback::None;
    tries_ = 0;
    repeated_ = false;
    last_input_ms_ = now_ms;

    out->redraw = true;
    if (first_round) {
        out->clip = GameRuleClip(result_.game_id);
        out->sound_after_clip = out->clip != 0;
    }
    out->play_sound = current_clip_id_;
}

void SoundGuessSession::Finish(GameEnd end, SoundGuessOutput* out) {
    phase_ = Phase::Done;
    result_.end = end;
    out->stop_sound = true;
    out->finished = true;
    out->clip = kGameClipBye;
}

void SoundGuessSession::Interrupt() {
    if (!Active()) return;
    phase_ = Phase::Done;
    result_.end = GameEnd::Interrupted;
}

SoundGuessOutput SoundGuessSession::Input(GameInput input, uint32_t now_ms) {
    SoundGuessOutput out{};
    if (!Active()) return out;
    last_input_ms_ = now_ms;
    if (input == GameInput::Long) {
        Finish(GameEnd::Home, &out);
        return out;
    }
    if (phase_ != Phase::Asking) return out;

    if (input == GameInput::Up || input == GameInput::Down) {
        const bool moved = choice_.Move(input == GameInput::Up ? -1 : 1);
        if (moved) {
            out.redraw = true;
            out.clip = GameArtTone(option_art_[choice_.Selected()]);
        }
        return out;
    }

    if (input == GameInput::Press) {
        if (choice_.Selected() == correct_) {
            ++result_.correct;
            phase_ = Phase::Right;
            feedback_ = GameFeedback::Right;
            phase_until_ms_ = now_ms + kRightMs;
            out.redraw = true;
            out.right = true;
            out.stop_sound = true;
            out.clip = kGameClipRight;
        } else if (++tries_ < kMaxTries) {
            // Gentle "listen once more" + replay the mystery sound!
            feedback_ = GameFeedback::TryAgain;
            out.redraw = true;
            out.stop_sound = true;
            out.clip = kGameClipTryAgain;
            out.play_sound = current_clip_id_;
            out.sound_after_clip = true;
        } else {
            // Show the right card calmly, no reward and no penalty.
            choice_.Open(3, correct_);
            phase_ = Phase::Reveal;
            feedback_ = GameFeedback::Reveal;
            phase_until_ms_ = now_ms + kRevealMs;
            out.redraw = true;
            out.stop_sound = true;
            out.clip = kGameClipReveal;
        }
    }
    return out;
}

SoundGuessOutput SoundGuessSession::Tick(uint32_t now_ms) {
    SoundGuessOutput out{};
    if (phase_ == Phase::Asking) {
        if (Reached(now_ms, last_input_ms_ + SelfTestClock::Scaled(kIdleExitMs))) {
            Finish(GameEnd::Idle, &out);
        } else if (!repeated_ &&
                   Reached(now_ms, last_input_ms_ + SelfTestClock::Scaled(kRepeatPromptMs))) {
            repeated_ = true;
            out.play_sound = current_clip_id_;
        }
    } else if ((phase_ == Phase::Right || phase_ == Phase::Reveal) &&
               Reached(now_ms, phase_until_ms_)) {
        ++result_.played;
        if (result_.played >= result_.rounds) {
            Finish(GameEnd::Completed, &out);
        } else {
            BeginRound(now_ms, /*first_round=*/false, &out);
        }
    }
    return out;
}

GameView SoundGuessSession::View() const {
    GameView v{};
    if (phase_ == Phase::Idle) return v;
    v.rounds = result_.rounds;
    v.round = static_cast<uint8_t>(std::min<int>(result_.played + 1, result_.rounds));
    v.option_count = 3;
    v.highlight = choice_.Selected();
    v.feedback = feedback_;
    v.question_art = static_cast<uint16_t>(GameArt::Listen);
    v.options = option_art_;
    return v;
}

}  // namespace kid_app
