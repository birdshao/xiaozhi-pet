// Pipe adapter for the actual USB update state machine and boot-course reader.
#include "kid_app/game_course_loader.h"
#include "kid_app/sd_update.h"

#include <filesystem>
#include <iostream>
#include <string>

int main(int argc, char** argv) {
    if (argc != 2) return 2;
    const auto root = std::filesystem::absolute(argv[1]).lexically_normal();
    const std::string device = root.generic_string().substr(root.root_name().generic_string().size());
    kid_app::SdUpdate update(root.filename() == "no-card" ? nullptr : device.c_str());
    for (std::string line; std::getline(std::cin, line);) {
        if (line == "BOOT") {
            kid_app::GameCourseLoader loader;
            loader.LoadAtBoot((device + "/games").c_str());
            std::cout << loader.LoadedName() << '\n' << std::flush;
        } else {
            char reply[80];
            update.Handle(line, reply);
            if (reply[0]) std::cout << "I (42) waveshare: interleaved board log\n" << reply << std::flush;
        }
    }
}
