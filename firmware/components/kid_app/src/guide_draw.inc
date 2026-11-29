// V10 child operation hint badges (ActionHint, action_guide.h; icon ids 210..249).
// Included by scene_model.cc inside its anonymous namespace.
//
// Safety invariants:
//   1. Default badge centre is (766, 80) (or (54, 78) on DiaryScene where the
//      diary page frame reaches x = 760), strictly inside [742..790] x [54..106]
//      (or [30..78] x [52..104]).
//   2. y >= 52 > SceneComposer::kStatusBottom (40): ZERO pixels in InStatusBox.
//   3. y <= 106 < SceneComposer::kGameRailTop (296) and < kRailTop (380):
//      never enters card rails, maze/ball/dice boards, or bottom corners.
//   4. Default scene inference never depends on highlight, options[], cursor,
//      ball/maze position, emotion, pose, status or HomeLook, preserving all
//      rail-only and status-only partial refresh invariants.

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
            return ActionHint::DialSelectPress;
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

// Draws one compact 1-bit gesture/key glyph inside [cx - 19, cx + 19] x [cy - 20, cy + 20].
void DrawActionHintGlyph(MonoFrame& f, ActionHint hint, int cx, int cy) {
    switch (hint) {
        case ActionHint::DialSelectPress: {
            // Up/down dial triangles + centre press dot.
            FillTriangle(f, cx, cy - 19, cx - 7, cy - 11, cx + 7, cy - 11);
            FillTriangle(f, cx, cy + 19, cx - 7, cy + 11, cx + 7, cy + 11);
            Ring(f, cx, cy, 8, 8, 2);
            Disk(f, cx, cy, 4);
            break;
        }
        case ActionHint::DialPressHoldBack: {
            // Left: up/down + press dot; right: curved return-back arrow.
            const int lx = cx - 8;
            FillTriangle(f, lx, cy - 17, lx - 6, cy - 10, lx + 6, cy - 10);
            FillTriangle(f, lx, cy + 17, lx - 6, cy + 10, lx + 6, cy + 10);
            Disk(f, lx, cy, 4);
            Arc(f, cx + 6, cy + 1, 9, 10, -80, 110, 3);
            FillTriangle(f, cx + 1, cy - 9, cx + 8, cy - 14, cx + 8, cy - 4);
            break;
        }
        case ActionHint::BootTalk: {
            // Side round key on right + three voice wave arcs to the left.
            FillRoundRect(f, cx + 8, cy - 10, 9, 20, 4);
            Disk(f, cx + 4, cy, 2);
            for (int k = 1; k <= 2; ++k) {
                Arc(f, cx + 6, cy, 7 + k * 6, 8 + k * 6, 135, 225, 3);
            }
            break;
        }
        case ActionHint::HoldDialRecord: {
            // Held solid centre button + concentric hold ring + mic arcs on right.
            Ring(f, cx - 5, cy, 12, 12, 3);
            Disk(f, cx - 5, cy, 7);
            Arc(f, cx + 3, cy, 10, 12, -45, 45, 3);
            Arc(f, cx + 3, cy, 15, 17, -40, 40, 2);
            break;
        }
        case ActionHint::PressToStart: {
            // Downward finger arrow pressing into a target ring.
            Stroke(f, cx, cy - 18, cx, cy - 5, 4);
            FillTriangle(f, cx, cy - 1, cx - 7, cy - 9, cx + 7, cy - 9);
            Ring(f, cx, cy + 7, 11, 8, 3);
            Disk(f, cx, cy + 7, 4);
            break;
        }
        case ActionHint::TiltBoard: {
            // Tilted mini board + left/right tilt arrows.
            Stroke(f, cx - 11, cy - 6, cx + 9, cy - 12, 3);
            Stroke(f, cx + 9, cy - 12, cx + 12, cy + 6, 3);
            Stroke(f, cx + 12, cy + 6, cx - 8, cy + 12, 3);
            Stroke(f, cx - 8, cy + 12, cx - 11, cy - 6, 3);
            FillTriangle(f, cx - 18, cy, cx - 12, cy - 5, cx - 12, cy + 5);
            FillTriangle(f, cx + 18, cy, cx + 12, cy - 5, cx + 12, cy + 5);
            break;
        }
        case ActionHint::ShakeGentle: {
            // Upright mini board + double motion arcs on both sides.
            RoundRectRing(f, cx - 7, cy - 12, 14, 24, 4, 3);
            Disk(f, cx, cy + 6, 2);
            for (int side : {-1, 1}) {
                const int a0 = side < 0 ? 135 : -45;
                const int a1 = side < 0 ? 225 : 45;
                Arc(f, cx + side * 4, cy, 10, 12, a0, a1, 2);
                Arc(f, cx + side * 4, cy, 14, 16, a0, a1, 2);
            }
            break;
        }
        case ActionHint::FlipFaceDown: {
            // Curved flip-over arrow above a solid face-down board.
            Arc(f, cx, cy - 2, 12, 11, 200, 340, 3);
            FillTriangle(f, cx + 13, cy + 1, cx + 7, cy - 6, cx + 16, cy - 6);
            FillRoundRect(f, cx - 13, cy + 6, 26, 9, 3);
            break;
        }
        case ActionHint::FlipFaceUp: {
            // Hollow face-up board with a friendly dot + upward flip arrow below.
            RoundRectRing(f, cx - 13, cy - 15, 26, 11, 3, 3);
            Disk(f, cx, cy - 10, 2);
            Arc(f, cx, cy + 1, 12, 11, 20, 160, 3);
            FillTriangle(f, cx + 13, cy - 2, cx + 7, cy + 5, cx + 16, cy + 5);
            break;
        }
        case ActionHint::MicBlow: {
            // Puffing cheek ring on left + three breeze streams to the right.
            Ring(f, cx - 11, cy, 6, 7, 3);
            Stroke(f, cx - 3, cy - 6, cx + 14, cy - 9, 2);
            Stroke(f, cx - 2, cy, cx + 16, cy, 3);
            Stroke(f, cx - 3, cy + 6, cx + 14, cy + 9, 2);
            Arc(f, cx + 13, cy - 5, 4, 4, -90, 90, 2);
            break;
        }
        case ActionHint::MicClap: {
            // Two angled palms meeting + burst sparkle above.
            Blob(f, cx - 6, cy + 4, 6, 11, 3);
            Blob(f, cx + 6, cy + 4, 6, 11, 3);
            Sparkle(f, cx, cy - 13, 6);
            Stroke(f, cx - 12, cy - 10, cx - 8, cy - 6, 2);
            Stroke(f, cx + 12, cy - 10, cx + 8, cy - 6, 2);
            break;
        }
        case ActionHint::None:
            break;
    }
}

void RenderActionGuideOverlay(MonoFrame& f, const SceneModel& model) {
    const ActionHint hint = EffectiveSceneActionHint(model);
    if (hint == ActionHint::None) return;
    // DiaryScene's page border reaches x = 760, so place its badge in the clear
    // top-left safe pocket (54, 78); every other scene uses (766, 80).
    const bool diary = model.kind == SceneKind::Care && model.care.kind == CareKind::Diary;
    const int cx = diary ? 54 : 766;
    const int cy = diary ? 78 : 80;
    FillRoundRect(f, cx - 21, cy - 23, 43, 47, 10, false);
    if (model.guide_emphasis) {
        FillRoundRect(f, cx - 23, cy - 25, 47, 51, 12, false);
        RoundRectRing(f, cx - 23, cy - 25, 47, 51, 12, 3);
        Sparkle(f, cx - 18, cy - 20, 4);
    }
    DrawActionHintGlyph(f, hint, cx, cy);
}
