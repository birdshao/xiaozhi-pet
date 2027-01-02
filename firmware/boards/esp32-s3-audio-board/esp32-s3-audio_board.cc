#include "wifi_board.h"
#include "codecs/box_audio_codec.h"
#include "display/lcd_display.h"
#include "system_reset.h"
#include "application.h"
#include "button.h"
#include "config.h"

#include <esp_log.h>
#include "i2c_device.h"
#include <driver/i2c_master.h>
#include <driver/ledc.h>
#include <esp_lcd_panel_io.h>
#include <esp_lcd_panel_ops.h>
#include <esp_lcd_st77916.h>
#include <esp_timer.h>
#include <atomic>
#include <memory>
#include <mutex>
#include <string>
#include "esp_io_expander_tca95xx_16bit.h"
#include "esp_video.h"
#include "led/circular_strip.h"
#include "ed057tc2_display.h"
#include "audio_kid_app_host.h"
#include "elan_touch_driver.h"
#include "display/lvgl_display/jpg/image_to_jpeg.h"
#include "ota.h"
#include "system_info.h"
#include <cJSON.h>
#include <nvs.h>

#define TAG "waveshare_s3_audio_board"

#define LCD_OPCODE_WRITE_CMD        (0x02ULL)
#define LCD_OPCODE_READ_CMD         (0x0BULL)
#define LCD_OPCODE_WRITE_COLOR      (0x32ULL)

class OnDemandOv2640Camera : public Camera {
private:
    static constexpr int64_t kIdlePowerOffUs = 15'000'000;

    i2c_master_bus_handle_t i2c_bus_ = nullptr;
    esp_io_expander_handle_t io_expander_ = nullptr;
    esp_cam_ctlr_dvp_pin_config_t dvp_pin_config_ = {};
    esp_video_init_sccb_config_t sccb_config_ = {};
    esp_video_init_dvp_config_t dvp_config_ = {};
    esp_video_init_config_t video_config_ = {};
    std::unique_ptr<EspVideo> video_;
    std::mutex mutex_;
    std::atomic<bool> camera_busy_{false};
    esp_timer_handle_t idle_timer_ = nullptr;

    std::string explain_url_;
    std::string explain_token_;
    bool has_hmirror_ = false;
    bool hmirror_ = false;
    bool has_vflip_ = false;
    bool vflip_ = false;

    static void IdleTimerCb(void* arg) {
        auto* self = static_cast<OnDemandOv2640Camera*>(arg);
        if (!self->mutex_.try_lock()) {
            return;
        }
        self->PowerOffLocked();
        self->mutex_.unlock();
    }

    void SetHwPower(bool on) {
        if (!io_expander_) return;
        if (on) {
            camera_busy_.store(true);
            esp_io_expander_set_level(io_expander_, IO_EXPANDER_PIN_NUM_5, 0);
            esp_io_expander_set_level(io_expander_, IO_EXPANDER_PIN_NUM_6, 0);
            vTaskDelay(pdMS_TO_TICKS(20));
            esp_io_expander_set_level(io_expander_, IO_EXPANDER_PIN_NUM_6, 1);
            vTaskDelay(pdMS_TO_TICKS(45));
        } else {
            esp_io_expander_set_level(io_expander_, IO_EXPANDER_PIN_NUM_5, 1);
            esp_io_expander_set_level(io_expander_, IO_EXPANDER_PIN_NUM_6, 0);
            camera_busy_.store(false);
        }
    }

