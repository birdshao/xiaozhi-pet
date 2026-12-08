#include "kid_app/epd_window.h"

#include <array>
#include <cassert>
#include <cstddef>
#include <cstdint>
#include <iostream>
#include <vector>

using namespace kid_app;

namespace {

using Frame = std::array<uint8_t, MonoFrame::kSize>;

void AssertWindow(const EpdWindow& window, int x_begin_byte, int x_end_byte,
                  int y_begin, int y_end) {
    assert(!window.Empty());
    assert(window.x_begin_byte == x_begin_byte);
    assert(window.x_end_byte == x_end_byte);
    assert(window.y_begin == y_begin);
    assert(window.y_end == y_end);
    assert(window.RowBytes() == x_end_byte - x_begin_byte);
    assert(window.PayloadBytes() == static_cast<size_t>(x_end_byte - x_begin_byte)
                                       * (y_end - y_begin));
}

// Model the 0x01 address counter in pixel units as each byte is written.
void ApplyWindow(Frame& image, const Ssd1677RamWindow& window,
                 const std::vector<uint8_t>& payload) {
    int x = window.x_start;
    int y = window.y_start;
    for (uint8_t value : payload) {
        assert(y >= window.y_end);
        const int row = MonoFrame::kHeight - 1 - y;
        image[row * MonoFrame::kStride + x / 8] = value;
        x += 8;
        if (x > window.x_end) {
            x = window.x_start;
            --y;
        }
    }
    assert(x == window.x_start && y == window.y_end - 1);
}

uint32_t RandomWord(uint32_t& state) {
    state ^= state << 13;
    state ^= state >> 17;
    state ^= state << 5;
    return state;
}

void CheckRandomTransfers() {
    uint32_t random = 0x1677A53Du;
    Frame before{};
    for (auto& byte : before) byte = static_cast<uint8_t>(RandomWord(random));
    // Exercise row order, byte alignment, sparse interiors and boundary pixels
    // against a complete framebuffer comparison rather than duplicating bounds logic.
    for (int trial = 0; trial < 1200; ++trial) {
        Frame after = before;
        const int changes = 1 + RandomWord(random) % 40;
        for (int change = 0; change < changes; ++change) {
            size_t position = RandomWord(random) % MonoFrame::kSize;
            if (trial % 4 == 0) position = 0;
            if (trial % 4 == 1) position = MonoFrame::kSize - 1;
            after[position] ^= static_cast<uint8_t>(1u << (RandomWord(random) % 8));
        }
        const auto window = ChangedEpdWindow(before.data(), after.data());
        if (window.Empty()) {
            assert(before == after);
            continue;
        }
        assert(window.x_begin_byte >= 0 && window.x_end_byte <= MonoFrame::kStride);
        assert(window.y_begin >= 0 && window.y_end <= MonoFrame::kHeight);
        std::vector<uint8_t> packed(window.PayloadBytes() + 2, 0x5A);
        PackEpdWindow(after.data(), window, packed.data() + 1);
        assert(packed.front() == 0x5A && packed.back() == 0x5A);
        const std::vector<uint8_t> payload(packed.begin() + 1, packed.end() - 1);
        Frame actual = before;
        ApplyWindow(actual, ToSsd1677RamWindow(window), payload);
        assert(actual == after);
        const auto reverse = ChangedEpdWindow(after.data(), before.data());
        std::vector<uint8_t> restore(reverse.PayloadBytes());
        PackEpdWindow(before.data(), reverse, restore.data());
        ApplyWindow(actual, ToSsd1677RamWindow(reverse), restore);
        assert(actual == before);
        before = after;
    }
}

void CheckInPlaceBufferReuseSequence() {
    // Model ShowPetHomeWindow's single-buffer flow across consecutive scene updates:
    // compare previous full buffer vs next, pack into buffer in place, apply window
    // to simulated panel RAM, then restore buffer = next for the following delta.
    Frame panel{};
    panel.fill(0xff);
    Frame buffer = panel;
    auto step = [&](const Frame& next, bool expect_empty, bool expect_cropped) {
        const auto win = ChangedEpdWindow(buffer.data(), next.data());
        assert(win.Empty() == expect_empty);
        if (win.Empty()) {
            assert(panel == next);
            return;
        }
        constexpr size_t kMaxWindowBytes = MonoFrame::kSize * 3 / 4;
        const bool cropped = win.PayloadBytes() <= kMaxWindowBytes;
        assert(cropped == expect_cropped);
        const auto tx_win = cropped ? win : kFullEpdWindow;
        if (cropped) PackEpdWindow(next.data(), tx_win, buffer.data());
        const uint8_t* payload = cropped ? buffer.data() : next.data();
        const std::vector<uint8_t> wire(payload, payload + tx_win.PayloadBytes());
        ApplyWindow(panel, ToSsd1677RamWindow(tx_win), wire);
        buffer = next;
        assert(panel == next);
        assert(buffer == next);
    };

    // 1. Small rail/ring highlight change (cropped window).
    Frame f1 = panel;
    for (int y = 300; y < 380; ++y)
        for (int xb = 10; xb < 30; ++xb) f1[y * MonoFrame::kStride + xb] = 0xAA;
    step(f1, /*expect_empty=*/false, /*expect_cropped=*/true);

    // 2. Identical frame (empty window no-op).
    step(f1, /*expect_empty=*/true, /*expect_cropped=*/true);

    // 3. Second disjoint small change (e.g. expression or card update) verifying
    //    buffer held the full restored frame from step 1.
    Frame f2 = f1;
    for (int y = 80; y < 160; ++y)
        for (int xb = 40; xb < 70; ++xb) f2[y * MonoFrame::kStride + xb] = 0x55;
    step(f2, /*expect_empty=*/false, /*expect_cropped=*/true);

    // 4. Large full-screen change (> 75% threshold -> full window partial).
    Frame f3 = f2;
    for (auto& byte : f3) byte ^= 0xFF;
    step(f3, /*expect_empty=*/false, /*expect_cropped=*/false);
}

}  // namespace

