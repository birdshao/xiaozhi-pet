#ifndef _BOARD_CONFIG_H_
#define _BOARD_CONFIG_H_

#include <driver/gpio.h>
#include <driver/spi_master.h>

#define AUDIO_INPUT_SAMPLE_RATE     24000
#define AUDIO_OUTPUT_SAMPLE_RATE    24000

#define BOOT_BUTTON_GPIO            GPIO_NUM_0
#define BUILTIN_LED_GPIO            GPIO_NUM_38

#define AUDIO_I2S_GPIO_MCLK         GPIO_NUM_12
#define AUDIO_I2S_GPIO_BCLK         GPIO_NUM_13
#define AUDIO_I2S_GPIO_WS           GPIO_NUM_14
#define AUDIO_I2S_GPIO_DIN          GPIO_NUM_15
#define AUDIO_I2S_GPIO_DOUT         GPIO_NUM_16
#define AUDIO_CODEC_PA_PIN          GPIO_NUM_NC
#define AUDIO_INPUT_REFERENCE       true
#define AUDIO_CODEC_ES8311_ADDR     ES8311_CODEC_DEFAULT_ADDR
#define AUDIO_CODEC_ES7210_ADDR     ES7210_CODEC_DEFAULT_ADDR

#define I2C_SCL_IO                  GPIO_NUM_10       
#define I2C_SDA_IO                  GPIO_NUM_11        

#define I2C_ADDRESS                 ESP_IO_EXPANDER_I2C_TCA9555_ADDRESS_000

#define DISPLAY_SDA_PIN             I2C_SDA_IO
#define DISPLAY_SCL_PIN             I2C_SCL_IO

#define DISPLAY_MISO_PIN            GPIO_NUM_NC
#define DISPLAY_MOSI_PIN            GPIO_NUM_9
#define DISPLAY_SCLK_PIN            GPIO_NUM_4
#define DISPLAY_CS_PIN              GPIO_NUM_3
#define DISPLAY_DC_PIN              GPIO_NUM_7
#define DISPLAY_RESET_PIN           GPIO_NUM_5
#define DISPLAY_BUSY_PIN            GPIO_NUM_8
#define DISPLAY_BACKLIGHT_PIN       GPIO_NUM_NC

#define DISPLAY_SPI_SCLK_HZ         (16 * 1000 * 1000)

#define ED057TC2_WIDTH              600
#define ED057TC2_HEIGHT             448

/* 8P ELAN eKTF2536 capacitive touch FPC (shared I2C GPIO11/GPIO10, addr 0x15)
 * Note: Waveshare 2x9 header silkscreen EX1 = TCA9555 EXIO0 (IO_EXPANDER_PIN_NUM_0)! */
#define TOUCH_ELAN_I2C_ADDR         0x15
#define TOUCH_ELAN_I2C_SPEED_HZ     100000
#define TOUCH_ELAN_INT_PIN          GPIO_NUM_6
#define TOUCH_ELAN_RST_EXIO         IO_EXPANDER_PIN_NUM_0

/* Camera pins */
#define CAMERA_PIN_PWDN     GPIO_NUM_NC
#define CAMERA_PIN_RESET    GPIO_NUM_NC
#define CAMERA_PIN_XCLK     GPIO_NUM_43
#define CAMERA_PIN_SIOD     GPIO_NUM_NC
#define CAMERA_PIN_SIOC     GPIO_NUM_NC

#define CAMERA_PIN_D7       GPIO_NUM_48
#define CAMERA_PIN_D6       GPIO_NUM_47
#define CAMERA_PIN_D5       GPIO_NUM_46
#define CAMERA_PIN_D4       GPIO_NUM_45
#define CAMERA_PIN_D3       GPIO_NUM_39
#define CAMERA_PIN_D2       GPIO_NUM_18
#define CAMERA_PIN_D1       GPIO_NUM_17
#define CAMERA_PIN_D0       GPIO_NUM_2
#define CAMERA_PIN_VSYNC    GPIO_NUM_21
#define CAMERA_PIN_HREF     GPIO_NUM_1
#define CAMERA_PIN_PCLK     GPIO_NUM_44

#define XCLK_FREQ_HZ 20000000

/* 1-bit SDMMC TF card slot on Waveshare ESP32-S3-AUDIO-Board */
#define SDMMC_CLK_PIN               GPIO_NUM_40
#define SDMMC_D0_PIN                GPIO_NUM_41
#define SDMMC_CMD_PIN               GPIO_NUM_42

/* Self-hosted xiaozhi-pet multimodal Gemini vision endpoint & V30.1 LAN SSE Hub */
#define KID_PET_VISION_URL_DEFAULT  "http://192.168.1.110:8780/v1/vision/explain"
#define KID_PET_HUB_LAN_BASE        "http://192.168.1.110:8780"




#ifdef CONFIG_AUDIO_BOARD_LCD_JD9853
#define LCD_TYPE_JD9853_SERIAL
#define DISPLAY_WIDTH   320
#define DISPLAY_HEIGHT  172

#define DISPLAY_SWAP_XY true
#define DISPLAY_MIRROR_X false
#define DISPLAY_MIRROR_Y true
#define DISPLAY_INVERT_COLOR    true
#define BACKLIGHT_INVERT false
#define DISPLAY_OFFSET_X  0
#define DISPLAY_OFFSET_Y  0
#endif

#ifdef CONFIG_AUDIO_BOARD_LCD_ST7789
#define LCD_TYPE_ST7789_SERIAL
#define DISPLAY_WIDTH   240
#define DISPLAY_HEIGHT  320

#define DISPLAY_SWAP_XY false
#define DISPLAY_MIRROR_X false
#define DISPLAY_MIRROR_Y false
#define DISPLAY_INVERT_COLOR    true
#define BACKLIGHT_INVERT false
#define DISPLAY_OFFSET_X  0
#define DISPLAY_OFFSET_Y  0
#endif



#endif // _BOARD_CONFIG_H_