#pragma once

#include <cstdint>

namespace kid_app {

enum class PilotCourse : uint8_t { Boot, PostOffice, AnimalSounds, PictureCount, Builtin };
constexpr uint8_t kPilotCourseCount = 3;

constexpr uint8_t PilotCourseBit(PilotCourse course) {
    const auto slot = static_cast<uint8_t>(course);
    return slot >= 1 && slot <= kPilotCourseCount
        ? static_cast<uint8_t>(1u << (slot - 1)) : 0;
}

}  // namespace kid_app