int main() {
    constexpr auto full = ToSsd1677RamWindow(kFullEpdWindow);
    static_assert(full.x_start == 0 && full.x_end == 799);
    static_assert(full.y_start == 479 && full.y_end == 0);
    static_assert(kFullEpdWindow.PayloadBytes() == MonoFrame::kSize);

    Frame original{};
    original.fill(0xff);
    Frame next = original;
    const auto unchanged = ChangedEpdWindow(original.data(), next.data());
    assert(unchanged.Empty() && unchanged.PayloadBytes() == 0);
    uint8_t untouched = 0x5a;
    PackEpdWindow(next.data(), unchanged, &untouched);
    assert(untouched == 0x5a);

    next.front() = 0x7f;
    const auto first = ChangedEpdWindow(original.data(), next.data());
    AssertWindow(first, 0, 1, 0, 1);
    const auto first_ram = ToSsd1677RamWindow(first);
    assert(first_ram.x_start == 0 && first_ram.x_end == 7);
    assert(first_ram.y_start == 479 && first_ram.y_end == 479);

    next = original;
    next.back() = 0xfe;
    const auto last = ChangedEpdWindow(original.data(), next.data());
    AssertWindow(last, 99, 100, 479, 480);
    const auto last_ram = ToSsd1677RamWindow(last);
    assert(last_ram.x_start == 792 && last_ram.x_end == 799);
    assert(last_ram.y_start == 0 && last_ram.y_end == 0);

    next = original;
    next[123 * MonoFrame::kStride + 36] = 0xfe;
    next[123 * MonoFrame::kStride + 37] = 0x7f;
    const auto across_bytes = ChangedEpdWindow(original.data(), next.data());
    AssertWindow(across_bytes, 36, 38, 123, 124);

    // Two separated changes enclose a row with no changes. The packed
    // transfer must include that row and retain its previous byte values.
    original[82 * MonoFrame::kStride + 31] = 0xa6;
    next = original;
    next[81 * MonoFrame::kStride + 32] = 0x4e;
    next[83 * MonoFrame::kStride + 30] = 0x19;
    const auto window = ChangedEpdWindow(original.data(), next.data());
    AssertWindow(window, 30, 33, 81, 84);
    const auto ram = ToSsd1677RamWindow(window);
    assert(ram.x_start == 240 && ram.x_end == 263);
    assert(ram.y_start == 398 && ram.y_end == 396);
    std::vector<uint8_t> payload(window.PayloadBytes());
    PackEpdWindow(next.data(), window, payload.data());
    const std::vector<uint8_t> expected{
        0xff, 0xff, 0x4e,
        0xff, 0xa6, 0xff,
        0x19, 0xff, 0xff,
    };
    assert(payload == expected);

    Frame panel = original;
    ApplyWindow(panel, ram, payload);
    assert(panel == next);
    PackEpdWindow(original.data(), window, payload.data());
    ApplyWindow(panel, ram, payload);
    assert(panel == original);

    CheckRandomTransfers();
    CheckInPlaceBufferReuseSequence();
    std::cout << "PASS: SSD1677 window bounds, row order, reversal and 1200 generated transfers\n";
}
