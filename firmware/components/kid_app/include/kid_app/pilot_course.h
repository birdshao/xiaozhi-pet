#pragma once

#include <cstdint>

namespace kid_app {

enum class PilotCourse : uint8_t {
    Boot,
    PostOffice,
    AnimalSounds,
    PictureCount,
    ShapesStars,
    SizeCompare,
    CountPlus,
    AnimalHabits,
    BlockTower,
    GoodHabits,
    Builtin,
};
constexpr uint8_t kPilotCourseCount = 9;

constexpr uint16_t PilotCourseBit(PilotCourse course) {
    const auto slot = static_cast<uint8_t>(course);
    return slot >= 1 && slot <= kPilotCourseCount
        ? static_cast<uint16_t>(1u << (slot - 1)) : 0;
}

constexpr uint16_t kAllPilotCoursesMask =
    static_cast<uint16_t>((1u << kPilotCourseCount) - 1u);

}  // namespace kid_app