    void PowerOffLocked() {
        if (idle_timer_) {
            esp_timer_stop(idle_timer_);
        }
        video_.reset();
        SetHwPower(false);
        ESP_LOGI(TAG, "OV2640 powered down (EXIO5=1, GPIO45/46 released)");
    }

public:
    OnDemandOv2640Camera(i2c_master_bus_handle_t i2c_bus, esp_io_expander_handle_t io_expander)
        : i2c_bus_(i2c_bus), io_expander_(io_expander) {
        dvp_pin_config_.data_width = CAM_CTLR_DATA_WIDTH_8;
        dvp_pin_config_.data_io[0] = CAMERA_PIN_D0;
        dvp_pin_config_.data_io[1] = CAMERA_PIN_D1;
        dvp_pin_config_.data_io[2] = CAMERA_PIN_D2;
        dvp_pin_config_.data_io[3] = CAMERA_PIN_D3;
        dvp_pin_config_.data_io[4] = CAMERA_PIN_D4;
        dvp_pin_config_.data_io[5] = CAMERA_PIN_D5;
        dvp_pin_config_.data_io[6] = CAMERA_PIN_D6;
        dvp_pin_config_.data_io[7] = CAMERA_PIN_D7;
        dvp_pin_config_.vsync_io = CAMERA_PIN_VSYNC;
        dvp_pin_config_.de_io = CAMERA_PIN_HREF;
        dvp_pin_config_.pclk_io = CAMERA_PIN_PCLK;
        dvp_pin_config_.xclk_io = CAMERA_PIN_XCLK;

        sccb_config_.init_sccb = false;
        sccb_config_.i2c_handle = i2c_bus_;
        sccb_config_.freq = 100000;

        dvp_config_.sccb_config = sccb_config_;
        dvp_config_.reset_pin = CAMERA_PIN_RESET;
        dvp_config_.pwdn_pin = CAMERA_PIN_PWDN;
        dvp_config_.dvp_pin = dvp_pin_config_;
        dvp_config_.xclk_freq = 20000000;

        video_config_.dvp = &dvp_config_;

        esp_timer_create_args_t timer_args = {
            .callback = IdleTimerCb,
            .arg = this,
            .dispatch_method = ESP_TIMER_TASK,
            .name = "ov2640_idle_off",
            .skip_unhandled_events = true,
        };
        esp_timer_create(&timer_args, &idle_timer_);

        SetHwPower(false);
        ESP_LOGI(TAG, "OV2640 on-demand mode ready (kept powered down EXIO5=1, EXIO6=0)");
    }

    ~OnDemandOv2640Camera() override {
        if (idle_timer_) {
            esp_timer_stop(idle_timer_);
            esp_timer_delete(idle_timer_);
            idle_timer_ = nullptr;
        }
        std::lock_guard<std::mutex> lock(mutex_);
        PowerOffLocked();
    }

    void SetExplainUrl(const std::string& url, const std::string& token) override {
        std::lock_guard<std::mutex> lock(mutex_);
        if (!explain_url_.empty() && url.find("/v1/vision/explain") == std::string::npos) {
            ESP_LOGI(TAG, "Keeping pet vision URL (%s); ignoring %s", explain_url_.c_str(), url.c_str());
            return;
        }
        explain_url_ = url;
        explain_token_ = token;
        if (video_) {
            video_->SetExplainUrl(url, token);
        }
    }

    bool SetHMirror(bool enabled) override {
        std::lock_guard<std::mutex> lock(mutex_);
        has_hmirror_ = true;
        hmirror_ = enabled;
        if (video_) {
            return video_->SetHMirror(enabled);
        }
        return true;
    }

    bool SetVFlip(bool enabled) override {
        std::lock_guard<std::mutex> lock(mutex_);
        has_vflip_ = true;
        vflip_ = enabled;
        if (video_) {
            return video_->SetVFlip(enabled);
        }
        return true;
    }

    bool Capture() override {
        std::lock_guard<std::mutex> lock(mutex_);
        if (video_) {
            PowerOffLocked();
        }
        SetHwPower(true);
        ESP_LOGI(TAG, "OV2640 powered on for capture");
        video_ = std::make_unique<EspVideo>(video_config_);
        std::string active_token = explain_token_;
        if (active_token.empty()) {
            nvs_handle_t h = 0;
            if (nvs_open("kid_srv", NVS_READONLY, &h) == ESP_OK) {
                char buf[192] = {};
                size_t sz = sizeof(buf);
                if (nvs_get_str(h, "token", buf, &sz) == ESP_OK && buf[0]) {
                    active_token = buf;
                }
                nvs_close(h);
            }
        }
        if (!explain_url_.empty()) {
            video_->SetExplainUrl(explain_url_, active_token);
        }
        if (has_hmirror_) {
            video_->SetHMirror(hmirror_);
        }
        if (has_vflip_) {
            video_->SetVFlip(vflip_);
        }
        vTaskDelay(pdMS_TO_TICKS(120));
        bool ok = video_->Capture();
        if (!ok) {
            PowerOffLocked();
            return false;
        }
        if (idle_timer_) {
            esp_timer_stop(idle_timer_);
            esp_timer_start_once(idle_timer_, kIdlePowerOffUs);
        }
        return true;
    }

    std::expected<std::string, std::string> Explain(const std::string& question) override {
        std::lock_guard<std::mutex> lock(mutex_);
        if (idle_timer_) {
            esp_timer_stop(idle_timer_);
        }
        struct PowerOffGuard {
            OnDemandOv2640Camera* self;
            ~PowerOffGuard() { self->PowerOffLocked(); }
        } guard{this};
        if (!video_) {
            return std::unexpected("Camera not captured");
        }
        return video_->Explain(question);
    }

    bool IsBusy() const { return camera_busy_.load(); }
};

