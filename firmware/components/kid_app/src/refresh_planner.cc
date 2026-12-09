#include "kid_app/refresh_planner.h"

#include "kid_app/sound_view.h"

#include <algorithm>

namespace kid_app {

uint8_t RefreshPlanner::GameSubmode(const GameView& g) {
    if (g.sound == kSoundEnglish) return static_cast<uint8_t>(3 + (g.sd & 3u));
    if (g.sound != 0) return 2;
    if (g.rounds > 0 || g.motion != 0 || g.play != 0) return 1;
    return 0;
}

uint8_t RefreshPlanner::PartialCost(const SceneModel& a, const SceneModel& b) {
    // Full-card flashcard flip or shelf/unit hero change redraws a large high-contrast illustration.
    if (a.kind == SceneKind::Game && b.kind == SceneKind::Game &&
        a.game.sound == kSoundEnglish && b.game.sound == kSoundEnglish &&
        a.game.sd == b.game.sd) {
        if ((a.game.sd == 0 || a.game.sd == 1 || a.game.sd == 2) &&
            (a.game.sa != b.game.sa || a.game.sb != b.game.sb)) {
            return kHeavyPartialCost;
        }
    }
    return 1;
}

bool RefreshPlanner::TouchesRail(const SceneModel& a, const SceneModel& b) {
    return a.home_selection != b.home_selection ||
           a.home_wish_ready != b.home_wish_ready ||
           a.game.RailDiffers(b.game) ||  // game answer cards share the rail budget
           a.care.RailDiffers(b.care);    // so do the V8 care cards
}

bool RefreshPlanner::TouchesPet(const SceneModel& a, const SceneModel& b) {
    return a.emotion != b.emotion || a.pose != b.pose || a.book_page != b.book_page ||
           a.parent != b.parent ||  // parent menu rows share the pet budget
           a.game.QuestionDiffers(b.game) ||  // so does the game question area
           a.care.TopDiffers(b.care) ||       // and the V8 care picture
           a.look != b.look ||                // and the V8 home look (clothes, needs)
           a.hint != b.hint ||                // V10 action guide badge above the rail
           a.guide_emphasis != b.guide_emphasis ||
           a.guide_frame != b.guide_frame ||
           a.weather_icon != b.weather_icon ||
           a.weather_temp_c != b.weather_temp_c ||
           a.unread_mail != b.unread_mail;
}

bool RefreshPlanner::TouchesStatus(const SceneModel& a, const SceneModel& b) {
    return a.status != b.status;
}

RefreshMode RefreshPlanner::Plan(const SceneModel& next) const {
    if (!has_shown_ || next.kind != shown_.kind) return RefreshMode::Full;
    // Book pages are content: always the clean full waveform.
    if (next.kind == SceneKind::Reader) return RefreshMode::Full;
    // V9 bookshelf: moving the ring is partial, the next row of covers is clean.
    if (next.kind == SceneKind::Shelf && next.shelf.first != shown_.shelf.first)
        return RefreshMode::Full;
    // Major Game sub-mode transitions (Menu <-> English deck <-> active Quiz/Sound)
    // start from a ghost-free clean panel.
    if (next.kind == SceneKind::Game && GameSubmode(shown_.game) != GameSubmode(next.game))
        return RefreshMode::Full;
    if (TouchesRail(shown_, next) && rail_ >= hard_) return RefreshMode::Full;
    if (TouchesPet(shown_, next) && pet_ >= hard_) return RefreshMode::Full;
    if (TouchesStatus(shown_, next) && status_ >= status_hard_) return RefreshMode::Full;
    return RefreshMode::Partial;
}

void RefreshPlanner::Completed(const SceneModel& shown, RefreshMode mode, bool success) {
    if (!success) {
        // Panel contents are unknown after a failed update.
        has_shown_ = false;
        rail_ = pet_ = status_ = 0;
        return;
    }
    if (mode == RefreshMode::Full) {
        rail_ = pet_ = status_ = 0;
    } else if (has_shown_) {
        const uint8_t cost = PartialCost(shown_, shown);
        if (TouchesRail(shown_, shown))
            rail_ = static_cast<uint8_t>(std::min<unsigned>(UINT8_MAX, rail_ + cost));
        if (TouchesPet(shown_, shown))
            pet_ = static_cast<uint8_t>(std::min<unsigned>(UINT8_MAX, pet_ + cost));
        if (TouchesStatus(shown_, shown) && status_ < UINT8_MAX) ++status_;
    }
    has_shown_ = true;
    shown_ = shown;
}

bool RefreshPlanner::NeedsCleanup() const {
    return has_shown_ && (rail_ >= soft_ || pet_ >= soft_ || status_ >= status_soft_);
}

}  // namespace kid_app
