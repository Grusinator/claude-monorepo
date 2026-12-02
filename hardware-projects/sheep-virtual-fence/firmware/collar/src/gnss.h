// GNSS wrapper: RAK12501 (Quectel L76K, NMEA/UART, default) or RAK12500 (u-blox ZOE-M8Q, I2C).
// Continuous 1 Hz near the line, or periodic hot-start fixes. Module chosen by GNSS_MODULE.
#pragma once
#include <stdint.h>
#include "fence_logic.h"

class Gnss {
 public:
  bool begin();
  bool ok() const { return ok_; }
  // Non-blocking: returns true and fills `fix` when a new PVT solution has arrived.
  bool poll(FixInfo& fix);
  // Put the receiver into backup (keeps ephemeris for a hot start) for `ms`.
  void sleepFor(uint32_t ms);
  // Cut 3V3_S completely (hibernate). Next begin() is a warm/cold start.
  void powerDown();
  bool asleep(uint32_t now) const { return asleep_ && (int32_t)(wake_at_ - now) > 0; }
  // Unix time from the receiver, 0 if unknown.
  uint32_t unixTime() const { return unix_; }

 private:
  bool ok_ = false;
  bool asleep_ = false;
  uint32_t wake_at_ = 0;
  uint32_t unix_ = 0;
};