class CustomBoard : public WifiBoard {
private:
    Button boot_button_;
    i2c_master_bus_handle_t i2c_bus_;
    esp_io_expander_handle_t io_expander = NULL;
    Ed057tc2Display* display_ = nullptr;
    AudioKidAppHost* kid_host_ = nullptr;
    Camera* camera_ = nullptr;
    ElanTouchDriver* touch_ = nullptr;
    std::atomic<bool> quick_photo_busy_{false};
    std::atomic<bool> inkpad_praise_busy_{false};
    std::atomic<bool> treasure_busy_{false};
    std::atomic<bool> daily_plan_busy_{false};
    std::atomic<bool> ota_check_busy_{false};
    std::mutex treasure_mutex_;
    std::string treasure_challenge_id_;
    int64_t treasure_started_us_ = 0;

    static std::string LoadHubTokenFromNvs() {
        std::string token;
        nvs_handle_t h = 0;
        if (nvs_open("kid_srv", NVS_READONLY, &h) == ESP_OK) {
            char buf[192] = {};
            size_t sz = sizeof(buf);
            if (nvs_get_str(h, "token", buf, &sz) == ESP_OK && buf[0]) {
                token = buf;
            }
            nvs_close(h);
        }
        return token;
    }

    void InitializeI2c() {
        // Initialize I2C peripheral
        i2c_master_bus_config_t i2c_bus_cfg = {
            .i2c_port = (i2c_port_t)0,
            .sda_io_num = I2C_SDA_IO,
            .scl_io_num = I2C_SCL_IO,
            .clk_source = I2C_CLK_SRC_DEFAULT,
        };
        ESP_ERROR_CHECK(i2c_new_master_bus(&i2c_bus_cfg, &i2c_bus_));
    }
    
    void InitializeTca9555(void)
    {
        esp_err_t ret = esp_io_expander_new_i2c_tca95xx_16bit(i2c_bus_, I2C_ADDRESS, &io_expander);
        if (ret != ESP_OK) {
            ESP_LOGE(TAG, "TCA9555 create returned error: %s", esp_err_to_name(ret));
            return;
        }
        ret = esp_io_expander_set_dir(
            io_expander,
            IO_EXPANDER_PIN_NUM_0 | IO_EXPANDER_PIN_NUM_1 | IO_EXPANDER_PIN_NUM_5 | IO_EXPANDER_PIN_NUM_6 | IO_EXPANDER_PIN_NUM_8,
            IO_EXPANDER_OUTPUT);
        ESP_ERROR_CHECK(ret);
        ret = esp_io_expander_set_dir(
            io_expander,
            IO_EXPANDER_PIN_NUM_9 | IO_EXPANDER_PIN_NUM_10 | IO_EXPANDER_PIN_NUM_11,
            IO_EXPANDER_INPUT);
        ESP_ERROR_CHECK(ret);
        ret = esp_io_expander_set_level(io_expander, IO_EXPANDER_PIN_NUM_8, 1);  // Enable speaker amp (PA_EN)
        ESP_ERROR_CHECK(ret);
        // Keep OV2640 in hardware PWDN (EXIO5=1, EXIO6=0) at boot so D4/D5 do not drive
        // strapping pins GPIO45/GPIO46 during USB-Serial/JTAG auto-reset.
        ret = esp_io_expander_set_level(io_expander, IO_EXPANDER_PIN_NUM_5, 1);
        ESP_ERROR_CHECK(ret);
        ret = esp_io_expander_set_level(io_expander, IO_EXPANDER_PIN_NUM_6, 0);
        ESP_ERROR_CHECK(ret);
    }

    static void QuickPhotoExplainTaskEntry(void* arg) {
        auto* self = static_cast<CustomBoard*>(arg);
        if (self->camera_ && self->display_) {
            ESP_LOGI(TAG, "KEY3 short press: capturing OV2640 for Gemini vision explain");
            if (self->camera_->Capture()) {
                auto res = self->camera_->Explain(
                    "请用哄3岁小朋友的温柔可爱语气告诉我照片里是什么，如果看到画画请具体夸一夸。");
                std::string answer = "团团看到啦，真有意思！";
                if (res.has_value() && !res->empty()) {
                    cJSON* root = cJSON_Parse(res->c_str());
                    if (root) {
                        cJSON* txt = cJSON_GetObjectItem(root, "text");
                        if (cJSON_IsString(txt) && txt->valuestring && txt->valuestring[0]) {
                            answer = txt->valuestring;
                        }
                        cJSON_Delete(root);
                    } else {
                        answer = *res;
                    }
                }
                self->display_->ShowVisionAnswerSubtitle(answer);
            } else {
                self->display_->ShowVisionAnswerSubtitle("呀，没拍清楚，再按一次试试吧！");
            }
        }
        self->quick_photo_busy_.store(false);
        vTaskDelete(nullptr);
    }

