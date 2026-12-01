#include "power.h"

#include <Arduino.h>

#include "../config.h"

void Power::begin() {
  analogReference(AR_INTERNAL_3_0);
  analogReadResolution(12);
  delay(1);
  readBatteryMv();  // first conversion after reference change is unreliable
}

uint16_t Power::readBatteryMv() {
  uint32_t sum = 0;
  for (int i = 0; i < 8; i++) sum += analogRead(PIN_VBAT);
  const float mv = (sum / 8.0f) * VBAT_MV_PER_LSB * VBAT_DIVIDER;
  return (uint16_t)mv;
}

int8_t Power::readTemperatureC() {
  float t = readCPUTemperature();  // nRF52 die temperature, close to the pod temperature at rest
  if (t < -40) t = -40;
  if (t > 85) t = 85;
  return (int8_t)t;
}

bool Power::update(uint16_t mv) {
  PowerLevel next = level_;
  switch (level_) {
    case PWR_NORMAL:
      if (mv < BATT_ECONOMY_MV) next = PWR_ECONOMY;
      break;
    case PWR_ECONOMY:
      if (mv < BATT_CRITICAL_MV) next = PWR_CRITICAL;
      else if (mv > BATT_ECONOMY_MV + 100) next = PWR_NORMAL;
      break;
    case PWR_CRITICAL:
      if (mv < BATT_HIBERNATE_MV) next = PWR_HIBERNATE;
      else if (mv > BATT_CRITICAL_MV + 100) next = PWR_ECONOMY;
      break;
    case PWR_HIBERNATE:
      if (mv > BATT_RESUME_MV) next = PWR_ECONOMY;
      break;
  }
  if (mv < 1000) next = level_;  // ignore nonsense (battery unplugged while on USB)
  const bool changed = next != level_;
  level_ = next;
  return changed;
}

void Power::watchdogStart(uint32_t seconds) {
  NRF_WDT->CONFIG = (WDT_CONFIG_HALT_Pause << WDT_CONFIG_HALT_Pos) |
                    (WDT_CONFIG_SLEEP_Run << WDT_CONFIG_SLEEP_Pos);
  NRF_WDT->CRV = seconds * 32768UL;
  NRF_WDT->RREN = WDT_RREN_RR0_Msk;
  NRF_WDT->TASKS_START = 1;
}

void Power::watchdogFeed() { NRF_WDT->RR[0] = WDT_RR_RR_Reload; }

uint8_t Power::resetReason() {
  const uint32_t r = NRF_POWER->RESETREAS;
  NRF_POWER->RESETREAS = 0xFFFFFFFF;  // clear (write 1 to clear)
  // compress: b0 pin reset, b1 watchdog, b2 soft reset, b3 lockup, b4 wake from off
  uint8_t out = 0;
  if (r & POWER_RESETREAS_RESETPIN_Msk) out |= 0x01;
  if (r & POWER_RESETREAS_DOG_Msk) out |= 0x02;
  if (r & POWER_RESETREAS_SREQ_Msk) out |= 0x04;
  if (r & POWER_RESETREAS_LOCKUP_Msk) out |= 0x08;
  if (r & POWER_RESETREAS_OFF_Msk) out |= 0x10;
  return out;
}
