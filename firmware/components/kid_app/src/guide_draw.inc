// V10 child operation hint badges (ActionHint, action_guide.h; icon ids 210..249).
// Included by scene_model.cc inside its anonymous namespace.
//
// Safety invariants:
//   1. Default badge centre is (754, 86) (or (54, 82) on DiaryScene where the
//      diary page frame reaches x = 760), with 56x58 bold gesture glyphs and an
//      optional 68x70 double-ring coaching capsule inside [720..787] x [52..121]
//      (or [20..87] x [48..117] on DiaryScene).
//   2. y >= 48 > SceneComposer::kStatusBottom (40): ZERO pixels in InStatusBox.
//   3. y <= 121 < SceneComposer::kGameRailTop (296) and < kRailTop (380):
//      never enters card rails, maze/ball/dice boards, or bottom corners.
//   4. Round progress dots sit at x = 668 (40 px right of the question card),
//      leaving >= 38 px of clean paper before the badge capsule.

ActionHint DefaultGameActionHint(const GameView& g) {
    if (g.sound == kSoundParrot) {
        return static_cast<ParrotPhase>(g.sa) == ParrotPhase::Playing
                   ? ActionHint::None
                   : ActionHint::HoldDialRecord;
    }
    if (g.sound == kSoundSongs) {
        return static_cast<SongPhase>(g.sa) == SongPhase::NoSongs
                   ? ActionHint::None
                   : ActionHint::DialPressHoldBack;
    }
    if (g.sound == kSoundBrush || g.sound == kSoundWash) {
        return static_cast<RoutinePhase>(g.sa) == RoutinePhase::Ready
                   ? ActionHint::PressToStart
                   : ActionHint::None;
    }
    if (g.sound == kSoundRhythm) {
        return static_cast<RhythmPhase>(g.sa) == RhythmPhase::Listen
                   ? ActionHint::PressToStart
                   : ActionHint::None;
    }
    if (g.sound == kSoundEnglish) {
        return ActionHint::None;
    }
    if (g.motion == 1) return ActionHint::TiltBoard;
    if (g.motion == 2) return g.hidden ? ActionHint::FlipFaceUp : ActionHint::FlipFaceDown;
    if (g.play == 3) return ActionHint::DialSelectPress;
    if (g.play == 4) return ActionHint::TiltBoard;
    if (g.play == 5) {
        const bool waiting_shake =
            g.question_art == static_cast<uint16_t>(PlayArt::ShakeMe) ||
            g.question_art == static_cast<uint16_t>(PlayArt::Tree);
        return waiting_shake ? ActionHint::ShakeGentle : ActionHint::DialSelectPress;
    }
    if (g.play == 6) {
        return g.question_art == static_cast<uint16_t>(PlayArt::Dance)
                   ? ActionHint::ShakeGentle
                   : ActionHint::None;
    }
    if (g.play == 7) return g.night ? ActionHint::FlipFaceUp : ActionHint::FlipFaceDown;
    if (g.question_art == static_cast<uint16_t>(MicArt::Blow)) return ActionHint::MicBlow;
    if (g.question_art == static_cast<uint16_t>(MicArt::Hand)) return ActionHint::MicClap;
    if (g.rounds == 0) return g.option_count > 0 ? ActionHint::DialPressHoldBack : ActionHint::None;
    return ActionHint::DialSelectPress;
}

ActionHint DefaultCareActionHint(const CareView& c) {
    switch (c.kind) {
        case CareKind::Feed:
        case CareKind::Dress:
        case CareKind::Bedsong:
            return ActionHint::DialSelectPress;
        case CareKind::Habit:
            return c.phase ? ActionHint::None : ActionHint::PressToStart;
        case CareKind::Bath:
            if (c.hearts) return ActionHint::None;
            return c.phase == 1 ? ActionHint::FlipFaceDown : ActionHint::ShakeGentle;
        case CareKind::Brush:
            return c.hearts ? ActionHint::None : ActionHint::DialSelectPress;
        case CareKind::Tickle:
            if (c.hearts) return ActionHint::None;
            return c.variant ? ActionHint::DialSelectPress : ActionHint::ShakeGentle;
        case CareKind::Tidy:
        case CareKind::Diary:
            return ActionHint::PressToStart;
        case CareKind::Album:
            return ActionHint::DialPressHoldBack;
        case CareKind::Lull:
        case CareKind::None:
            return ActionHint::None;
    }
    return ActionHint::None;
}