    void TriggerQuickPhotoExplain() {
        if (quick_photo_busy_.exchange(true)) return;
        xTaskCreate(QuickPhotoExplainTaskEntry, "quick_photo", 6144, this, 2, nullptr);
    }

    void TriggerTouchCalibration() {
        if (!touch_ || !display_) return;
        if (!touch_->IsDetected()) {
            display_->ShowVisionAnswerSubtitle("暂未检测到8P触摸排线，接好重启即可校准");
            return;
        }
        touch_->BeginCalibration(
            [this](int step, bool retry) {
                display_->ShowTouchCalibrateStep(step, retry);
            },
            [this](bool ok) {
                display_->FinishTouchCalibrate(ok);
            });
    }

    static void InkpadPraiseTaskEntry(void* arg) {
        auto* self = static_cast<CustomBoard*>(arg);
        if (self->display_) {
            if (!self->display_->InkpadHasDrawing()) {
                self->display_->ShowInkpadStatusBanner("先用小手画一笔，团团再猜哦！");
                self->inkpad_praise_busy_.store(false);
                vTaskDelete(nullptr);
                return;
            }
            self->display_->ShowInkpadStatusBanner("团团正在仔细看你的大作...");

            constexpr size_t kGrayBytes =
                static_cast<size_t>(Ed057tc2Display::kInkpadCanvasW) * Ed057tc2Display::kInkpadCanvasH;
            uint8_t* gray = static_cast<uint8_t*>(
                heap_caps_malloc(kGrayBytes, MALLOC_CAP_SPIRAM | MALLOC_CAP_8BIT));
            uint8_t* jpg_buf = nullptr;
            size_t jpg_len = 0;
            bool encoded = false;
            if (gray && self->display_->ExportInkpadGray8(gray, kGrayBytes)) {
                encoded = image_to_jpeg(gray, kGrayBytes,
                                        static_cast<uint16_t>(Ed057tc2Display::kInkpadCanvasW),
                                        static_cast<uint16_t>(Ed057tc2Display::kInkpadCanvasH),
                                        V4L2_PIX_FMT_GREY, 82, &jpg_buf, &jpg_len);
            }
            if (gray) heap_caps_free(gray);

            std::string answer = "哇！宝宝画得真棒，团团超喜欢！";
            if (encoded && jpg_buf && jpg_len > 0) {
                std::string token;
                nvs_handle_t h = 0;
                if (nvs_open("kid_srv", NVS_READONLY, &h) == ESP_OK) {
                    char buf[192] = {};
                    size_t sz = sizeof(buf);
                    if (nvs_get_str(h, "token", buf, &sz) == ESP_OK && buf[0]) {
                        token = buf;
                    }
                    nvs_close(h);
                }

                auto network = Board::GetInstance().GetNetwork();
                auto http = network ? network->CreateHttp(3) : nullptr;
                if (http) {
                    const std::string boundary = "----ESP32_INKPAD_BOUNDARY";
                    const std::string question =
                        "这是3岁宝宝在墨水屏画画板上刚画的画，请用温暖可爱的童趣语气猜猜宝宝画了什么并大力夸夸他，35字以内。";
                    http->SetHeader("Device-Id", SystemInfo::GetMacAddress().c_str());
                    http->SetHeader("X-Pet-Device-Id", "board_inkpad");
                    http->SetHeader("Client-Id", Board::GetInstance().GetUuid().c_str());
                    if (!token.empty()) {
                        http->SetHeader("Authorization", "Bearer " + token);
                    }
                    http->SetHeader("Content-Type", "multipart/form-data; boundary=" + boundary);
                    http->SetHeader("Transfer-Encoding", "chunked");

                    if (http->Open("POST", KID_PET_VISION_URL_DEFAULT)) {
                        std::string part1 = "--" + boundary + "\r\n"
                                            "Content-Disposition: form-data; name=\"question\"\r\n\r\n" +
                                            question + "\r\n";
                        std::string part2 = "--" + boundary + "\r\n"
                                            "Content-Disposition: form-data; name=\"file\"; filename=\"inkpad.jpg\"\r\n"
                                            "Content-Type: image/jpeg\r\n\r\n";
                        std::string tail = "\r\n--" + boundary + "--\r\n";
                        bool ok = http->Write(part1.c_str(), part1.size()).has_value() &&
                                  http->Write(part2.c_str(), part2.size()).has_value() &&
                                  http->Write(reinterpret_cast<const char*>(jpg_buf), jpg_len).has_value() &&
                                  http->Write(tail.c_str(), tail.size()).has_value() &&
                                  http->Write("", 0).has_value();
                        if (ok) {
                            auto sc = http->GetStatusCode();
                            if (sc && *sc == 200) {
                                std::string body = http->ReadAll();
                                cJSON* root = cJSON_Parse(body.c_str());
                                if (root) {
                                    cJSON* txt = cJSON_GetObjectItem(root, "text");
                                    if (cJSON_IsString(txt) && txt->valuestring && txt->valuestring[0]) {
                                        answer = txt->valuestring;
                                    }
                                    cJSON_Delete(root);
                                } else if (!body.empty()) {
                                    answer = body;
                                }
                            }
                        }
                        http->Close();
                    }
                }
            }
            if (jpg_buf) free(jpg_buf);
            self->display_->ShowInkpadStatusBanner(answer);
        }
        self->inkpad_praise_busy_.store(false);
        vTaskDelete(nullptr);
    }

