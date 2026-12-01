#include "stimulus.h"

#include <Arduino.h>

#include "../config.h"

void Stimulus::begin() {
  // Output LOW immediately. PB2 has gate pull-downs, and the supervisor ignores STIM unless it
  // sees the request preamble, so a floating or stuck pin cannot give a pulse.
  pinMode(PIN_STIM, OUTPUT);
  digitalWrite(PIN_STIM, LOW);
}

bool Stimulus::armed(const CollarConfig& cfg) const {
  return cfg.stim_enabled && !cfg.learning_mode && !disarmed && cfg.max_pulses_event > 0 &&
         cfg.max_pulses_day > 0;
}

void Stimulus::fire(uint16_t ms) {
  if (ms > STIM_HARD_MAX_PULSE_MS) ms = STIM_HARD_MAX_PULSE_MS;
  digitalWrite(PIN_STIM, HIGH);  // preamble for the supervisor
  delay(STIM_PREAMBLE_HIGH_MS);
  digitalWrite(PIN_STIM, LOW);
  delay(STIM_PREAMBLE_LOW_MS);
  digitalWrite(PIN_STIM, HIGH);
  delay(ms);
  digitalWrite(PIN_STIM, LOW);
}

uint8_t Stimulus::countSince(uint32_t now, uint32_t win) const {
  uint8_t n = 0;
  for (uint8_t i = 0; i < recent_n_; i++)
    if (now - recent_[i] < win) n++;
  return n;
}

StimResult Stimulus::tryPulse(const CollarConfig& cfg, uint8_t pulses_this_event, uint16_t batt_mv,
                              bool fix_fresh, uint32_t now) {
  if (!armed(cfg)) return STIM_REFUSED_NOT_ARMED;
  if (!fix_fresh) return STIM_REFUSED_POOR_FIX;
  const uint8_t max_event = min<uint8_t>(cfg.max_pulses_event, STIM_HARD_MAX_PER_EVENT);
  const uint8_t max_day = min<uint8_t>(cfg.max_pulses_day, STIM_HARD_MAX_PER_DAY);
  if (pulses_this_event >= max_event || pulses_today_ >= max_day) return STIM_REFUSED_LIMIT;
  if (countSince(now, 120000UL) >= STIM_HARD_MAX_PER_2MIN) return STIM_REFUSED_LIMIT;
  if (countSince(now, 3600000UL) >= STIM_HARD_MAX_PER_HOUR) return STIM_REFUSED_LIMIT;
  if (batt_mv < STIM_MIN_BATT_MV) return STIM_REFUSED_BATTERY;
  if (now < STIM_BOOT_HOLDOFF_MS) return STIM_REFUSED_TOO_SOON;
  if (ever_pulsed_ && now - last_pulse_ms_ < STIM_HARD_MIN_GAP_MS) return STIM_REFUSED_TOO_SOON;

  fire(cfg.pulse_ms);
  last_pulse_ms_ = millis();
  ever_pulsed_ = true;
  pulses_today_++;
  if (recent_n_ < 10) recent_[recent_n_++] = now;
  else {
    for (uint8_t i = 1; i < 10; i++) recent_[i - 1] = recent_[i];
    recent_[9] = now;
  }
  return STIM_DELIVERED;
}

StimResult Stimulus::benchPulse(const CollarConfig& cfg, uint16_t batt_mv, uint32_t now) {
  if (!cfg.stim_enabled || disarmed) return STIM_REFUSED_NOT_ARMED;
  if (batt_mv < STIM_MIN_BATT_MV) return STIM_REFUSED_BATTERY;
  if (now < STIM_BOOT_HOLDOFF_MS) return STIM_REFUSED_TOO_SOON;
  if (ever_pulsed_ && now - last_pulse_ms_ < STIM_HARD_MIN_GAP_MS) return STIM_REFUSED_TOO_SOON;
  fire(cfg.pulse_ms);
  last_pulse_ms_ = millis();
  ever_pulsed_ = true;
  return STIM_DELIVERED;
}
