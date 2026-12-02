// FlockFence collar: compile-time configuration and HARD safety limits.
// Values the server can change at runtime live in src/settings.h (and get clamped to these).
#pragma once
#include <Arduino.h>

#define FW_VERSION 0x0100  // 1.0

// ---------------------------------------------------------------- pins (RAK4631 on RAK19007)
// Pin map v1.1 (datasheet review, docs/16 F5/F10): Serial1 = P0.15/P0.16 is the UART of J10
// AND of sensor slots A and D. The RAK12501 GNSS (UART only) uses it in SLOT D, so NOTHING may be
// connected to J10 TX1/RX1. Buzzer and STIM moved to the J11 header.
#define PIN_BUZZER      WB_IO1    // J11 pin 2 "IO1" (P0.17) -> PB1 buzzer driver. Slots A/B stay empty
#define PIN_STIM        WB_A1     // J11 pin 1 "AIN1" (P0.31) used as GPIO -> PB2 (Stimulus option)
#define PIN_GNSS_POWER  WB_IO2    // switches 3V3_S (powers the GNSS module only)
#define GNSS_SERIAL     Serial1   // RAK12501 in slot D: module TXD -> P0.15, RXD <- P0.16
#define GNSS_BAUD       9600      // Quectel L76K default

// GNSS module: RAK12501 (Quectel L76K, NMEA over UART; the default, RAK12500 is end-of-life) or
// RAK12500 (u-blox ZOE-M8Q over I2C in slot C, if you still have one).
#define GNSS_L76K   1
#define GNSS_UBLOX  2
#define GNSS_MODULE GNSS_L76K
// L76K reports HDOP, not an accuracy estimate: hAcc ~= HDOP x 2.5 m (its CEP spec). The 5 m
// poor-fix limit (REQ-SAF-03) therefore means HDOP <= 2.0.
#define GNSS_HDOP_TO_HACC_DM 25
#define PIN_VBAT        WB_A0     // battery divider on RAK19007
#define LIS3DH_ADDR     0x18      // RAK1904 in SLOT C (I2C, polled). 0x19 fallback

// Battery measurement: 3.0 V internal reference, 12-bit ADC, RAK19007 divider.
// Calibrate: measure the battery with a multimeter and adjust VBAT_DIVIDER until DIAG matches.
#define VBAT_MV_PER_LSB (3000.0f / 4096.0f)
#define VBAT_DIVIDER    1.73f

// ---------------------------------------------------------------- LoRa (must match base station)
#define LORA_FREQ_MHZ     869.525f
#define LORA_BW_KHZ       125.0f
#define LORA_SF           9
#define LORA_CR           5        // 4/5
#define LORA_SYNC_WORD    0x12
#define LORA_TX_DBM       20
#define LORA_PREAMBLE     8
#define LORA_TCXO_V       1.8f
#define LORA_RX_WINDOW_MS 2000
#define MAX_DOWNLINKS_PER_SESSION 12
#define DUTY_CYCLE_MAX_MS_PER_HOUR 300000UL  // 300 s/h: below the 10 % (360 s/h) limit of g3

// ---------------------------------------------------------------- GNSS
#define GNSS_FIX_TIMEOUT_MS   30000UL  // give up on a periodic fix after this
#define GNSS_MIN_SATS         6
#define GNSS_FIX_STALE_MS     3000UL   // a fix older than this never drives audio/stimulus
#define REST_AFTER_NO_MOTION_MS (10UL * 60UL * 1000UL)

// ---------------------------------------------------------------- HARD stimulus limits
// These are the outer bounds. Server settings are clamped into them. Do not raise them.
#define STIM_HARD_MAX_PULSE_MS     1000
#define STIM_HARD_MIN_GAP_MS       5000UL
#define STIM_HARD_MAX_PER_EVENT    3
#define STIM_HARD_MAX_PER_DAY      20
#define STIM_HARD_MAX_PER_2MIN     3      // rolling; the supervisor allows 3 per 110 s
#define STIM_HARD_MAX_PER_HOUR     10     // rolling; the supervisor allows 10 per 55 min
#define STIM_HARD_MIN_AUDIO_MS     3000
#define STIM_OUTSIDE_LIMIT_M       5.0f   // never pulse more than this far outside the line
#define STIM_MIN_BATT_MV           3350
#define STIM_BOOT_HOLDOFF_MS       120000UL  // no stimulus for 2 min after any reboot (FMEA F3)
// Request preamble for the independent pulse supervisor (PB2 rev3, docs/04): HIGH, LOW, then
// HIGH for the pulse. The supervisor only enables its switch after seeing this exact pattern,
// so a stuck, floating or toggling STIM line cannot produce a pulse.
#define STIM_PREAMBLE_HIGH_MS      30
#define STIM_PREAMBLE_LOW_MS       30

// ---------------------------------------------------------------- battery ladder (mV)
#define BATT_ECONOMY_MV    3550
#define BATT_CRITICAL_MV   3350
#define BATT_HIBERNATE_MV  3200
#define BATT_RESUME_MV     3500   // leave hibernate above this

// ---------------------------------------------------------------- misc
#define WATCHDOG_S          60
#define MAX_FENCE_VERTICES  64
#define EVENT_QUEUE_LEN     8
#define DEBUG_SERIAL        1