    void TriggerInkpadAiPraise() {
        if (inkpad_praise_busy_.exchange(true)) return;
        xTaskCreate(InkpadPraiseTaskEntry, "inkpad_praise", 8192, this, 2, nullptr);
    }

    static void TreasureHuntTaskEntry(void* arg) {
        auto* self = static_cast<CustomBoard*>(arg);
        if (self->display_) {
            std::string active_cid;
            {
                std::lock_guard<std::mutex> lk(self->treasure_mutex_);
                int64_t age = esp_timer_get_time() - self->treasure_started_us_;
                if (!self->treasure_challenge_id_.empty() && age >= 0 && age < 180'000'000LL) {
                    active_cid = self->treasure_challenge_id_;
                } else {
                    self->treasure_challenge_id_.clear();
                }
            }
            if (active_cid.empty()) {
                self->display_->ShowVisionAnswerSubtitle("团团正在出寻宝题目...");
                std::string token = LoadHubTokenFromNvs();
                auto network = Board::GetInstance().GetNetwork();
                auto http = network ? network->CreateHttp(3) : nullptr;
                std::string msg = "寻宝暂未连上中枢，检查 Wi-Fi 后再试哦！";
                if (http) {
                    http->SetHeader("Content-Type", "application/json");
                    http->SetHeader("X-Pet-Device-Id", "board_565");
                    if (!token.empty()) http->SetHeader("Authorization", "Bearer " + token);
                    std::string body_req = "{\"terminal_id\":\"board_565\",\"mode\":\"mixed\"}";
                    http->SetContent(std::move(body_req));
                    if (http->Open("POST", KID_PET_HUB_LAN_BASE "/v1/brain/treasure/start")) {
                        auto sc = http->GetStatusCode();
                        if (sc && *sc == 200) {
                            std::string resp = http->ReadAll();
                            cJSON* root = cJSON_Parse(resp.c_str());
                            if (root) {
                                cJSON* cid = cJSON_GetObjectItem(root, "challenge_id");
                                cJSON* prompt = cJSON_GetObjectItem(root, "prompt_spoken");
                                if (!cJSON_IsString(prompt)) prompt = cJSON_GetObjectItem(root, "prompt");
                                if (cJSON_IsString(cid) && cid->valuestring && cid->valuestring[0]) {
                                    std::lock_guard<std::mutex> lk(self->treasure_mutex_);
                                    self->treasure_challenge_id_ = cid->valuestring;
                                    self->treasure_started_us_ = esp_timer_get_time();
                                }
                                if (cJSON_IsString(prompt) && prompt->valuestring && prompt->valuestring[0]) {
                                    msg = std::string("寻宝: ") + prompt->valuestring + " (找到再点寻宝拍照!)";
                                }
                                cJSON_Delete(root);
                            }
                        }
                        http->Close();
                    }
                }
                self->display_->ShowVisionAnswerSubtitle(msg);
            } else if (self->camera_) {
                self->display_->ShowVisionAnswerSubtitle("咔嚓！团团正在核对寻宝照片...");
                if (self->camera_->Capture()) {
                    auto res = self->camera_->Explain(std::string("[TREASURE:") + active_cid + "]");
                    std::string answer = "拍到啦！再靠近一点试试看哦！";
                    bool matched = false;
                    if (res.has_value() && !res->empty()) {
                        cJSON* root = cJSON_Parse(res->c_str());
                        if (root) {
                            cJSON* txt = cJSON_GetObjectItem(root, "text");
                            if (cJSON_IsString(txt) && txt->valuestring && txt->valuestring[0]) {
                                answer = txt->valuestring;
                            }
                            matched = cJSON_IsTrue(cJSON_GetObjectItem(root, "matched"));
                            cJSON_Delete(root);
                        }
                    }
                    if (matched) {
                        std::lock_guard<std::mutex> lk(self->treasure_mutex_);
                        self->treasure_challenge_id_.clear();
                    }
                    self->display_->ShowVisionAnswerSubtitle(answer);
                } else {
                    self->display_->ShowVisionAnswerSubtitle("没拍清楚，再点一次寻宝拍照吧！");
                }
            }
        }
        self->treasure_busy_.store(false);
        vTaskDelete(nullptr);
    }