ActionHint EffectiveSceneActionHint(const SceneModel& model) {
    if (model.hint != ActionHint::None) return model.hint;
    if (BookMissingOf(model) != BookMissing::None) return ActionHint::None;
    switch (model.kind) {
        case SceneKind::Home:
            return model.home_selection == 0 ? ActionHint::BootTalk : ActionHint::DialSelectPress;
        case SceneKind::Shelf:
            return model.shelf.count > 0 ? ActionHint::DialPressHoldBack : ActionHint::None;
        case SceneKind::Care:
            return DefaultCareActionHint(model.care);
        case SceneKind::Game:
            return DefaultGameActionHint(model.game);
        case SceneKind::Reader:
        case SceneKind::Sleep:
        case SceneKind::Parent:
            return ActionHint::None;
    }
    return ActionHint::None;
}

// Dedicated rhythm tap cue for RhythmBand::Listen: crossed drumsticks tapping a
// mini snare drum with a beat sparkle, unmistakable from the toothbrush hourglass.
void DrawRhythmTapHintGlyph(MonoFrame& f, int cx, int cy) {
    // Mini snare drum at bottom.
    FillRoundRect(f, cx - 19, cy + 4, 38, 19, 6);
    FillRect(f, cx - 14, cy + 9, 28, 10, false);
    FillEllipse(f, cx, cy + 4, 19, 6, false);
    Ring(f, cx, cy + 4, 19, 6, 3);
    Stroke(f, cx - 10, cy + 10, cx - 4, cy + 18, 2);
    Stroke(f, cx - 4, cy + 18, cx + 4, cy + 10, 2);
    Stroke(f, cx + 4, cy + 10, cx + 10, cy + 18, 2);
    // Twin drumsticks striking down from both sides + beat sparkle.
    Stroke(f, cx - 23, cy - 20, cx - 5, cy - 3, 4);
    Disk(f, cx - 4, cy - 2, 4);
    Stroke(f, cx + 23, cy - 20, cx + 5, cy - 3, 4);
    Disk(f, cx + 4, cy - 2, 4);
    Sparkle(f, cx, cy - 19, 6);
}

