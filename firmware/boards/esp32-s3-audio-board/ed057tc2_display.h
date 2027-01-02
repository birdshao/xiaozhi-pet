#ifndef __ED057TC2_DISPLAY_H__
#define __ED057TC2_DISPLAY_H__

#include <driver/gpio.h>
#include <driver/spi_master.h>
#include <esp_timer.h>
#include <freertos/FreeRTOS.h>
#include <freertos/semphr.h>
#include <freertos/task.h>
#include <stdint.h>
#include <atomic>
#include <memory>
#include <string>
#include "el057_panel_driver.h"
#include "el057_waveform_core.h"
#include "lcd_display.h"
#include "kid_app/scene_model.h"

struct Ed057tc2Config {
    int cs_pin;
    int sck_pin;
    int mosi_pin;
    int dc_pin;
    int rst_pin;
    int busy_pin;
    spi_host_device_t spi_host;
    int spi_hz;
};

class Ed057tc2Display : public LcdDisplay {
public:
    enum class ViewMode : uint8_t {
        PetHome,         // Zone-mapped 600x448 Tuantuan + smart bottom bar + floating Inkpad brush icon
        FullLvgl,        // High-contrast 4-gray paper LVGL (pairing, activation, OTA, alerts, or toggled chat)
        PhotoPreview,    // OV2640 preview rendered in true 16-level hardware grayscale
        Inkpad,          // Zero-flicker 4-gray drawing pad (top 48px toolbar + 600x400 canvas)
        TouchCalibrate,  // 5-point crosshair touch calibration wizard
    };

    enum class InkBrush : uint8_t {
        FineBlack = 0,   // Radius 2, P3 black
        ThickBlack = 1,  // Radius 5, P3 black
        SoftGray = 2,    // Radius 4, P2 dark gray (4-gray shading!)
    };

    static constexpr int kInkpadToolbarH = 56;
    static constexpr int kInkpadCanvasW = el057::kWidth;
    static constexpr int kInkpadCanvasH = el057::kHeight - kInkpadToolbarH;  // 392 (49x8 JPEG MCU aligned)

    Ed057tc2Display(int width, int height, const Ed057tc2Config& cfg);
    ~Ed057tc2Display() override;

    void ClearScreen(bool white = true);
    void DeepSleep();

    // Real Tuantuan (kid_app) pet renderer mapped cleanly to 600x448
    void ShowPetScene(const kid_app::SceneModel& scene, bool show_page_arrows = false);
    void ShowBookGreyFrame(const uint8_t* grey, int src_w, int src_h,
                           const kid_app::SceneModel* overlay_scene = nullptr);
    void ShowVisionAnswerSubtitle(const std::string& text);
    void ShowTvCompanionOverlay(const std::string& banner_text);
    void ClearTvCompanionOverlay();
    void SetTvRemoteBar(bool active);
    bool IsTvRemoteBarActive() const { return tv_remote_bar_active_.load(); }
    void DismissSubtitleNow();
    bool IsSubtitleActive() const { return subtitle_active_.load(); }
    void SetPetMode(bool enabled);
    bool IsPetMode() const { return view_mode_.load() == ViewMode::PetHome; }
    ViewMode CurrentViewMode() const { return view_mode_.load(); }
    bool IsPanelBusy() const { return panel_ && panel_->IsBusy(); }

    // Physical key & touch reactions
    void CycleHomeSelection();
    void PlayEasterEgg();
    void PlayPetHeadPat();
    void PlayPetBellyTickle();
    void ToggleChatView();
    void TriggerCleanRefresh();

    // Zero-flicker 4-gray Inkpad controls
    void EnterInkpad();
    void ExitInkpad();
    void SetInkBrush(InkBrush brush);
    InkBrush GetInkBrush() const { return ink_brush_.load(); }
    void InkpadDrawStroke(int x0, int y0, int x1, int y1);
    void InkpadEraseCircle(int cx, int cy, int radius = 16);
    void InkpadClearCanvas();
    bool InkpadHasDrawing() const { return inkpad_stroke_count_.load() > 0; }
    bool ExportInkpadGray8(uint8_t* out_600x400, size_t out_len) const;
    void ShowInkpadStatusBanner(const std::string& text);

    // 5-point Touch Calibration UI
    void ShowTouchCalibrateStep(int step_0_to_4, bool retry_hint = false);
    void FinishTouchCalibrate(bool success);