    void TriggerTreasureHunt() {
        if (treasure_busy_.exchange(true)) return;
        xTaskCreate(TreasureHuntTaskEntry, "treasure_hunt", 6144, this, 2, nullptr);
    }

    static void DailyPlanTaskEntry(void* arg) {
        auto* self = static_cast<CustomBoard*>(arg);
        if (self->display_) {
            self->display_->ShowVisionAnswerSubtitle("正在拉取今日 AI 成长计划...");
            std::string token = LoadHubTokenFromNvs();
            auto network = Board::GetInstance().GetNetwork();
            auto http = network ? network->CreateHttp(3) : nullptr;
            std::string msg = "今日推荐：先读一本绘本，再画一幅小画吧！";
            if (http) {
                http->SetHeader("X-Pet-Device-Id", "board_565");
                if (!token.empty()) http->SetHeader("Authorization", "Bearer " + token);
                if (http->Open("GET", KID_PET_HUB_LAN_BASE "/v1/learning/daily-plan")) {
                    auto sc = http->GetStatusCode();
                    if (sc && *sc == 200) {
                        std::string resp = http->ReadAll();
                        cJSON* root = cJSON_Parse(resp.c_str());
                        if (root) {
                            cJSON* greet = cJSON_GetObjectItem(root, "headline");
                            if (!cJSON_IsString(greet)) greet = cJSON_GetObjectItem(root, "voice_summary");
                            if (!cJSON_IsString(greet)) greet = cJSON_GetObjectItem(root, "greeting");
                            cJSON* steps = cJSON_GetObjectItem(root, "steps");
                            std::string out;
                            if (cJSON_IsString(greet) && greet->valuestring && greet->valuestring[0]) {
                                out = greet->valuestring;
                            }
                            if (cJSON_IsArray(steps) && cJSON_GetArraySize(steps) > 0) {
                                cJSON* st0 = cJSON_GetArrayItem(steps, 0);
                                cJSON* title = st0 ? cJSON_GetObjectItem(st0, "title") : nullptr;
                                if (cJSON_IsString(title) && title->valuestring && title->valuestring[0]) {
                                    if (!out.empty()) out += " | ";
                                    out += std::string("第一步: ") + title->valuestring;
                                }
                            }
                            if (!out.empty()) msg = out;
                            cJSON_Delete(root);
                        }
                    }
                    http->Close();
                }
            }
            self->display_->ShowVisionAnswerSubtitle(msg);
        }
        self->daily_plan_busy_.store(false);
        vTaskDelete(nullptr);
    }

    void TriggerDailyPlan() {
        if (daily_plan_busy_.exchange(true)) return;
        xTaskCreate(DailyPlanTaskEntry, "daily_plan", 6144, this, 2, nullptr);
    }

    static void OtaCheckTaskEntry(void* arg) {
        auto* self = static_cast<CustomBoard*>(arg);
        if (self->display_) {
            self->display_->ShowVisionAnswerSubtitle("正在检查 5.65 寸 Wi-Fi 新固件...");
            Ota ota;
            auto res = ota.CheckVersion();
            if (!res.has_value()) {
                self->display_->ShowVisionAnswerSubtitle("检查更新失败，请确认局域网服务在线");
            } else if (ota.HasNewVersion() && !ota.GetFirmwareUrl().empty()) {
                std::string ver = ota.GetFirmwareVersion();
                std::string url = ota.GetFirmwareUrl();
                self->display_->ShowVisionAnswerSubtitle(
                    std::string("发现新版本 ") + ver + "，正在空中升级...");
                Application::GetInstance().UpgradeFirmware(url, ver);
            } else {
                self->display_->ShowVisionAnswerSubtitle(
                    std::string("当前已是最新固件 (") + ota.GetCurrentVersion() + ")");
            }
        }
        self->ota_check_busy_.store(false);
        vTaskDelete(nullptr);
    }

    void TriggerOtaCheck() {
        if (ota_check_busy_.exchange(true)) return;
        xTaskCreate(OtaCheckTaskEntry, "ota_check", 8192, this, 2, nullptr);
    }