// Draws one bold, child-legible 1-bit gesture/key glyph (~56x58 visual footprint,
// strokes strictly inside [cx - 26, cx + 26] x [cy - 27, cy + 27]).
// frame == 1 renders the 2nd coaching animation posture without leaving the box.
void DrawActionHintGlyph(MonoFrame& f, ActionHint hint, int cx, int cy, uint8_t frame = 0) {
    const bool f1 = frame != 0;
    switch (hint) {
        case ActionHint::DialSelectPress: {
            // Bold up/down dial triangles + thick dial ring + solid centre press dot.
            const int dy = f1 ? 2 : 0;
            FillTriangle(f, cx, cy - 26 + dy, cx - 10, cy - 15 + dy, cx + 10, cy - 15 + dy);
            FillTriangle(f, cx, cy + 26 - dy, cx - 10, cy + 15 - dy, cx + 10, cy + 15 - dy);
            Ring(f, cx, cy, f1 ? 12 : 11, f1 ? 12 : 11, 4);
            Disk(f, cx, cy, f1 ? 7 : 5);
            break;
        }
        case ActionHint::DialPressHoldBack: {
            // Left: bold up/down + centre dot; right: thick curved return-back arrow.
            const int lx = cx - 11;
            const int dy = f1 ? 2 : 0;
            FillTriangle(f, lx, cy - 24 + dy, lx - 8, cy - 14 + dy, lx + 8, cy - 14 + dy);
            FillTriangle(f, lx, cy + 24 - dy, lx - 8, cy + 14 - dy, lx + 8, cy + 14 - dy);
            Ring(f, lx, cy, 9, 9, 3);
            Disk(f, lx, cy, f1 ? 5 : 3);
            Arc(f, cx + 8, cy + 2, 13, 15, -82, 115, 5);
            FillTriangle(f, cx + 1, cy - 13, cx + 11, cy - 20, cx + 11, cy - 6);
            break;
        }
        case ActionHint::BootTalk: {
            // Device right-edge contour + raised side BOOT button + three bold voice wave arcs.
            Stroke(f, cx + 22, cy - 22, cx + 22, cy + 22, 4);
            FillRoundRect(f, cx + (f1 ? 12 : 10), cy - 13, 12, 26, 6);
            Disk(f, cx + (f1 ? 17 : 15), cy, 2, false);
            for (int k = 0; k < 3; ++k) {
                Arc(f, cx + 8, cy, 11 + k * 8 + (f1 ? 2 : 0), 12 + k * 8 + (f1 ? 2 : 0),
                    135, 225, 4);
            }
            break;
        }
        case ActionHint::HoldDialRecord: {
            // Held solid centre button + bold outer hold ring + mic voice waves on right.
            Ring(f, cx - 7, cy, f1 ? 17 : 16, f1 ? 17 : 16, 4);
            Disk(f, cx - 7, cy, f1 ? 11 : 9);
            Arc(f, cx + 3, cy, 15 + (f1 ? 2 : 0), 18 + (f1 ? 2 : 0), -45, 45, 4);
            Arc(f, cx + 3, cy, 21 + (f1 ? 2 : 0), 24 + (f1 ? 2 : 0), -40, 40, 4);
            break;
        }
        case ActionHint::PressToStart: {
            // Chunky downward finger/arrow pressing into a target button ring.
            const int dy = f1 ? 4 : 0;
            Stroke(f, cx, cy - 25 + dy, cx, cy - 7 + dy, 6);
            FillTriangle(f, cx, cy + dy, cx - 11, cy - 12 + dy, cx + 11, cy - 12 + dy);
            Ring(f, cx, cy + 11, 16, 11, 4);
            Disk(f, cx, cy + 11, f1 ? 7 : 5);
            break;
        }
        case ActionHint::TiltBoard: {
            // Bold tilted mini board alternating tilt angle + chunky left/right tilt arrows.
            if (!f1) {
                Stroke(f, cx - 14, cy - 8, cx + 11, cy - 15, 4);
                Stroke(f, cx + 11, cy - 15, cx + 15, cy + 8, 4);
                Stroke(f, cx + 15, cy + 8, cx - 10, cy + 15, 4);
                Stroke(f, cx - 10, cy + 15, cx - 14, cy - 8, 4);
            } else {
                Stroke(f, cx - 11, cy - 15, cx + 14, cy - 8, 4);
                Stroke(f, cx + 14, cy - 8, cx + 10, cy + 15, 4);
                Stroke(f, cx + 10, cy + 15, cx - 15, cy + 8, 4);
                Stroke(f, cx - 15, cy + 8, cx - 11, cy - 15, 4);
            }
            Disk(f, cx + (f1 ? -1 : 1), cy, 3);
            FillTriangle(f, cx - 26, cy + 1, cx - 17, cy - 7, cx - 17, cy + 9);
            FillTriangle(f, cx + 26, cy - 1, cx + 17, cy - 9, cx + 17, cy + 7);
            break;
        }
        case ActionHint::ShakeGentle: {
            // Bold upright mini board oscillating horizontally + double motion arcs.
            const int dx = f1 ? 3 : 0;
            RoundRectRing(f, cx - 10 + dx, cy - 17, 20, 34, 6, 4);
            Disk(f, cx + dx, cy + 9, 3);
            for (int side : {-1, 1}) {
                const int a0 = side < 0 ? 135 : -45;
                const int a1 = side < 0 ? 225 : 45;
                Arc(f, cx + side * 5, cy, 14 + (f1 ? 2 : 0), 17 + (f1 ? 2 : 0), a0, a1, 4);
                Arc(f, cx + side * 5, cy, 20, 23, a0, a1, 4);
            }
            break;
        }
        case ActionHint::FlipFaceDown: {
            // Thick curved flip-over arrow above a solid face-down board.
            const int dy = f1 ? 3 : 0;
            Arc(f, cx - 1, cy - 4 + dy, 17, 15, 195, 340, 4);
            FillTriangle(f, cx + 18, cy + 1 + dy, cx + 9, cy - 8 + dy, cx + 22, cy - 8 + dy);
            FillRoundRect(f, cx - 19, cy + 8, 38, 13, 5);
            break;
        }
        case ActionHint::FlipFaceUp: {
            // Bold hollow face-up board with screen dot + upward flip arrow below.
            const int dy = f1 ? -3 : 0;
            RoundRectRing(f, cx - 19, cy - 22, 38, 15, 5, 4);
            Disk(f, cx, cy - 15, 3);
            Arc(f, cx - 1, cy + 2 + dy, 17, 15, 20, 165, 4);
            FillTriangle(f, cx + 18, cy - 3 + dy, cx + 9, cy + 6 + dy, cx + 22, cy + 6 + dy);
            break;
        }
        case ActionHint::MicBlow: {
            // Puffing cheek face contour on left + three bold breeze streams to the right.
            const int dx = f1 ? 3 : 0;
            Ring(f, cx - 15, cy, f1 ? 10 : 9, 11, 4);
            Disk(f, cx - 8, cy, 3);
            Stroke(f, cx - 4, cy - 8, cx + 18 + dx, cy - 13, 4);
            Stroke(f, cx - 3, cy, cx + 22 + dx, cy, 4);
            Stroke(f, cx - 4, cy + 8, cx + 18 + dx, cy + 13, 4);
            Arc(f, cx + 17 + dx, cy - 8, 5, 5, -100, 90, 4);
            Arc(f, cx + 17 + dx, cy + 8, 5, 5, -90, 100, 4);
            break;
        }
        case ActionHint::MicClap: {
            // Two plump meeting palms + big burst sparkle above.
            const int sep = f1 ? 5 : 8;
            Blob(f, cx - sep, cy + 6, 9, 15, 4);
            Blob(f, cx + sep, cy + 6, 9, 15, 4);
            Sparkle(f, cx, cy - 17, f1 ? 10 : 8);
            Stroke(f, cx - 17, cy - 14, cx - 11, cy - 8, 4);
            Stroke(f, cx + 17, cy - 14, cx + 11, cy - 8, 4);
            break;
        }
        case ActionHint::None:
            break;
    }
}