    // Panel VCOM & temperature segment controls (R82H: 0x23=-1.75V; T0..T9, default T6)
    void SetVcom(uint8_t vdcs);
    uint8_t GetVcom() const { return panel_ ? panel_->GetVcom() : el057::kDefaultVcom; }
    void SetTempSegment(int seg);
    int GetTempSegment() const { return panel_ ? panel_->GetTempSegment() : el057::kDefaultTempSegment; }
    void SetPll(uint8_t pll) { (void)pll; }  // Fixed 100Hz (0x3A) per EL057TD1 waveforms.h
    uint8_t GetPll() const { return 0x3A; }
    void SetFastPacing(bool enabled) { fast_pacing_.store(enabled); }

    void SetupUI() override;
    void SetTheme(Theme* theme) override;
    void SetEmotion(const char* emotion) override;
    void SetStatus(const char* status) override;
    void SetChatMessage(const char* role, const char* content) override;
    void ClearChatMessages() override;
    void ShowNotification(const char* notification, int duration_ms = 3000) override;
    void SetPreviewImage(std::unique_ptr<LvglImage> image) override;
    void UpdateStatusBar(bool update_all = false) override;

private:
    enum class PendingRefreshKind : uint8_t {
        None = 0,
        Partial4,
        Gray16,
        CleanBipolar,
    };

    Ed057tc2Config cfg_;
    int width_;
    int height_;
    std::unique_ptr<El057PanelDriver> panel_;

    // PSRAM framebuffers
    uint8_t* stage_partial4_ = nullptr;   // 67,200 B (2-bit P0..P3 target buffer)
    uint8_t* tx_partial4_ = nullptr;      // 67,200 B (snapshot for refresh worker)
    uint8_t* prev_partial4_ = nullptr;    // 67,200 B (last painted P0..P3 for dirty-rect diff)
    uint8_t* stage_gray16_ = nullptr;     // 134,400 B (4-bit F0..F15 target buffer)
    uint8_t* tx_gray16_ = nullptr;        // 134,400 B (snapshot for refresh worker)
    uint8_t* inkpad_canvas_ = nullptr;    // 67,200 B (persistent 4-gray Inkpad buffer)
    uint16_t* lv_fb_ = nullptr;
    kid_app::MonoFrame* pet_frame_ = nullptr;

    // Asynchronous refresh worker & rapid-flip governor
    SemaphoreHandle_t buf_mutex_ = nullptr;
    TaskHandle_t refresh_task_ = nullptr;
    std::atomic<bool> task_stop_{false};
    std::atomic<bool> frame_dirty_{false};
    std::atomic<bool> force_refresh_{false};
    std::atomic<bool> clean_refresh_req_{false};
    std::atomic<bool> fast_pacing_{false};
    std::atomic<bool> next_fast_req_{false};
    PendingRefreshKind pending_kind_ = PendingRefreshKind::Partial4;
    el057::Rect pending_dirty_rect_{};
    bool has_prev_partial_ = false;
    int64_t last_refresh_us_ = 0;
    uint32_t refresh_count_ = 0;
    uint32_t partial_streak_ = 0;

    el057::BookFlipGovernor book_flip_gov_{};
    esp_timer_handle_t book_refine_timer_ = nullptr;
    std::atomic<bool> book_gray16_ready_{false};

    // Inkpad state
    std::atomic<InkBrush> ink_brush_{InkBrush::ThickBlack};
    std::atomic<uint32_t> inkpad_stroke_count_{0};

    // Dual-speed animation engine state
    enum class VoiceFx : uint8_t { None, Listening, Thinking, Speaking };
    enum class AnimClip : uint8_t {
        None, Greet, Blink, Hearts, Giggle, Dizzy, Yawn, Morning, SleepBreath,
        SlotWave, SlotCurious, SlotGiggle, SlotHearts, SlotSleepy
    };
    TaskHandle_t anim_task_ = nullptr;
    std::atomic<VoiceFx> voice_fx_{VoiceFx::None};
    std::atomic<uint8_t> fx_phase_{0};
    std::atomic<bool> spark_on_{false};
    std::atomic<AnimClip> pending_clip_{AnimClip::None};
    std::atomic<int64_t> last_interaction_us_{0};
    std::atomic<bool> night_sleep_active_{false};
    std::atomic<uint8_t> easter_egg_idx_{0};
    std::atomic<bool> subtitle_expand_pending_{false};
    uint32_t anim_rng_ = 0x9E3779B9u;
    int last_morning_yday_ = -1;