    static void KeyPollTaskEntry(void* arg) {
        auto* self = static_cast<CustomBoard*>(arg);
        constexpr uint32_t kKeyMask = IO_EXPANDER_PIN_NUM_9 | IO_EXPANDER_PIN_NUM_10 | IO_EXPANDER_PIN_NUM_11;
        uint32_t prev = kKeyMask;
        esp_io_expander_get_level(self->io_expander, kKeyMask, &prev);
        int64_t down_us[3] = {};
        bool long_fired[3] = {};
        int64_t combo_down_us = 0;
        bool combo_fired = false;
        const uint32_t pins[3] = {
            IO_EXPANDER_PIN_NUM_9, IO_EXPANDER_PIN_NUM_10, IO_EXPANDER_PIN_NUM_11
        };

        while (true) {
            vTaskDelay(pdMS_TO_TICKS(60));
            if (!self->io_expander || !self->display_) continue;
            // Pause TCA9555 polling while OV2640 is actively initializing/capturing over shared I2C bus
            if (self->camera_ && static_cast<OnDemandOv2640Camera*>(self->camera_)->IsBusy()) continue;
            uint32_t cur = prev;
            if (esp_io_expander_get_level(self->io_expander, kKeyMask, &cur) != ESP_OK) {
                continue;
            }
            int64_t now = esp_timer_get_time();
            uint32_t fell = prev & (~cur);
            uint32_t rose = (~prev) & cur;

            // Physical combo KEY1 + KEY2 (or KEY1 + KEY3) held 900ms -> force 5-point Touch Calibration!
            bool k1_dn = ((cur & IO_EXPANDER_PIN_NUM_9) == 0);
            bool k2_dn = ((cur & IO_EXPANDER_PIN_NUM_10) == 0);
            bool k3_dn = ((cur & IO_EXPANDER_PIN_NUM_11) == 0);
            bool both_combo = (k1_dn && k2_dn) || (k1_dn && k3_dn);
            if (both_combo) {
                down_us[0] = down_us[1] = down_us[2] = 0;
                long_fired[0] = long_fired[1] = long_fired[2] = true;
                if (combo_down_us == 0) {
                    combo_down_us = now;
                    combo_fired = false;
                } else if (!combo_fired && (now - combo_down_us >= 900'000)) {
                    combo_fired = true;
                    ESP_LOGI(TAG, "KEY combo (cur=0x%04lx) -> forcing 5-point Touch Calibration",
                             static_cast<unsigned long>(cur));
                    self->TriggerTouchCalibration();
                }
            } else {
                combo_down_us = 0;
                combo_fired = false;
            }

            // Decision-5 3-button full mapping (700 ms long press):
            //   KEY1 (EXIO9):  short = next/cycle slot,       long = confirm/enter
            //   KEY2 (EXIO10): short = back (or toggle chat), long = easter egg clip
            //   KEY3 (EXIO11): short = OV2640 Gemini vision,  long = clean white refresh
            for (int i = 0; i < 3; ++i) {
                if (both_combo) continue;
                uint32_t mask = pins[i];
                if (fell & mask) {
                    down_us[i] = now;
                    long_fired[i] = false;
                    ESP_LOGI(TAG, "KEY%d pressed (cur=0x%04lx)", i + 1, static_cast<unsigned long>(cur));
                } else if ((~cur & mask) && down_us[i] != 0 && !long_fired[i] &&
                           (now - down_us[i] >= 700'000)) {
                    long_fired[i] = true;
                    const bool tv_rem = self->kid_host_ && self->kid_host_->IsTvRemoteActive();
                    if (i == 0) {
                        if (tv_rem) self->kid_host_->SendRemoteKey("CONFIRM");
                        else if (self->kid_host_) self->kid_host_->OnKeyConfirm();
                    } else if (i == 1) {
                        if (tv_rem) self->kid_host_->SendRemoteKey("PAUSE");
                        else self->display_->PlayEasterEgg();
                    } else {
                        self->display_->TriggerCleanRefresh();
                    }
                } else if (rose & mask) {
                    if (!long_fired[i] && down_us[i] != 0) {
                        const bool tv_rem = self->kid_host_ && self->kid_host_->IsTvRemoteActive();
                        if (i == 0) {
                            if (tv_rem) self->kid_host_->SendRemoteKey("NEXT");
                            else if (self->kid_host_) self->kid_host_->OnKeyNext();
                            else self->display_->CycleHomeSelection();
                        } else if (i == 1) {
                            if (tv_rem) self->kid_host_->SendRemoteKey("BACK");
                            else if (!(self->kid_host_ && self->kid_host_->OnKeyBack())) {
                                self->display_->ToggleChatView();
                            }
                        } else {
                            self->TriggerQuickPhotoExplain();
                        }
                    }
                    down_us[i] = 0;
                }
            }
            prev = cur;
        }
    }

    void InitializeKeyPoll() {
        if (io_expander) {
            xTaskCreate(KeyPollTaskEntry, "key_poll", 6144, this, 1, nullptr);
        }
    }

    void InitializeButtons() {
        boot_button_.OnClick([this]() {
            auto& app = Application::GetInstance();
            if (app.GetDeviceState() == kDeviceStateStarting) {
                EnterWifiConfigMode();
                return;
            }
            app.ToggleChatState();
        });
    }

    void InitializeEd057tc2Display() {
        Ed057tc2Config epd_cfg = {
            .cs_pin = DISPLAY_CS_PIN,
            .sck_pin = DISPLAY_SCLK_PIN,
            .mosi_pin = DISPLAY_MOSI_PIN,
            .dc_pin = DISPLAY_DC_PIN,
            .rst_pin = DISPLAY_RESET_PIN,
            .busy_pin = DISPLAY_BUSY_PIN,
            .spi_host = SPI2_HOST,
            .spi_hz = DISPLAY_SPI_SCLK_HZ,
        };
        display_ = new Ed057tc2Display(ED057TC2_WIDTH, ED057TC2_HEIGHT, epd_cfg);
    }

    void InitializeCamera() {
        camera_ = new OnDemandOv2640Camera(i2c_bus_, io_expander);
        camera_->SetExplainUrl(KID_PET_VISION_URL_DEFAULT, "");
    }

    void InitializeKidAppHost() {
        kid_host_ = new AudioKidAppHost(display_);
        kid_host_->SetTouchCalibrationHandler([this]() { TriggerTouchCalibration(); });
        kid_host_->SetInkpadAiPraiseHandler([this]() { TriggerInkpadAiPraise(); });
        kid_host_->SetQuickPhotoHandler([this]() { TriggerQuickPhotoExplain(); });
        kid_host_->SetTreasureHuntHandler([this]() { TriggerTreasureHunt(); });
        kid_host_->SetDailyPlanHandler([this]() { TriggerDailyPlan(); });
        kid_host_->SetOtaCheckHandler([this]() { TriggerOtaCheck(); });
        kid_host_->Start();
    }

    void InitializeElanTouch() {
        ElanTouchConfig tcfg = {
            .i2c_bus = i2c_bus_,
            .io_expander = io_expander,
            .rst_exio_mask = TOUCH_ELAN_RST_EXIO,
            .int_pin = TOUCH_ELAN_INT_PIN,
            .i2c_addr = TOUCH_ELAN_I2C_ADDR,
            .scl_speed_hz = TOUCH_ELAN_I2C_SPEED_HZ,
        };
        touch_ = new ElanTouchDriver(tcfg);
        touch_->Start(
            [this]() -> bool {
                return camera_ && static_cast<OnDemandOv2640Camera*>(camera_)->IsBusy();
            },
            [this]() -> bool {
                return display_ && display_->CurrentViewMode() == Ed057tc2Display::ViewMode::Inkpad;
            },
            [this](const elan_touch::TouchEvent& ev) {
                if (kid_host_) kid_host_->OnTouchEvent(ev);
            });
    }

public:
    CustomBoard() :
        boot_button_(BOOT_BUTTON_GPIO) {
        InitializeI2c();
        InitializeTca9555();
        InitializeButtons();
        InitializeEd057tc2Display();
        InitializeCamera();
        InitializeKidAppHost();
        InitializeElanTouch();
        InitializeKeyPoll();
    }

    virtual Led* GetLed() override {
        static CircularStrip led(BUILTIN_LED_GPIO, 7);
        return &led;
    }

    virtual AudioCodec* GetAudioCodec() override {
        static BoxAudioCodec audio_codec(i2c_bus_, AUDIO_INPUT_SAMPLE_RATE, AUDIO_OUTPUT_SAMPLE_RATE,
            AUDIO_I2S_GPIO_MCLK, AUDIO_I2S_GPIO_BCLK, AUDIO_I2S_GPIO_WS, AUDIO_I2S_GPIO_DOUT, AUDIO_I2S_GPIO_DIN, AUDIO_CODEC_PA_PIN, AUDIO_CODEC_ES8311_ADDR, AUDIO_CODEC_ES7210_ADDR, AUDIO_INPUT_REFERENCE);
            return &audio_codec;
    }

    virtual Display* GetDisplay() override {
        return display_;
    }
    
    virtual Backlight* GetBacklight() override {
        return nullptr;
    }

    virtual Camera* GetCamera() override {
        return camera_;
    }
};

DECLARE_BOARD(CustomBoard);
