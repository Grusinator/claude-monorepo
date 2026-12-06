// Battery measurement, power level ladder, watchdog.
#pragma once
#include <stdint.h>

enum PowerLevel : uint8_t { PWR_NORMAL = 0, PWR_ECONOMY = 1, PWR_CRITICAL = 2, PWR_HIBERNATE = 3 };

class Power {
 public:
  void begin();
  uint16_t readBatteryMv();
  int8_t readTemperatureC();
  // Updates the level with hysteresis. Returns true if the level changed.
  bool update(uint16_t mv);
  PowerLevel level() const { return level_; }

  static void watchdogStart(uint32_t seconds);
  static void watchdogFeed();
  static uint8_t resetReason();

 private:
  PowerLevel level_ = PWR_NORMAL;
};