    // View & subtitle state
    std::atomic<ViewMode> view_mode_{ViewMode::PetHome};
    ViewMode prev_view_mode_ = ViewMode::PetHome;
    std::atomic<bool> manual_chat_pin_{false};
    std::atomic<bool> subtitle_active_{false};
    std::atomic<bool> show_page_arrows_{false};
    std::atomic<bool> tv_remote_bar_active_{false};
    kid_app::SceneModel scene_{};
    lv_obj_t* pet_subtitle_bar_ = nullptr;
    lv_obj_t* pet_subtitle_card_ = nullptr;
    lv_obj_t* pet_subtitle_label_ = nullptr;
    esp_timer_handle_t subtitle_hide_timer_ = nullptr;

    static void LvglFlushCb(lv_display_t* disp, const lv_area_t* area, uint8_t* color_p);
    static void RefreshTaskEntry(void* arg);
    static void AnimTaskEntry(void* arg);
    static void SubtitleHideTimerCb(void* arg);
    static void BookRefineTimerCb(void* arg);

    void RefreshTaskLoop();
    void AnimTaskLoop();
    void OnBookRefineTimer();

    void SchedulePartialRefresh(bool force = false, bool fast = false,
                                el057::Rect dirty = {0, 0, el057::kWidth, el057::kHeight});
    void ScheduleGray16Refresh();
    void ScheduleCleanRefresh();
    void WaitRefreshSettled(int max_ms = 900);

    // 4-gray (P0=white .. P3=black) drawing helpers on stage_partial4_ (or custom buffer)
    void SetPixelP4(uint8_t* buf, int x, int y, uint8_t p4);
    void ClearBufP4(uint8_t* buf, uint8_t p4);
    void SetStagePixel(int x, int y, uint8_t p4);
    void ClearStageBuf(uint8_t p4);
    void FillRectP4(uint8_t* buf, int x, int y, int w, int h, uint8_t p4);
    void DrawRectBorderP4(uint8_t* buf, int x, int y, int w, int h, int thickness, uint8_t p4);
    void DrawLineP4(uint8_t* buf, int x0, int y0, int x1, int y1, uint8_t p4, int thickness = 2);
    void DrawCircleFilledP4(uint8_t* buf, int cx, int cy, int r, uint8_t p4);
    void DrawCircleRingP4(uint8_t* buf, int cx, int cy, int r, int thickness, uint8_t p4);
    void DrawArcStage(int cx, int cy, int r, int deg0, int deg1, int thickness, uint8_t p4);
    void DrawSparkleStage(int cx, int cy, int r, uint8_t p4);
    void DrawFloatingBrushBadgeStage();
    void DrawFloatingCameraBadgeStage();
    void DrawFloatingTreasureBadgeStage();
    void DrawFloatingPlanOrCastBadgeStage();
    void DrawReaderCastBadgeStage();
    void DrawSubpageBackBadgeStage();
    void DrawPageTurnArrowsStage();
    void DrawParentBottomBarStage();
    void DrawTvRemoteBarStage();
    void DrawInkpadToolbarLocked();
    void DrawVoiceFxOverlay(VoiceFx fx, uint8_t phase);
    void DrawShutterFrame(int inset);
    void DrawSubtitleExpandHalfFrame();
    void QueueClip(AnimClip clip);
    void RunClip(AnimClip clip);
    void RenderSceneFrame(const kid_app::SceneModel& sc, bool include_subtitle, bool fast_req,
                          bool apply_fx = true, bool force = true);
    uint32_t NextRand();
    el057::Rect ComputeDirtyRect(const uint8_t* a, const uint8_t* b) const;

    void BlitMonoRegion(const kid_app::MonoFrame& src,
                        int sx0, int sy0, int sw, int sh,
                        int dst_x, int dst_y, int dst_w, int dst_h,
                        int black_num, int black_den);
    void BlitSubtitleRowsFromLvFb();
    void BlitSceneToStage(const kid_app::SceneModel& scene, bool include_subtitle);
    void CompositeLvglToStage4Gray();
    void StylePaperBubble(lv_obj_t* bubble, const char* role);
    void ApplyPaperThemeStyles();
    void EnterViewMode(ViewMode mode, bool force = false);
    bool SyncClockFromSystem();
    void HideSubtitle();
    kid_app::Emotion ParseEmotion(const char* emotion) const;
};

#endif  // __ED057TC2_DISPLAY_H__
