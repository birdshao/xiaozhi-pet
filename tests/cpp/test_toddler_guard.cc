#include "kid_app/toddler_guard.h"

#include <cassert>
#include <cstdint>
#include <cstdio>

using kid_app::ToddlerInputGuard;

int main() {
    ToddlerInputGuard guard;

    // Before any transition, short presses are never blocked and no nudge fires.
    assert(!guard.ShouldIgnoreShortPress(0));
    assert(!guard.ShouldIgnoreShortPress(100));
    assert(!guard.IdleNudgeDue(20000, /*toddler_mode=*/true));

    // Transition at t=1000 blocks short press for [1000, 1649], allows at 1650.
    guard.NoteTransition(1000);
    assert(guard.ShouldIgnoreShortPress(1000));
    assert(guard.ShouldIgnoreShortPress(1300));
    assert(guard.ShouldIgnoreShortPress(1649));
    assert(!guard.ShouldIgnoreShortPress(1650));
    // Disabled flag always allows immediately.
    assert(!guard.ShouldIgnoreShortPress(1050, /*enabled=*/false));

    // uint32 wrap-around safety across 0xFFFFFFFF -> 0.
    const uint32_t near_max = 0xFFFFFF00u;
    guard.NoteTransition(near_max);
    assert(guard.ShouldIgnoreShortPress(near_max + 200u));
    assert(guard.ShouldIgnoreShortPress(near_max + 649u));
    assert(!guard.ShouldIgnoreShortPress(near_max + 650u));

    // Idle nudge fires once at 6000 ms (toddler) or 10000 ms (advanced).
    guard.NoteTransition(5000);
    assert(!guard.IdleNudgeDue(10999, true));
    assert(guard.IdleNudgeDue(11000, true));
    assert(!guard.IdleNudgeDue(11000, false));
    assert(guard.IdleNudgeDue(15000, false));
    guard.MarkNudgeSent();
    assert(!guard.IdleNudgeDue(25000, true));

    // Accepted user input resets idle timer and re-arms nudge.
    guard.NoteInput(26000);
    assert(!guard.IdleNudgeDue(31999, true));
    assert(guard.IdleNudgeDue(32000, true));

    // Reset clears everything.
    guard.Reset();
    assert(!guard.ShouldIgnoreShortPress(32000));
    assert(!guard.IdleNudgeDue(50000, true));

    std::printf("test_toddler_guard: ALL PASS\n");
    return 0;
}
