#include "kid_app/voice_command.h"

#include <cstring>

namespace kid_app {

namespace {
struct Entry {
    const char* name;
    VoiceCommand command;
};
constexpr Entry kCommands[] = {
    {"SLEEP_REQUEST", VoiceCommand::SleepRequest}, {"TELL_TIME", VoiceCommand::TellTime},
    {"TELL_BATTERY", VoiceCommand::TellBattery},   {"PAGE_NEXT", VoiceCommand::PageNext},
    {"OPEN_READER", VoiceCommand::OpenReader},     {"ASK_NEEDS", VoiceCommand::AskNeeds},
    {"OPEN_GAME", VoiceCommand::OpenGame},         {"PLAY_SONG", VoiceCommand::PlaySong},
    {"TELL_JOKE", VoiceCommand::TellJoke},
    {"START_BRUSH", VoiceCommand::StartBrush},     {"START_WASH", VoiceCommand::StartWash},
    {"PAGE_PREV", VoiceCommand::PagePrev},         {"PET_FEED", VoiceCommand::PetFeed},
    {"PET_GROOM", VoiceCommand::PetGroom},         {"GO_HOME", VoiceCommand::GoHome},
    {"OPEN_ENGLISH", VoiceCommand::OpenEnglish},   {"OPEN_HANZI", VoiceCommand::OpenHanzi},
    {"OPEN_POETRY", VoiceCommand::OpenPoetry},     {"OPEN_THINKING", VoiceCommand::OpenThinking},
    {"HANDS_FREE_ON", VoiceCommand::HandsFreeOn},  {"HANDS_FREE_OFF", VoiceCommand::HandsFreeOff},
    {"UI_NEXT", VoiceCommand::UiNext},             {"UI_PREV", VoiceCommand::UiPrev},
    {"UI_CONFIRM", VoiceCommand::UiConfirm},       {"UI_BACK", VoiceCommand::UiBack},
    {"UI_REPEAT", VoiceCommand::UiRepeat},         {"PICK_ONE", VoiceCommand::PickOne},
    {"PICK_TWO", VoiceCommand::PickTwo},           {"PICK_THREE", VoiceCommand::PickThree},
    {"START_QUIZ", VoiceCommand::StartQuiz},       {"OPEN_CARE", VoiceCommand::OpenCare},
    {"PET_BATH", VoiceCommand::PetBath},           {"PET_TICKLE", VoiceCommand::PetTickle},
    {"PET_DRESS", VoiceCommand::PetDress},         {"OPEN_ALBUM", VoiceCommand::OpenAlbum},
    {"OPEN_DIARY", VoiceCommand::OpenDiary},       {"VOL_UP", VoiceCommand::VolUp},
    {"VOL_DOWN", VoiceCommand::VolDown},           {"CANCEL_SLEEP", VoiceCommand::CancelSleep},
    {"STOP_TALK", VoiceCommand::StopTalk},
    {"PICK_FOUR", VoiceCommand::PickFour},         {"PICK_FIVE", VoiceCommand::PickFive},
    {"PICK_SIX", VoiceCommand::PickSix},
    {"OPEN_TODAY", VoiceCommand::OpenToday},       {"OPEN_MOVE", VoiceCommand::OpenMove},
    {"OPEN_SOUND", VoiceCommand::OpenSound},       {"PLAY_GUESS", VoiceCommand::PlayGuess},
    {"PLAY_GUESS_CAR", VoiceCommand::PlayGuessCar}, {"PLAY_GUESS_MUS", VoiceCommand::PlayGuessMus},
    {"PLAY_GUESS_HOM", VoiceCommand::PlayGuessHom}, {"OPEN_RHYTHM", VoiceCommand::OpenRhythm},
    {"OPEN_PARROT", VoiceCommand::OpenParrot},     {"PLAY_CANDLE", VoiceCommand::PlayCandle},
    {"PLAY_CLAP", VoiceCommand::PlayClap},         {"PLAY_BALL", VoiceCommand::PlayBall},
    {"PLAY_PEEK", VoiceCommand::PlayPeek},         {"PLAY_MAZE", VoiceCommand::PlayMaze},
    {"PLAY_STATUE", VoiceCommand::PlayStatue},     {"PLAY_TREE", VoiceCommand::PlayTree},
    {"PLAY_DICE", VoiceCommand::PlayDice},         {"PLAY_DAYNIGHT", VoiceCommand::PlayDaynight},
    {"COURSE_COUNT", VoiceCommand::CourseCount},   {"COURSE_COMPARE", VoiceCommand::CourseCompare},
    {"COURSE_ADDSUB", VoiceCommand::CourseAddsub}, {"COURSE_PATTERN", VoiceCommand::CoursePattern},
    {"COURSE_SEQ", VoiceCommand::CourseSeq},       {"COURSE_ODD", VoiceCommand::CourseOdd},
    {"COURSE_CLASS", VoiceCommand::CourseClass},   {"COURSE_SIZE", VoiceCommand::CourseSize},
    {"COURSE_SHAPE", VoiceCommand::CourseShape},   {"COURSE_HALF", VoiceCommand::CourseHalf},
    {"COURSE_SHADOW", VoiceCommand::CourseShadow}, {"COURSE_WHERE", VoiceCommand::CourseWhere},
    {"COURSE_LR", VoiceCommand::CourseLr},         {"COURSE_DIFF", VoiceCommand::CourseDiff},
    {"COURSE_MEM", VoiceCommand::CourseMem},       {"COURSE_MEM_SIX", VoiceCommand::CourseMem6},
    {"COURSE_BABY", VoiceCommand::CourseBaby},     {"COURSE_CLOCK", VoiceCommand::CourseClock},
    {"COURSE_WEATH", VoiceCommand::CourseWeath},   {"COURSE_EMOT", VoiceCommand::CourseEmot},
    {"COURSE_SAFE", VoiceCommand::CourseSafe},     {"COURSE_QUIZ", VoiceCommand::CourseQuiz},
    {"ENG_ANIMALS", VoiceCommand::EngAnimals},     {"ENG_FRUITS", VoiceCommand::EngFruits},
    {"ENG_FOOD", VoiceCommand::EngFood},           {"ENG_VEHICLES", VoiceCommand::EngVehicles},
    {"ENG_BODY", VoiceCommand::EngBody},           {"ENG_CLOTHES", VoiceCommand::EngClothes},
    {"ENG_DAILY", VoiceCommand::EngDaily},         {"ENG_NATURE", VoiceCommand::EngNature},
    {"ENG_COLORS", VoiceCommand::EngColors},       {"ENG_NUMBERS", VoiceCommand::EngNumbers},
    {"ENG_ACTIONS", VoiceCommand::EngActions},     {"ENG_FEELINGS", VoiceCommand::EngFeelings},
    {"ENG_SCHOOL", VoiceCommand::EngSchool},       {"ENG_SPORTS", VoiceCommand::EngSports},
    {"ENG_FAMILY", VoiceCommand::EngFamily}};

// self.pet.request whitelist = intent.py ACTIONS (contract-tested).
constexpr const char* kRequestActions[] = {
    "SLEEP_REQUEST", "PAGE_NEXT", "PAGE_PREV", "OPEN_READER", "OPEN_GAME",
    "PET_FEED", "PET_GROOM", "GO_HOME", "ASK_NEEDS", "PLAY_SONG",
    "TELL_JOKE", "START_BRUSH", "START_WASH", "OPEN_ENGLISH",
    "OPEN_HANZI", "OPEN_POETRY", "OPEN_THINKING",
    "HANDS_FREE_ON", "HANDS_FREE_OFF",
    "UI_NEXT", "UI_PREV", "UI_CONFIRM", "UI_BACK", "UI_REPEAT",
    "PICK_ONE", "PICK_TWO", "PICK_THREE", "PICK_FOUR", "PICK_FIVE", "PICK_SIX",
    "START_QUIZ",
    "OPEN_CARE", "PET_BATH", "PET_TICKLE", "PET_DRESS", "OPEN_ALBUM", "OPEN_DIARY",
    "VOL_UP", "VOL_DOWN", "CANCEL_SLEEP", "STOP_TALK",
    "OPEN_TODAY", "OPEN_MOVE", "OPEN_SOUND",
    "PLAY_GUESS", "PLAY_GUESS_CAR", "PLAY_GUESS_MUS", "PLAY_GUESS_HOM",
    "OPEN_RHYTHM", "OPEN_PARROT", "PLAY_CANDLE", "PLAY_CLAP",
    "PLAY_BALL", "PLAY_PEEK", "PLAY_MAZE", "PLAY_STATUE", "PLAY_TREE", "PLAY_DICE", "PLAY_DAYNIGHT",
    "COURSE_COUNT", "COURSE_COMPARE", "COURSE_ADDSUB", "COURSE_PATTERN", "COURSE_SEQ",
    "COURSE_ODD", "COURSE_CLASS", "COURSE_SIZE", "COURSE_SHAPE", "COURSE_HALF",
    "COURSE_SHADOW", "COURSE_WHERE", "COURSE_LR", "COURSE_DIFF", "COURSE_MEM", "COURSE_MEM_SIX",
    "COURSE_BABY", "COURSE_CLOCK", "COURSE_WEATH", "COURSE_EMOT", "COURSE_SAFE", "COURSE_QUIZ",
    "ENG_ANIMALS", "ENG_FRUITS", "ENG_FOOD", "ENG_VEHICLES", "ENG_BODY", "ENG_CLOTHES",
    "ENG_DAILY", "ENG_NATURE", "ENG_COLORS", "ENG_NUMBERS", "ENG_ACTIONS", "ENG_FEELINGS",
    "ENG_SCHOOL", "ENG_SPORTS", "ENG_FAMILY"};
static_assert(sizeof(kRequestActions) / sizeof(kRequestActions[0]) == kVoiceRequestActionCount,
              "self.pet.request whitelist size");

// Index = code; 0 is "pending" (no answer yet / unknown token).
constexpr const char* kResults[] = {
    "pending", "done", "deferred", "unknown", "off", "parent", "already", "ignored", "busy",
    "not_in_reader", "quiet", "no_clock", "no_battery", "low_battery", "rejected", "no_book",
    "expired"};

VoiceDecision Done(VoiceAction action) {
    VoiceDecision d;
    d.action = action;
    d.result = "done";
    return d;
}
VoiceDecision Proposed(VoiceProposal proposal) {
    VoiceDecision d;
    d.proposal = proposal;
    d.result = "done";
    return d;
}
VoiceDecision Refused(VoiceHint hint, const char* result) {
    VoiceDecision d;
    d.hint = hint;
    d.result = result;
    return d;
}
VoiceDecision Ignored(const char* result) {
    VoiceDecision d;
    d.result = result;
    return d;
}
// A proposal that opens a screen activity: deferred while XiaoZhi talks,
// unless V25 Voice-Overlay preserves active screens during continuous chat.
VoiceDecision Screen(VoiceProposal proposal, const VoiceContext& c) {
    VoiceDecision d = Proposed(proposal);
    if (c.chat_active && !c.voice_overlay) {
        d.after_chat = true;
        d.result = "deferred";
    }
    return d;
}
// Mic-exclusive activities (parrot/candle/clap) MUST defer until chat ends even in Voice-Overlay.
VoiceDecision MicScreen(VoiceProposal proposal, const VoiceContext& c) {
    VoiceDecision d = Proposed(proposal);
    if (c.chat_active) {
        d.after_chat = true;
        d.result = "deferred";
    }
    return d;
}
}  // namespace

VoiceCommand ParseVoiceCommand(const char* name) {
    if (!name) return VoiceCommand::Unknown;
    for (const auto& entry : kCommands)
        if (std::strcmp(name, entry.name) == 0) return entry.command;
    return VoiceCommand::Unknown;
}

bool IsVoiceRequestAction(const char* name) {
    if (!name) return false;
    for (const char* allowed : kRequestActions)
        if (std::strcmp(name, allowed) == 0) return true;
    return false;
}

uint8_t VoiceResultCode(const char* token) {
    if (!token) return 0;
    for (size_t i = 1; i < sizeof(kResults) / sizeof(kResults[0]); ++i)
        if (std::strcmp(token, kResults[i]) == 0) return static_cast<uint8_t>(i);
    return 0;
}

const char* VoiceResultName(uint8_t code) {
    return code < sizeof(kResults) / sizeof(kResults[0]) ? kResults[code] : kResults[0];
}

const char* VoiceCommandName(VoiceCommand command) {
    for (const auto& entry : kCommands)
        if (entry.command == command) return entry.name;
    return "UNKNOWN";
}

const char* VoiceActionName(VoiceAction action) {
    switch (action) {
        case VoiceAction::None: return "none";
        case VoiceAction::BeginSleep: return "sleep";
        case VoiceAction::ShowTime: return "time";
        case VoiceAction::ShowBattery: return "battery";
        case VoiceAction::PageNext: return "page_next";
        case VoiceAction::OpenReader: return "open_reader";
        case VoiceAction::PagePrev: return "page_prev";
        case VoiceAction::GoHome: return "go_home";
        case VoiceAction::EnableHandsFree: return "hands_free_on";
        case VoiceAction::DisableHandsFree: return "hands_free_off";
        case VoiceAction::UiNext: return "ui_next";
        case VoiceAction::UiPrev: return "ui_prev";
        case VoiceAction::UiConfirm: return "ui_confirm";
        case VoiceAction::UiBack: return "ui_back";
        case VoiceAction::UiRepeat: return "ui_repeat";
        case VoiceAction::PickOne: return "pick_one";
        case VoiceAction::PickTwo: return "pick_two";
        case VoiceAction::PickThree: return "pick_three";
        case VoiceAction::PickFour: return "pick_four";
        case VoiceAction::PickFive: return "pick_five";
        case VoiceAction::PickSix: return "pick_six";
        case VoiceAction::StartQuiz: return "start_quiz";
        case VoiceAction::VolUp: return "vol_up";
        case VoiceAction::VolDown: return "vol_down";
        case VoiceAction::CancelSleep: return "cancel_sleep";
        case VoiceAction::StopTalk: return "stop_talk";
    }
    return "none";
}

const char* VoiceHintName(VoiceHint hint) {
    switch (hint) {
        case VoiceHint::None: return "none";
        case VoiceHint::NotInReader: return "not_in_reader";
        case VoiceHint::Busy: return "busy";
        case VoiceHint::QuietHours: return "quiet";
        case VoiceHint::ClockUnknown: return "no_clock";
        case VoiceHint::BatteryUnknown: return "no_battery";
        case VoiceHint::LowBattery: return "low_battery";
    }
    return "none";
}

const char* VoiceProposalName(VoiceProposal proposal) {
    switch (proposal) {
        case VoiceProposal::None: return "none";
        case VoiceProposal::AskNeeds: return "ask_needs";
        case VoiceProposal::OpenGame: return "open_game";
        case VoiceProposal::PlaySong: return "play_song";
        case VoiceProposal::TellJoke: return "tell_joke";
        case VoiceProposal::StartBrush: return "start_brush";
        case VoiceProposal::StartWash: return "start_wash";
        case VoiceProposal::CareFeed: return "care_feed";
        case VoiceProposal::Groom: return "groom";
        case VoiceProposal::OpenEnglish: return "open_english";
        case VoiceProposal::OpenHanzi: return "open_hanzi";
        case VoiceProposal::OpenPoetry: return "open_poetry";
        case VoiceProposal::OpenThinking: return "open_thinking";
        case VoiceProposal::OpenCare: return "open_care";
        case VoiceProposal::CareBath: return "care_bath";
        case VoiceProposal::CareTickle: return "care_tickle";
        case VoiceProposal::CareDress: return "care_dress";
        case VoiceProposal::OpenAlbum: return "open_album";
        case VoiceProposal::OpenDiary: return "open_diary";
        case VoiceProposal::OpenToday: return "open_today";
        case VoiceProposal::OpenMove: return "open_move";
        case VoiceProposal::OpenSound: return "open_sound";
        case VoiceProposal::PlayGuess: return "play_guess";
        case VoiceProposal::PlayGuessCar: return "play_guess_car";
        case VoiceProposal::PlayGuessMus: return "play_guess_mus";
        case VoiceProposal::PlayGuessHom: return "play_guess_hom";
        case VoiceProposal::OpenRhythm: return "open_rhythm";
        case VoiceProposal::OpenParrot: return "open_parrot";
        case VoiceProposal::PlayCandle: return "play_candle";
        case VoiceProposal::PlayClap: return "play_clap";
        case VoiceProposal::PlayBall: return "play_ball";
        case VoiceProposal::PlayPeek: return "play_peek";
        case VoiceProposal::PlayMaze: return "play_maze";
        case VoiceProposal::PlayStatue: return "play_statue";
        case VoiceProposal::PlayTree: return "play_tree";
        case VoiceProposal::PlayDice: return "play_dice";
        case VoiceProposal::PlayDaynight: return "play_daynight";
        case VoiceProposal::CourseCount: return "course_count";
        case VoiceProposal::CourseCompare: return "course_compare";
        case VoiceProposal::CourseAddsub: return "course_addsub";
        case VoiceProposal::CoursePattern: return "course_pattern";
        case VoiceProposal::CourseSeq: return "course_seq";
        case VoiceProposal::CourseOdd: return "course_odd";
        case VoiceProposal::CourseClass: return "course_class";
        case VoiceProposal::CourseSize: return "course_size";
        case VoiceProposal::CourseShape: return "course_shape";
        case VoiceProposal::CourseHalf: return "course_half";
        case VoiceProposal::CourseShadow: return "course_shadow";
        case VoiceProposal::CourseWhere: return "course_where";
        case VoiceProposal::CourseLr: return "course_lr";
        case VoiceProposal::CourseDiff: return "course_diff";
        case VoiceProposal::CourseMem: return "course_mem";
        case VoiceProposal::CourseMem6: return "course_mem6";
        case VoiceProposal::CourseBaby: return "course_baby";
        case VoiceProposal::CourseClock: return "course_clock";
        case VoiceProposal::CourseWeath: return "course_weath";
        case VoiceProposal::CourseEmot: return "course_emot";
        case VoiceProposal::CourseSafe: return "course_safe";
        case VoiceProposal::CourseQuiz: return "course_quiz";
        case VoiceProposal::EngAnimals: return "eng_animals";
        case VoiceProposal::EngFruits: return "eng_fruits";
        case VoiceProposal::EngFood: return "eng_food";
        case VoiceProposal::EngVehicles: return "eng_vehicles";
        case VoiceProposal::EngBody: return "eng_body";
        case VoiceProposal::EngClothes: return "eng_clothes";
        case VoiceProposal::EngDaily: return "eng_daily";
        case VoiceProposal::EngNature: return "eng_nature";
        case VoiceProposal::EngColors: return "eng_colors";
        case VoiceProposal::EngNumbers: return "eng_numbers";
        case VoiceProposal::EngActions: return "eng_actions";
        case VoiceProposal::EngFeelings: return "eng_feelings";
        case VoiceProposal::EngSchool: return "eng_school";
        case VoiceProposal::EngSports: return "eng_sports";
        case VoiceProposal::EngFamily: return "eng_family";
    }
    return "none";
}

void VoiceDeferral::OnDecision(VoiceCommand command, const VoiceDecision& decision,
                               uint32_t now_ms) {
    if (decision.after_chat) {
        command_ = command;
        at_ms_ = now_ms;
    } else if (std::strcmp(decision.result, "done") == 0) {
        command_ = VoiceCommand::Unknown;
    }
}

VoiceCommand VoiceDeferral::Poll(bool chat_active, uint32_t now_ms, VoiceCommand* expired) {
    if (command_ == VoiceCommand::Unknown) return VoiceCommand::Unknown;
    const VoiceCommand command = command_;
    if (now_ms - at_ms_ > kHoldMs) {
        command_ = VoiceCommand::Unknown;
        if (expired) *expired = command;
        return VoiceCommand::Unknown;
    }
    if (chat_active) return VoiceCommand::Unknown;
    command_ = VoiceCommand::Unknown;
    return command;
}

VoiceDecision DecideVoiceCommand(VoiceCommand command, const VoiceContext& c) {
    if (command == VoiceCommand::Unknown) return Ignored("unknown");
    // With Pet mode off there is no pet; the parent menu takes every input.
    if (c.scene == VoiceScene::Off) return Ignored("off");
    if (c.scene == VoiceScene::Parent) return Ignored("parent");
    if (c.scene == VoiceScene::Sleeping) {
        if (command == VoiceCommand::CancelSleep) return Done(VoiceAction::CancelSleep);
        if (command == VoiceCommand::StopTalk) return Done(VoiceAction::StopTalk);
        return Ignored(command == VoiceCommand::SleepRequest ? "already" : "ignored");
    }

    const bool at_home = c.scene == VoiceScene::Home;
    const bool allow_jump = at_home || c.voice_overlay;
    switch (command) {
        case VoiceCommand::SleepRequest:
            // Bedtime talk is welcome in quiet hours and on a low battery.
            return Done(VoiceAction::BeginSleep);
        case VoiceCommand::CancelSleep:
            return Ignored("already");
        case VoiceCommand::StopTalk:
            return Done(VoiceAction::StopTalk);
        case VoiceCommand::VolUp:
            return Done(VoiceAction::VolUp);
        case VoiceCommand::VolDown:
            return Done(VoiceAction::VolDown);
        case VoiceCommand::UiNext:
            return Done(VoiceAction::UiNext);
        case VoiceCommand::UiPrev:
            return Done(VoiceAction::UiPrev);
        case VoiceCommand::UiConfirm:
            return Done(VoiceAction::UiConfirm);
        case VoiceCommand::UiBack:
            return Done(VoiceAction::UiBack);
        case VoiceCommand::UiRepeat:
            return Done(VoiceAction::UiRepeat);
        case VoiceCommand::PickOne:
            return Done(VoiceAction::PickOne);
        case VoiceCommand::PickTwo:
            return Done(VoiceAction::PickTwo);
        case VoiceCommand::PickThree:
            return Done(VoiceAction::PickThree);
        case VoiceCommand::PickFour:
            return Done(VoiceAction::PickFour);
        case VoiceCommand::PickFive:
            return Done(VoiceAction::PickFive);
        case VoiceCommand::PickSix:
            return Done(VoiceAction::PickSix);
        case VoiceCommand::StartQuiz:
            return Done(VoiceAction::StartQuiz);
        case VoiceCommand::TellTime: {
            if (!at_home) return Refused(VoiceHint::Busy, "busy");
            if (!c.clock_known) return Refused(VoiceHint::ClockUnknown, "no_clock");
            VoiceDecision d = Done(VoiceAction::ShowTime);
            d.silent = c.quiet_hours;
            return d;
        }
        case VoiceCommand::TellBattery: {
            if (!at_home) return Refused(VoiceHint::Busy, "busy");
            if (!c.battery_known) return Refused(VoiceHint::BatteryUnknown, "no_battery");
            VoiceDecision d = Done(VoiceAction::ShowBattery);
            d.silent = c.quiet_hours;
            return d;
        }
        case VoiceCommand::PageNext:
            if (c.scene == VoiceScene::Reader || (c.scene == VoiceScene::Game && c.voice_overlay))
                return Done(VoiceAction::PageNext);
            return Refused(VoiceHint::NotInReader, "not_in_reader");
        case VoiceCommand::OpenReader: {
            if (c.scene == VoiceScene::Reader) return Ignored("already");
            if (c.scene == VoiceScene::Game && !c.voice_overlay)
                return Refused(VoiceHint::Busy, "busy");
            // Quiet hours: reading stays calm at the parent's quiet volume ceiling.
            VoiceDecision d = Done(VoiceAction::OpenReader);
            d.silent = c.quiet_hours;
            return d;
        }
        case VoiceCommand::AskNeeds: {
            if (!allow_jump) return Refused(VoiceHint::Busy, "busy");
            VoiceDecision d = Proposed(VoiceProposal::AskNeeds);
            d.generic = !c.needs_known;
            d.silent = c.quiet_hours;
            return d;
        }
        case VoiceCommand::TellJoke: {
            if (!allow_jump) return Refused(VoiceHint::Busy, "busy");
            VoiceDecision d = Proposed(VoiceProposal::TellJoke);
            d.silent = c.quiet_hours;
            return d;
        }
        case VoiceCommand::OpenGame:
            if (c.scene == VoiceScene::Game && !c.voice_overlay) return Ignored("already");
            if (!allow_jump) return Refused(VoiceHint::Busy, "busy");
            if (c.quiet_hours) return Refused(VoiceHint::QuietHours, "quiet");
            if (c.low_battery) return Refused(VoiceHint::LowBattery, "low_battery");
            return Screen(VoiceProposal::OpenGame, c);
        case VoiceCommand::OpenEnglish:
        case VoiceCommand::OpenHanzi:
        case VoiceCommand::OpenPoetry:
        case VoiceCommand::OpenThinking: {
            if ((c.scene == VoiceScene::Game || c.scene == VoiceScene::Reader) && !c.voice_overlay)
                return Refused(VoiceHint::Busy, "busy");
            if (c.low_battery) return Refused(VoiceHint::LowBattery, "low_battery");
            // Quiet hours: flashcards & calm Thinking Courses open at the parent's quiet ceiling.
            VoiceDecision d = Screen(
                command == VoiceCommand::OpenHanzi      ? VoiceProposal::OpenHanzi
                : command == VoiceCommand::OpenPoetry   ? VoiceProposal::OpenPoetry
                : command == VoiceCommand::OpenThinking ? VoiceProposal::OpenThinking
                                                        : VoiceProposal::OpenEnglish,
                c);
            d.silent = c.quiet_hours;
            return d;
        }
        case VoiceCommand::PlaySong: {
            if (!allow_jump) return Refused(VoiceHint::Busy, "busy");
            if (c.low_battery) return Refused(VoiceHint::LowBattery, "low_battery");
            // Quiet hours: the player opens with lullabies only, at low volume.
            VoiceDecision d = Screen(VoiceProposal::PlaySong, c);
            d.silent = c.quiet_hours;
            return d;
        }
        case VoiceCommand::StartBrush:
        case VoiceCommand::StartWash: {
            if (!allow_jump) return Refused(VoiceHint::Busy, "busy");
            // Routines are display-led: bedtime brushing is normal, so quiet
            // hours only mute the cue sounds. The hourglass refreshes cost
            // power, so a low battery waits for a charge.
            if (c.low_battery) return Refused(VoiceHint::LowBattery, "low_battery");
            VoiceDecision d = Screen(command == VoiceCommand::StartBrush
                                         ? VoiceProposal::StartBrush
                                         : VoiceProposal::StartWash,
                                     c);
            d.silent = c.quiet_hours;
            return d;
        }
        case VoiceCommand::PagePrev:
            if (c.scene == VoiceScene::Reader || (c.scene == VoiceScene::Game && c.voice_overlay))
                return Done(VoiceAction::PagePrev);
            return Refused(VoiceHint::NotInReader, "not_in_reader");
        case VoiceCommand::GoHome:
            // The dial's long press; always allowed (it only ever calms things).
            if (at_home) return Ignored("already");
            return Done(VoiceAction::GoHome);
        case VoiceCommand::PetFeed:
        case VoiceCommand::PetGroom:
        case VoiceCommand::OpenCare:
        case VoiceCommand::PetBath:
        case VoiceCommand::PetTickle:
        case VoiceCommand::PetDress:
        case VoiceCommand::OpenAlbum:
        case VoiceCommand::OpenDiary: {
            if (!allow_jump) return Refused(VoiceHint::Busy, "busy");
            const bool calm_view =
                command == VoiceCommand::OpenAlbum || command == VoiceCommand::OpenDiary;
            if (c.quiet_hours && !calm_view) return Refused(VoiceHint::QuietHours, "quiet");
            if (c.low_battery) return Refused(VoiceHint::LowBattery, "low_battery");
            VoiceProposal prop = VoiceProposal::CareFeed;
            switch (command) {
                case VoiceCommand::PetFeed: prop = VoiceProposal::CareFeed; break;
                case VoiceCommand::PetGroom: prop = VoiceProposal::Groom; break;
                case VoiceCommand::OpenCare: prop = VoiceProposal::OpenCare; break;
                case VoiceCommand::PetBath: prop = VoiceProposal::CareBath; break;
                case VoiceCommand::PetTickle: prop = VoiceProposal::CareTickle; break;
                case VoiceCommand::PetDress: prop = VoiceProposal::CareDress; break;
                case VoiceCommand::OpenAlbum: prop = VoiceProposal::OpenAlbum; break;
                case VoiceCommand::OpenDiary: prop = VoiceProposal::OpenDiary; break;
                default: break;
            }
            VoiceDecision d = Screen(prop, c);
            d.silent = c.quiet_hours;
            return d;
        }
        case VoiceCommand::HandsFreeOn:
            return Done(VoiceAction::EnableHandsFree);
        case VoiceCommand::HandsFreeOff:
            return Done(VoiceAction::DisableHandsFree);
        case VoiceCommand::OpenToday:
        case VoiceCommand::OpenMove:
        case VoiceCommand::OpenSound:
        case VoiceCommand::PlayGuess:
        case VoiceCommand::PlayGuessCar:
        case VoiceCommand::PlayGuessMus:
        case VoiceCommand::PlayGuessHom:
        case VoiceCommand::OpenRhythm:
        case VoiceCommand::PlayBall:
        case VoiceCommand::PlayPeek:
        case VoiceCommand::PlayMaze:
        case VoiceCommand::PlayStatue:
        case VoiceCommand::PlayTree:
        case VoiceCommand::PlayDice:
        case VoiceCommand::PlayDaynight: {
            if (!allow_jump) return Refused(VoiceHint::Busy, "busy");
            if (c.quiet_hours) return Refused(VoiceHint::QuietHours, "quiet");
            if (c.low_battery) return Refused(VoiceHint::LowBattery, "low_battery");
            VoiceProposal prop = VoiceProposal::OpenGame;
            switch (command) {
                case VoiceCommand::OpenToday: prop = VoiceProposal::OpenToday; break;
                case VoiceCommand::OpenMove: prop = VoiceProposal::OpenMove; break;
                case VoiceCommand::OpenSound: prop = VoiceProposal::OpenSound; break;
                case VoiceCommand::PlayGuess: prop = VoiceProposal::PlayGuess; break;
                case VoiceCommand::PlayGuessCar: prop = VoiceProposal::PlayGuessCar; break;
                case VoiceCommand::PlayGuessMus: prop = VoiceProposal::PlayGuessMus; break;
                case VoiceCommand::PlayGuessHom: prop = VoiceProposal::PlayGuessHom; break;
                case VoiceCommand::OpenRhythm: prop = VoiceProposal::OpenRhythm; break;
                case VoiceCommand::PlayBall: prop = VoiceProposal::PlayBall; break;
                case VoiceCommand::PlayPeek: prop = VoiceProposal::PlayPeek; break;
                case VoiceCommand::PlayMaze: prop = VoiceProposal::PlayMaze; break;
                case VoiceCommand::PlayStatue: prop = VoiceProposal::PlayStatue; break;
                case VoiceCommand::PlayTree: prop = VoiceProposal::PlayTree; break;
                case VoiceCommand::PlayDice: prop = VoiceProposal::PlayDice; break;
                case VoiceCommand::PlayDaynight: prop = VoiceProposal::PlayDaynight; break;
                default: break;
            }
            return Screen(prop, c);
        }
        case VoiceCommand::OpenParrot:
        case VoiceCommand::PlayCandle:
        case VoiceCommand::PlayClap: {
            if (!allow_jump) return Refused(VoiceHint::Busy, "busy");
            if (c.quiet_hours) return Refused(VoiceHint::QuietHours, "quiet");
            if (c.low_battery) return Refused(VoiceHint::LowBattery, "low_battery");
            const VoiceProposal prop = command == VoiceCommand::OpenParrot
                                           ? VoiceProposal::OpenParrot
                                           : (command == VoiceCommand::PlayCandle
                                                  ? VoiceProposal::PlayCandle
                                                  : VoiceProposal::PlayClap);
            return MicScreen(prop, c);
        }
        case VoiceCommand::CourseCount:
        case VoiceCommand::CourseCompare:
        case VoiceCommand::CourseAddsub:
        case VoiceCommand::CoursePattern:
        case VoiceCommand::CourseSeq:
        case VoiceCommand::CourseOdd:
        case VoiceCommand::CourseClass:
        case VoiceCommand::CourseSize:
        case VoiceCommand::CourseShape:
        case VoiceCommand::CourseHalf:
        case VoiceCommand::CourseShadow:
        case VoiceCommand::CourseWhere:
        case VoiceCommand::CourseLr:
        case VoiceCommand::CourseDiff:
        case VoiceCommand::CourseMem:
        case VoiceCommand::CourseMem6:
        case VoiceCommand::CourseBaby:
        case VoiceCommand::CourseClock:
        case VoiceCommand::CourseWeath:
        case VoiceCommand::CourseEmot:
        case VoiceCommand::CourseSafe:
        case VoiceCommand::CourseQuiz:
        case VoiceCommand::EngAnimals:
        case VoiceCommand::EngFruits:
        case VoiceCommand::EngFood:
        case VoiceCommand::EngVehicles:
        case VoiceCommand::EngBody:
        case VoiceCommand::EngClothes:
        case VoiceCommand::EngDaily:
        case VoiceCommand::EngNature:
        case VoiceCommand::EngColors:
        case VoiceCommand::EngNumbers:
        case VoiceCommand::EngActions:
        case VoiceCommand::EngFeelings:
        case VoiceCommand::EngSchool:
        case VoiceCommand::EngSports:
        case VoiceCommand::EngFamily: {
            if (!allow_jump) return Refused(VoiceHint::Busy, "busy");
            if (c.low_battery) return Refused(VoiceHint::LowBattery, "low_battery");
            VoiceProposal prop = VoiceProposal::OpenThinking;
            switch (command) {
                case VoiceCommand::CourseCount: prop = VoiceProposal::CourseCount; break;
                case VoiceCommand::CourseCompare: prop = VoiceProposal::CourseCompare; break;
                case VoiceCommand::CourseAddsub: prop = VoiceProposal::CourseAddsub; break;
                case VoiceCommand::CoursePattern: prop = VoiceProposal::CoursePattern; break;
                case VoiceCommand::CourseSeq: prop = VoiceProposal::CourseSeq; break;
                case VoiceCommand::CourseOdd: prop = VoiceProposal::CourseOdd; break;
                case VoiceCommand::CourseClass: prop = VoiceProposal::CourseClass; break;
                case VoiceCommand::CourseSize: prop = VoiceProposal::CourseSize; break;
                case VoiceCommand::CourseShape: prop = VoiceProposal::CourseShape; break;
                case VoiceCommand::CourseHalf: prop = VoiceProposal::CourseHalf; break;
                case VoiceCommand::CourseShadow: prop = VoiceProposal::CourseShadow; break;
                case VoiceCommand::CourseWhere: prop = VoiceProposal::CourseWhere; break;
                case VoiceCommand::CourseLr: prop = VoiceProposal::CourseLr; break;
                case VoiceCommand::CourseDiff: prop = VoiceProposal::CourseDiff; break;
                case VoiceCommand::CourseMem: prop = VoiceProposal::CourseMem; break;
                case VoiceCommand::CourseMem6: prop = VoiceProposal::CourseMem6; break;
                case VoiceCommand::CourseBaby: prop = VoiceProposal::CourseBaby; break;
                case VoiceCommand::CourseClock: prop = VoiceProposal::CourseClock; break;
                case VoiceCommand::CourseWeath: prop = VoiceProposal::CourseWeath; break;
                case VoiceCommand::CourseEmot: prop = VoiceProposal::CourseEmot; break;
                case VoiceCommand::CourseSafe: prop = VoiceProposal::CourseSafe; break;
                case VoiceCommand::CourseQuiz: prop = VoiceProposal::CourseQuiz; break;
                case VoiceCommand::EngAnimals: prop = VoiceProposal::EngAnimals; break;
                case VoiceCommand::EngFruits: prop = VoiceProposal::EngFruits; break;
                case VoiceCommand::EngFood: prop = VoiceProposal::EngFood; break;
                case VoiceCommand::EngVehicles: prop = VoiceProposal::EngVehicles; break;
                case VoiceCommand::EngBody: prop = VoiceProposal::EngBody; break;
                case VoiceCommand::EngClothes: prop = VoiceProposal::EngClothes; break;
                case VoiceCommand::EngDaily: prop = VoiceProposal::EngDaily; break;
                case VoiceCommand::EngNature: prop = VoiceProposal::EngNature; break;
                case VoiceCommand::EngColors: prop = VoiceProposal::EngColors; break;
                case VoiceCommand::EngNumbers: prop = VoiceProposal::EngNumbers; break;
                case VoiceCommand::EngActions: prop = VoiceProposal::EngActions; break;
                case VoiceCommand::EngFeelings: prop = VoiceProposal::EngFeelings; break;
                case VoiceCommand::EngSchool: prop = VoiceProposal::EngSchool; break;
                case VoiceCommand::EngSports: prop = VoiceProposal::EngSports; break;
                case VoiceCommand::EngFamily: prop = VoiceProposal::EngFamily; break;
                default: break;
            }
            VoiceDecision d = Screen(prop, c);
            d.silent = c.quiet_hours;
            return d;
        }
        case VoiceCommand::Unknown:
            break;
    }
    return Ignored("ignored");
}

}  // namespace kid_app
