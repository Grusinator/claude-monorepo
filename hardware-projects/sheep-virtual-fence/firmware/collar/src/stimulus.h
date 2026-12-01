// Pulse output with layered safety limits. See docs/10-animal-welfare-and-legal.md.
//
// Layers (any one of them stops a pulse):
//   1. config: stim_enabled && !learning_mode           (server; default OFF)
//   2. disarmed_by_command                              (server / field command)
//   3. fix quality + logic preconditions                (FenceLogic only requests when allowed)
//   4. per-event, per-day and min-gap limits            (here, clamped to config.h HARD limits)
//   5. battery >= STIM_MIN_BATT_MV
//   6. boot hold-off (STIM_BOOT_HOLDOFF_MS) and a daily count that survives reboots
//   7. independent supervisor MCU on PB2 (rev3, firmware/supervisor): its own duration, gap,
//      rate and daily limits, and a series MOSFET. A pulse needs BOTH channels (docs/16)
#pragma once
#include <stdint.h>

#include "settings.h"

enum StimResult : uint8_t {
  STIM_DELIVERED = 0,
  STIM_REFUSED_POOR_FIX = 1,
  STIM_REFUSED_NOT_ARMED = 2,
  STIM_REFUSED_LIMIT = 3,
  STIM_REFUSED_BATTERY = 4,
  STIM_REFUSED_TOO_SOON = 5,
};

class Stimulus {
 public:
  void begin();
  bool armed(const CollarConfig& cfg) const;
  StimResult tryPulse(const CollarConfig& cfg, uint8_t pulses_this_event, uint16_t batt_mv,
                      bool fix_fresh, uint32_t now);
  void resetDay() { pulses_today_ = 0; }
  void restoreToday(uint16_t n) { pulses_today_ = n; }
  uint16_t pulsesToday() const { return pulses_today_; }
  bool disarmed = false;  // set by CMD_DISARM, cleared by CMD_REARM (persisted by main)

  // Bench test only (serial console): one pulse ignoring fence state, still with all limits
  // except fence logic and fix. Requires stim_enabled.
  StimResult benchPulse(const CollarConfig& cfg, uint16_t batt_mv, uint32_t now);

 private:
  void fire(uint16_t ms);
  uint8_t countSince(uint32_t now, uint32_t win) const;
  uint32_t recent_[10] = {0};  // start times of the last pulses (rolling 2 min / 1 h limits)
  uint8_t recent_n_ = 0;
  uint16_t pulses_today_ = 0;
  uint32_t last_pulse_ms_ = 0;
  bool ever_pulsed_ = false;
};
