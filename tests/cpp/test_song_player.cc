#include "kid_app/audio_coordinator.h"
#include "kid_app/song_player.h"

#include <cassert>
#include <cstdio>
#include <cstring>
#include <iostream>

using namespace kid_app;

namespace {
SongCatalog Catalog() {
    SongCatalog c;
    assert(c.Offer("song_twinkle"));
    assert(c.Offer("lullaby_moon"));
    assert(c.Offer("song_abc"));
    return c;
}
constexpr uint32_t kMin = 60000;
}  // namespace

int main() {
    // Catalogue: only song_/lullaby_ names with a valid id; sorted; no duplicates.
    {
        SongCatalog c;
        for (const char* bad : {"", "forest_friends", "song_", "lullaby_", "song_A", "song_a b",
                                "../song_x", "song_x/y", "Song_abc", "song__", "songs_abc",
                                "song_ü", "lullaby"})
            assert(!c.Offer(bad));
        assert(!c.Offer(nullptr));
        assert(c.Offer("song_zebra") && c.Offer("lullaby_moon") && c.Offer("song_apple"));
        assert(!c.Offer("song_apple"));  // duplicate
        assert(c.Count() == 3);
        assert(std::strcmp(c.At(0).id, "lullaby_moon") == 0 && c.At(0).kind == SongKind::Lullaby);
        assert(std::strcmp(c.At(1).id, "song_apple") == 0 && c.At(1).kind == SongKind::Song);
        assert(std::strcmp(c.At(2).id, "song_zebra") == 0);
        // Same set in another order: same list (directory order never matters).
        SongCatalog d;
        d.Offer("song_apple");
        d.Offer("song_zebra");
        d.Offer("lullaby_moon");
        for (size_t i = 0; i < 3; ++i) assert(std::strcmp(c.At(i).id, d.At(i).id) == 0);
        SongCatalog full;
        for (size_t i = 0; i < kMaxCardSongs; ++i) {
            char name[20];
            std::snprintf(name, sizeof(name), "song_n%02zu", i);
            assert(full.Offer(name));
        }
        assert(!full.Offer("song_extra"));  // the card is full: room kept for the built-ins
    }

    // Refusals: low battery, a voice session (quiet hours are handled below).
    {
        SongPlayer p;
        SongOutput o;
        SongContext c;
        c.low_battery = true;
        assert(!p.Open(0, c, Catalog(), &o) && o.hint == SongHint::LowBattery);
        c = SongContext{};
        c.voice_active = true;
        assert(!p.Open(0, c, Catalog(), &o) && o.hint == SongHint::Busy);
    }

    // No songs on the card: the no_book style picture, then quietly home.
    {
        SongPlayer p;
        SongOutput o;
        SongContext c;
        assert(p.Open(0, c, SongCatalog{}, &o) && o.redraw);
        SongView v = p.View(0);
        assert(v.phase == SongPhase::NoSongs && v.missing == SongMissing::NoSongs);
        assert(!p.Tick(SongPlayer::kNoSongsMs - 1).leave);
        assert(p.Tick(SongPlayer::kNoSongsMs).leave && !p.Active());
        c.card_mounted = false;  // no card at all is told apart
        assert(p.Open(0, c, SongCatalog{}, &o));
        assert(p.View(0).missing == SongMissing::NoCard);
        assert(p.Input(GameInput::Press, 5).leave);  // a press also leaves
    }

    // A nursery rhyme: pick from the list, plays page by page, ends back in the list.
    {
        SongPlayer p;
        SongOutput o;
        assert(p.Open(0, SongContext{}, Catalog(), &o));
        assert(p.View(0).phase == SongPhase::List && p.View(0).count == 3);
        // Sorted: lullaby_moon, song_abc, song_twinkle. Wrap-around both ways.
        assert(p.Input(GameInput::Up, 10).redraw && p.View(10).selected == 2);
        assert(p.Input(GameInput::Down, 20).redraw && p.View(20).selected == 0);
        p.Input(GameInput::Down, 30);
        assert(std::strcmp(p.Chosen().id, "song_abc") == 0);
        o = p.Input(GameInput::Press, 40);  // a song needs no timer
        assert(o.load == 2 && p.View(40).phase == SongPhase::Loading);
        o = p.Loaded(3, 50);
        assert(o.play_page == 1 && p.View(50).phase == SongPhase::Playing && !p.Bedtime());
        assert(p.VolumePct(50) == 100);
        assert(p.PageFinished(60).play_page == 2);
        assert(p.PageFinished(70).play_page == 3);
        o = p.PageFinished(80);  // the end of a song: back to the list, no sleep
        assert(o.play_page == 0 && !o.sleep_now && !o.leave && p.View(80).phase == SongPhase::List);
        // Long = home, stops audio.
        p.Input(GameInput::Press, 90);
        p.Loaded(1, 95);
        o = p.Input(GameInput::Long, 100);
        assert(o.leave && o.stop_audio && !p.Active());
    }

    // Sway: one low-rate frame every 6 s, never faster.
    {
        SongPlayer p;
        p.Open(0, SongContext{}, Catalog(), nullptr);
        p.Input(GameInput::Down, 1);
        p.Input(GameInput::Press, 2);
        p.Loaded(1, 1000);
        int redraws = 0;
        for (uint32_t t = 1000; t <= 1000 + 60000; t += 500)
            if (p.Tick(t).redraw) ++redraws;
        assert(redraws == 10);  // 60 s / 6 s
        for (uint32_t t = 61000; t <= 61000 + 600000; t += 500)
            if (p.Tick(t).redraw) ++redraws;
        assert(redraws == SongPlayer::kMaxSwayFrames);  // then TuanTuan sits still
        assert(p.View(61000).sway < 4);
    }

    // Lullaby: pick, choose 10/20/30 min, loops, fades, then the sleep flow.
    {
        SongPlayer p;
        SongOutput o;
        p.Open(0, SongContext{}, Catalog(), &o);
        o = p.Input(GameInput::Press, 10);  // cursor 0 = lullaby_moon -> timer screen
        assert(o.redraw && o.load == 0 && p.View(10).phase == SongPhase::Timer);
        assert(p.View(10).timer_minutes == 20);  // default
        p.Input(GameInput::Down, 11);
        assert(p.View(11).timer_minutes == 30);
        p.Input(GameInput::Down, 12);
        assert(p.View(12).timer_minutes == 10);  // wraps
        p.Input(GameInput::Up, 13);
        p.Input(GameInput::Up, 14);
        assert(p.View(14).timer_minutes == 20);
        p.Input(GameInput::Down, 15);
        p.Input(GameInput::Up, 16);
        p.Input(GameInput::Up, 17);
        assert(p.View(17).timer_minutes == 10);
        o = p.Input(GameInput::Press, 20);
        assert(o.load == 1 && !o.sleep_now);
        const uint32_t t0 = 100000;
        o = p.Loaded(2, t0);
        assert(o.play_page == 1 && p.Bedtime());
        assert(p.View(t0).minutes_left == 10);
        assert(p.PageFinished(t0 + 1000).play_page == 2);
        o = p.PageFinished(t0 + 2000);  // end of the lullaby before the timer: loop
        assert(o.play_page == 1 && !o.sleep_now);
        // Fade only in the last 30 s.
        assert(p.VolumePct(t0 + 10 * kMin - 31000) == 100);
        const uint8_t mid = p.VolumePct(t0 + 10 * kMin - 15000);
        assert(mid < 100 && mid > SongPlayer::kFadeFloorPct);
        assert(p.VolumePct(t0 + 10 * kMin - 1) <= SongPlayer::kFadeFloorPct + 1);
        assert(!p.Tick(t0 + 10 * kMin - 1).sleep_now);
        o = p.Tick(t0 + 10 * kMin);
        assert(o.sleep_now && o.stop_audio && o.leave && !p.Active());
    }

    // The timer runs out exactly when a loop ends: still one sleep request.
    {
        SongPlayer p;
        p.Open(0, SongContext{}, Catalog(), nullptr);
        p.Input(GameInput::Press, 1);
        p.Input(GameInput::Press, 2);  // 20 minutes
        p.Loaded(1, 0);
        const SongOutput o = p.PageFinished(20 * kMin + 5);
        assert(o.sleep_now && o.stop_audio && o.leave);
        assert(!p.Tick(20 * kMin + 6).sleep_now);  // not twice
    }

    // Interrupt (BOOT / PWR / voice / quiet hours): stops audio, no sleep request here
    // (PWR runs its own sleep flow), and everything is idle afterwards.
    {
        SongPlayer p;
        p.Open(0, SongContext{}, Catalog(), nullptr);
        p.Input(GameInput::Press, 1);
        p.Input(GameInput::Press, 2);
        p.Loaded(1, 3);
        SongOutput o = p.Interrupt();
        assert(o.stop_audio && o.leave && !o.sleep_now && !p.Active() && !p.Bedtime());
        assert(!p.Interrupt().leave);  // nothing left to interrupt
        p.Open(0, SongContext{}, Catalog(), nullptr);  // list screen: no audio to stop
        o = p.Interrupt();
        assert(!o.stop_audio && o.leave);
    }

    // Stop with Press returns to the list; an unreadable book never scolds; a stuck load times out.
    {
        SongPlayer p;
        p.Open(0, SongContext{}, Catalog(), nullptr);
        p.Input(GameInput::Down, 1);
        p.Input(GameInput::Press, 2);
        SongOutput o = p.Loaded(0, 3);  // bad book
        assert(o.redraw && p.View(3).phase == SongPhase::List && !o.leave);
        p.Input(GameInput::Press, 4);
        assert(!p.Tick(4 + SongPlayer::kLoadTimeoutMs - 1).redraw);
        assert(p.Tick(4 + SongPlayer::kLoadTimeoutMs).redraw && p.View(5).phase == SongPhase::List);
        p.Input(GameInput::Press, 20);
        p.Loaded(1, 21);
        o = p.Input(GameInput::Press, 22);
        assert(o.stop_audio && p.View(22).phase == SongPhase::List);
        assert(!p.Input(GameInput::Down, 23).stop_audio);
        // Idle on the list for 2 minutes: quietly home.
        assert(p.Tick(23 + SongPlayer::kIdleExitMs).leave);
    }

    // Quiet hours (owner decision): only lullabies, quiet volume, still ends in sleep.
    {
        SongContext night;
        night.quiet_hours = true;
        SongPlayer p;
        SongOutput o;
        assert(p.Open(0, night, Catalog(), &o) && p.Quiet());
        assert(p.View(0).count == 1 && std::strcmp(p.Chosen().id, "lullaby_moon") == 0);
        assert(p.VolumePct(0) == SongPlayer::kQuietVolumePct);
        p.Input(GameInput::Press, 1);  // timer screen
        assert(p.Input(GameInput::Press, 2).load == 1);
        p.Loaded(1, 3);
        assert(p.Bedtime() && p.VolumePct(3) == SongPlayer::kQuietVolumePct);
        // The fade never goes above the quiet cap, and the timer still ends in sleep.
        const uint32_t end = 3 + 20 * kMin;
        assert(p.VolumePct(end - 15000) < SongPlayer::kQuietVolumePct);
        assert(p.Tick(end).sleep_now);
        // Only nursery rhymes on the card: nothing to offer at night.
        SongCatalog rhymes;
        rhymes.Offer("song_abc");
        assert(p.Open(0, night, rhymes, &o) && p.View(0).phase == SongPhase::NoSongs);
        p.Interrupt();
        // Quiet hours begin while a nursery rhyme plays: it stops; a lullaby carries on.
        assert(p.Open(0, SongContext{}, Catalog(), nullptr));
        p.Input(GameInput::Down, 1);
        p.Input(GameInput::Press, 2);
        p.Loaded(2, 3);
        o = p.SetQuiet(true, 4);
        assert(o.stop_audio && o.leave && !p.Active());
        assert(p.Open(0, SongContext{}, Catalog(), nullptr));
        p.Input(GameInput::Press, 1);
        p.Input(GameInput::Press, 2);
        p.Loaded(2, 3);
        o = p.SetQuiet(true, 4);
        assert(!o.stop_audio && !o.leave && p.Bedtime());
        assert(p.VolumePct(5) == SongPlayer::kQuietVolumePct);
        p.Interrupt();
        // On the list screen the list is cut down in place.
        assert(p.Open(0, SongContext{}, Catalog(), nullptr));
        assert(p.View(0).count == 3);
        assert(p.SetQuiet(true, 1).redraw && p.View(1).count == 1);
        p.Interrupt();
    }

    // Audio arbitration with the real coordinator: a song is a Story-class stream;
    // BOOT (voice) preempts it and it does NOT resume by itself after the
    // player stopped; PWR (StopAll) kills it; quiet blocks it.
    {
        AudioCoordinator audio;
        assert(audio.StartStory(10).accepted);
        AudioPlan plan = audio.BeginVoice(11);
        assert(plan.accepted && plan.actions[0].stream == AudioStream::Story);
        SongPlayer p;
        p.Open(0, SongContext{}, Catalog(), nullptr);
        p.Input(GameInput::Press, 1);
        p.Input(GameInput::Press, 2);
        p.Loaded(1, 3);
        assert(p.Interrupt().stop_audio);        // the board stops the song when BOOT is pressed
        audio.StopAll();                         // ...and tells the arbiter it is gone
        assert(audio.Active() == AudioStream::None);
        assert(!audio.EndVoice(11).accepted);    // nothing is resumed behind the player's back
        assert(audio.StartStory(12).accepted);
        plan = audio.StopAll();                  // PWR
        assert(plan.count == 1 && audio.Active() == AudioStream::None);
        audio.SetQuiet(true);
        assert(!audio.StartStory(13).accepted);
        // ...except a lullaby: it may start in quiet hours, survives SetQuiet(true),
        // but voice-first and PWR rules still hold.
        assert(audio.StartLullaby(14).accepted && audio.Active() == AudioStream::Story);
        assert(audio.SetQuiet(false).accepted && audio.SetQuiet(true).count == 0);
        assert(audio.Active() == AudioStream::Story && audio.ActiveToken() == 14);
        assert(!audio.PlayCue(15).accepted && !audio.StartStory(16).accepted);
        assert(audio.StopAll().count == 1 && audio.Active() == AudioStream::None);
        AudioCoordinator calm;  // quiet from the start: a plain story stops, a lullaby stays
        calm.StartStory(1);
        assert(calm.SetQuiet(true).count == 1);
        assert(calm.StartLullaby(2).accepted);
        assert(calm.SetQuiet(false).accepted);
        assert(calm.StartStory(3).accepted);   // an ordinary story replaces it ...
        assert(calm.SetQuiet(true).count == 1);  // ... and is no longer exempt
    }

    // V9-3A built-in melodies: offered like card books, no card needed.
    {
        SongCatalog c;
        assert(c.Offer("song_twinkle"));             // a card book ...
        assert(!c.OfferBuiltin(0, "song_twinkle"));  // ... wins over the built-in
        assert(c.OfferBuiltin(1, "song_xingxing") && c.OfferBuiltin(2, "lullaby_moon"));
        assert(!c.OfferBuiltin(3, "forest_x") && !c.OfferBuiltin(3, nullptr));
        assert(!c.OfferBuiltin(255, "song_zzz"));
        assert(c.Count() == 3);
        assert(std::strcmp(c.At(0).id, "lullaby_moon") == 0 && c.At(0).builtin == 3);
        assert(std::strcmp(c.At(1).id, "song_twinkle") == 0 && c.At(1).builtin == 0);
        assert(std::strcmp(c.At(2).id, "song_xingxing") == 0 && c.At(2).builtin == 2);
        assert(c.LullabiesOnly().At(0).builtin == 3);
        c.Clear();
        assert(c.OfferBuiltin(0, "song_a1") && c.Count() == 1);  // Clear forgets all

        // No card at all: a list of the built-ins, not the "no songs" picture.
        SongCatalog only;
        only.OfferBuiltin(0, "song_xingxing");
        only.OfferBuiltin(1, "lullaby_moon");
        SongPlayer p;
        SongOutput o;
        SongContext none;
        none.card_mounted = false;
        assert(p.Open(0, none, only, &o) && p.View(0).phase == SongPhase::List);
        assert(p.View(0).count == 2);
        // lullaby_moon is first: pick, 20 min, load asks for the built-in entry.
        assert(p.Input(GameInput::Press, 1).redraw);
        o = p.Input(GameInput::Press, 2);
        assert(o.load == 1 && p.Chosen().builtin == 2);
        o = p.Loaded(1, 3);  // a built-in melody is one "page", looped for bedtime
        assert(o.play_page == 1 && p.Bedtime());
        o = p.PageFinished(4);
        assert(o.play_page == 1 && !o.leave);
        // A built-in song plays once, then back to the list.
        p.Input(GameInput::Press, 5);
        p.Input(GameInput::Down, 6);
        o = p.Input(GameInput::Press, 7);
        assert(o.load == 2 && p.Chosen().builtin == 1);
        assert(p.Loaded(1, 8).play_page == 1 && !p.Bedtime());
        o = p.PageFinished(9);
        assert(o.play_page == 0 && p.View(9).phase == SongPhase::List);
    }

    // A card full of songs never pushes the built-in melodies (and with them
    // the quiet-hours lullaby) out of the list.
    {
        static_assert(kMaxCardSongs + kMaxBuiltinSongs == kMaxSongs, "split");
        SongCatalog c;
        for (size_t i = 0; i < kMaxSongs; ++i) {  // more than the card may hold
            char name[24];
            std::snprintf(name, sizeof(name), i % 2 ? "song_c%02zu" : "lullaby_c%02zu", i);
            if (i < kMaxCardSongs) assert(c.Offer(name));
            else assert(!c.Offer(name));
        }
        assert(c.Count() == kMaxCardSongs);
        for (size_t i = 0; i < kMaxBuiltinSongs; ++i) {
            char name[24];
            std::snprintf(name, sizeof(name), "lullaby_b%02zu", i);
            assert(c.OfferBuiltin(static_cast<uint8_t>(i), name));
        }
        assert(!c.OfferBuiltin(static_cast<uint8_t>(kMaxBuiltinSongs), "lullaby_b99"));  // only kMaxBuiltinSongs of them
        assert(c.Count() == kMaxSongs);
        size_t builtin = 0;
        for (size_t i = 0; i < c.Count(); ++i) builtin += c.At(i).builtin ? 1 : 0;
        assert(builtin == kMaxBuiltinSongs);
        // Quiet hours: the built-in lullabies are still there.
        const SongCatalog quiet = c.LullabiesOnly();
        size_t quiet_builtin = 0;
        for (size_t i = 0; i < quiet.Count(); ++i) quiet_builtin += quiet.At(i).builtin ? 1 : 0;
        assert(quiet_builtin == kMaxBuiltinSongs);
        // The same set offered builtin-first or card-first: nothing is lost.
        SongCatalog d;
        for (size_t i = 0; i < kMaxBuiltinSongs; ++i) {
            char name[24];
            std::snprintf(name, sizeof(name), "lullaby_b%02zu", i);
            assert(d.OfferBuiltin(static_cast<uint8_t>(i), name));
        }
        for (size_t i = 0; i < kMaxSongs; ++i) {
            char name[24];
            std::snprintf(name, sizeof(name), "song_x%02zu", i);
            if (i < kMaxCardSongs) assert(d.Offer(name));
        }
        assert(d.Count() == kMaxSongs);
    }

    // A broken card book with a same-id built-in melody: one retry with the
    // melody, nothing scolded; without a same-id melody the list returns.
    {
        SongCatalog c;
        assert(c.Offer("song_twinkle") && c.Offer("song_plain"));
        assert(!c.OfferBuiltin(4, "song_twinkle"));  // refused, remembered
        SongPlayer p;
        SongOutput o;
        assert(p.Open(0, SongContext{}, c, &o));
        // Sorted: song_plain, song_twinkle.
        p.Input(GameInput::Down, 1);
        assert(std::strcmp(p.Chosen().id, "song_twinkle") == 0 && p.Chosen().builtin == 0);
        o = p.Input(GameInput::Press, 2);
        assert(o.load == 2 && p.View(2).phase == SongPhase::Loading);
        o = p.Loaded(0, 3);  // the book on the card is unreadable
        assert(o.load == 2 && !o.redraw && p.Chosen().builtin == 5);
        assert(p.View(3).phase == SongPhase::Loading);
        o = p.Loaded(1, 4);  // the melody opens: it plays
        assert(o.play_page == 1 && p.View(4).phase == SongPhase::Playing);
        // A second failure is final (the entry is now the melody itself).
        p.Input(GameInput::Press, 5);
        o = p.Input(GameInput::Press, 6);
        assert(o.load == 2 && p.Chosen().builtin == 5);
        o = p.Loaded(0, 7);
        assert(o.load == 0 && o.redraw && p.View(7).phase == SongPhase::List);
        // No same-id melody: back to the list at once.
        p.Input(GameInput::Up, 8);
        assert(std::strcmp(p.Chosen().id, "song_plain") == 0);
        assert(p.Input(GameInput::Press, 9).load == 1);
        o = p.Loaded(0, 10);
        assert(o.load == 0 && o.redraw && p.View(10).phase == SongPhase::List);
        // The retry itself can time out like any load.
        SongPlayer q;
        q.Open(0, SongContext{}, c, nullptr);
        q.Input(GameInput::Down, 1);
        q.Input(GameInput::Press, 2);
        q.Loaded(0, 100000);
        assert(q.Tick(100000 + SongPlayer::kLoadTimeoutMs).redraw);
        assert(q.View(0).phase == SongPhase::List);
    }

    // Built-in and custom song stem title code mapping.
    {
        assert(SongTitleCodeForStem("song_xiaoxingxing") == 1);
        assert(SongTitleCodeForStem("song_liangzhilaohu") == 2);
        assert(SongTitleCodeForStem("song_xiaoyanggao") == 3);
        assert(SongTitleCodeForStem("song_xiaoyazi") == 4);
        assert(SongTitleCodeForStem("lullaby_bolamusi") == 5);
        assert(SongTitleCodeForStem("song_lundunqiao") == 6);
        assert(SongTitleCodeForStem("song_huanlesong") == 7);
        assert(SongTitleCodeForStem("song_huaxiaochuan") == 8);
        assert(SongTitleCodeForStem("song_wanglaoxiansheng") == 9);
        assert(SongTitleCodeForStem("lullaby_shubote") == 10);
        assert(SongTitleCodeForStem("song_custom") == 11);
        assert(SongTitleCodeForStem("lullaby_custom") == 12);
        assert(SongTitleCodeForStem("") == 0 && SongTitleCodeForStem(nullptr) == 0);

        SongCatalog cat;
        assert(cat.Offer("song_xiaoxingxing"));
        assert(cat.Offer("song_liangzhilaohu"));
        assert(cat.Offer("lullaby_bolamusi"));
        SongPlayer sp;
        SongOutput out{};
        assert(sp.Open(0, SongContext{}, cat, &out));
        const SongView v0 = sp.View(0);
        sp.Input(GameInput::Down, 10);
        const SongView v1 = sp.View(10);
        sp.Input(GameInput::Down, 20);
        const SongView v2 = sp.View(20);
        assert(v0.title_code == 5 && v1.title_code == 2 && v2.title_code == 1);
    }

    std::cout << "song player tests passed\n";
    return 0;
}
