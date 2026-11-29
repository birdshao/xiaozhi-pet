#include "kid_app/sd_update.h"

#include "driver/usb_serial_jtag.h"
#include "driver/usb_serial_jtag_vfs.h"
#include "esp_log.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

namespace kid_app {
namespace {

// Keep room for KPB2's nested graph and segment checks and the FatFs/SDMMC
// read stack. The previous 6 KiB stack overflowed during KPB2 validation.
constexpr uint32_t kUsbUpdateStackBytes = 10 * 1024;

void Run(void* mounted_root) {
    usb_serial_jtag_driver_config_t config{};
    config.rx_buffer_size = 2048;
    config.tx_buffer_size = 512;
    if (!usb_serial_jtag_is_driver_installed() && usb_serial_jtag_driver_install(&config) != ESP_OK) {
        ESP_LOGW("kid_sd_usb", "USB serial driver unavailable");
        vTaskDelete(nullptr);
        return;
    }
    // Existing application logs and updater replies share the same driver.
    usb_serial_jtag_vfs_use_driver();
    SdUpdate update(static_cast<const char*>(mounted_root));
    char line[SdUpdate::kLineBytes];
    char buffer[128];
    size_t used = 0;
    bool discard = false;
    bool had_input = false;
    TickType_t last = xTaskGetTickCount();
    for (;;) {
        const int count = usb_serial_jtag_read_bytes(buffer, sizeof(buffer), pdMS_TO_TICKS(200));
        const TickType_t now = xTaskGetTickCount();
        if (count > 0) {
            last = now;
            had_input = true;
        } else if (had_input && now - last >= pdMS_TO_TICKS(15000)) {
            update.Cancel();
            used = 0;
            discard = false;
            had_input = false;
        }
        for (int i = 0; i < count; ++i) {
            const char ch = buffer[i];
            if (ch == '\n') {
                if (!discard) {
                    if (used && line[used - 1] == '\r') --used;
                    const std::string_view command(line, used);
                    char reply[80];
                    update.Handle(command, reply);
                    if (reply[0]) {
                        // Start on a fresh line even if a console write had no LF.
                        char framed[81];
                        const int length = std::snprintf(framed, sizeof(framed), "\n%s", reply);
                        if (length > 0 && static_cast<size_t>(length) < sizeof(framed))
                            usb_serial_jtag_write_bytes(framed, length, pdMS_TO_TICKS(100));
                        if (command == "TUP1 END")
                            ESP_LOGI("kid_sd_usb", "PET_USB_UPDATE_END stack_free_bytes=%u",
                                     static_cast<unsigned>(uxTaskGetStackHighWaterMark(nullptr)));
                    }
                }
                used = 0;
                discard = false;
            } else if (!discard) {
                if (used < sizeof(line)) line[used++] = ch;
                else discard = true;
            }
        }
    }
}

}  // namespace

void StartUsbSdUpdate(bool mounted) {
    static char root[] = "/sdcard";
    if (xTaskCreate(&Run, "pet_sd_usb", kUsbUpdateStackBytes,
                    mounted ? root : nullptr, 2, nullptr) != pdPASS)
        ESP_LOGW("kid_sd_usb", "USB update task unavailable");
}

}  // namespace kid_app