struct ActionHintLabelPair {
    const char* line1;
    const char* line2;
};

ActionHintLabelPair ActionHintBoldLabels(ActionHint hint, bool rhythm_listen,
                                         bool single_line_only, bool compact_diary) {
    if (compact_diary && hint == ActionHint::PressToStart) {
        return {"轻按", "开始"};
    }
    if (rhythm_listen) {
        return single_line_only ? ActionHintLabelPair{"敲击跟拍", nullptr}
                                : ActionHintLabelPair{"轻按拨轮", "敲击跟拍"};
    }
    switch (hint) {
        case ActionHint::DialSelectPress:
            return single_line_only ? ActionHintLabelPair{"拨轮选卡", nullptr}
                                    : ActionHintLabelPair{"拨轮选卡", "短按确认"};
        case ActionHint::DialPressHoldBack:
            return single_line_only ? ActionHintLabelPair{"选卡·返回", nullptr}
                                    : ActionHintLabelPair{"拨轮选卡", "长按返回"};
        case ActionHint::BootTalk:
            return single_line_only ? ActionHintLabelPair{"按侧键说", nullptr}
                                    : ActionHintLabelPair{"按住侧键", "开口对话"};
        case ActionHint::HoldDialRecord:
            return single_line_only ? ActionHintLabelPair{"按住说话", nullptr}
                                    : ActionHintLabelPair{"按住拨轮", "说话学舌"};
        case ActionHint::PressToStart:
            return single_line_only ? ActionHintLabelPair{"轻按开始", nullptr}
                                    : ActionHintLabelPair{"轻按拨轮", "立即开始"};
        case ActionHint::TiltBoard:
            return single_line_only ? ActionHintLabelPair{"左右倾斜", nullptr}
                                    : ActionHintLabelPair{"左右倾斜", "操控移动"};
        case ActionHint::ShakeGentle:
            return {"轻轻摇晃", nullptr};
        case ActionHint::FlipFaceDown:
            return {"翻面朝下", nullptr};
        case ActionHint::FlipFaceUp:
            return {"翻回正面", nullptr};
        case ActionHint::MicBlow:
            return {"吹一口气", nullptr};
        case ActionHint::MicClap:
            return {"拍拍小手", nullptr};
        case ActionHint::None:
            break;
    }
    return {nullptr, nullptr};
}

