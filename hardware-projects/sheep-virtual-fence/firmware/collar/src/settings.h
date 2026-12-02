// Runtime settings: changed by CONFIG downlinks, persisted in flash, clamped to config.h limits.
#pragma once
#include <stdint.h>
#include "../config.h"

struct CollarConfig {
  uint16_t cfg_ver = 0;
  uint8_t warn_dist_m = 10;     // start warning tone inside this distance (if moving outward)
  uint8_t near_dist_m = 30;     // GNSS 1 Hz inside this distance
  uint8_t pulse_dist_m = 2;     // pulse only when closer than this to the line (or past it)
  bool stim_enabled = false;    // DEFAULT OFF
  bool learning_mode = true;    // DEFAULT ON: sound only
  uint16_t report_interval_s = 600;
  uint16_t far_interval_s = 30;
  uint16_t rest_interval_s = 900;
  uint16_t pulse_ms = 500;
  uint16_t min_audio_ms = 5000;
  uint8_t max_pulses_event = 3;
  uint8_t max_pulses_day = 20;
  uint16_t max_hacc_dm = 50;    // 5.0 m

  template <typename T> static T clampv(T v, T lo, T hi) { return v < lo ? lo : (v > hi ? hi : v); }

  void clamp() {
    warn_dist_m = clampv<uint8_t>(warn_dist_m, 3, 50);
    near_dist_m = clampv<uint8_t>(near_dist_m, (uint8_t)(warn_dist_m + 5), 200);
    pulse_dist_m = clampv<uint8_t>(pulse_dist_m, 0, warn_dist_m);
    report_interval_s = clampv<uint16_t>(report_interval_s, 60, 3600);
    far_interval_s = clampv<uint16_t>(far_interval_s, 10, 600);
    rest_interval_s = clampv<uint16_t>(rest_interval_s, 60, 3600);
    pulse_ms = clampv<uint16_t>(pulse_ms, 100, STIM_HARD_MAX_PULSE_MS);
    min_audio_ms = clampv<uint16_t>(min_audio_ms, STIM_HARD_MIN_AUDIO_MS, 30000);
    max_pulses_event = clampv<uint8_t>(max_pulses_event, 0, STIM_HARD_MAX_PER_EVENT);
    max_pulses_day = clampv<uint8_t>(max_pulses_day, 0, STIM_HARD_MAX_PER_DAY);
    max_hacc_dm = clampv<uint16_t>(max_hacc_dm, 10, 100);
  }
};