void DrawActionHintLine18(MonoFrame& f, int cx, int y, const char* text) {
    if (!text || *text == '\0') return;
    const int w = MeasureZhTextWidth(text, 1, ZhSize::Medium);
    if (w <= 0) return;
    int x0 = cx - w / 2;
    if (x0 < 6) x0 = 6;
    if (x0 + w > kW - 5) x0 = kW - 5 - w;
    FillRoundRect(f, x0 - 2, y - 1, w + 4, kZhMediumHeight + 1, 3, false);
    DrawZhText(f, x0, y, text, true, 1, ZhSize::Medium);
}

void RenderActionGuideOverlay(MonoFrame& f, const SceneModel& model) {
    const ActionHint hint = EffectiveSceneActionHint(model);
    if (hint == ActionHint::None) return;
    // DiaryScene's page border reaches x = 760, so place its badge in the clear
    // top-left safe pocket (54, 82); ShelfScene uses (754, 80) to stay crisp
    // above the third book cover; every other scene uses (754, 86).
    const bool diary = model.kind == SceneKind::Care && model.care.kind == CareKind::Diary;
    const bool shelf = model.kind == SceneKind::Shelf;
    const int cx = diary ? 54 : 754;
    const int cy = diary ? 82 : (shelf ? 80 : 86);
    FillRoundRect(f, cx - 29, cy - 30, 59, 61, 14, false);
    if (model.guide_emphasis) {
        FillRoundRect(f, cx - 34, cy - 34, 68, 70, 18, false);
        RoundRectRing(f, cx - 34, cy - 34, 68, 70, 18, 4);
        RoundRectRing(f, cx - 29, cy - 29, 58, 60, 14, 2);
        const int sx = (model.guide_frame & 1u) ? (cx + 27) : (cx - 27);
        Disk(f, sx, cy - 27, 7, false);
        Sparkle(f, sx, cy - 27, 6);
    }
    const bool rhythm_listen =
        model.kind == SceneKind::Game &&
        model.game.sound == kSoundRhythm &&
        static_cast<RhythmPhase>(model.game.sa) == RhythmPhase::Listen &&
        (model.hint == ActionHint::None || model.hint == ActionHint::PressToStart);
    if (rhythm_listen) {
        DrawRhythmTapHintGlyph(f, cx, cy);
    } else {
        DrawActionHintGlyph(f, hint, cx, cy, model.guide_emphasis ? model.guide_frame : 0);
    }
    const ActionHintLabelPair labels =
        ActionHintBoldLabels(hint, rhythm_listen, diary || shelf, diary);
    const int label_cx = diary ? 44 : cx;
    const int label_y = diary ? 119 : (shelf ? 117 : 125);
    if (labels.line1) {
        DrawActionHintLine18(f, label_cx, label_y, labels.line1);
    }
    if (labels.line2) {
        DrawActionHintLine18(f, label_cx, label_y + (diary ? 21 : 22), labels.line2);
    }
}
