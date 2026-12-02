#include "audio.h"

#include <Arduino.h>

#include "../config.h"

void Audio::begin() {
  pinMode(PIN_BUZZER, OUTPUT);
  digitalWrite(PIN_BUZZER, LOW);
}

void Audio::warning(uint16_t hz) {
  warning_ = true;
  if (mode_ != OFF) return;  // patterns pause the warning only while they play
  if (hz != warn_hz_ || !playing_) {
    tone(PIN_BUZZER, hz);
    warn_hz_ = hz;
    playing_ = true;
  }
}

void Audio::stopWarning() {
  warning_ = false;
  if (mode_ == OFF && playing_) {
    noTone(PIN_BUZZER);
    digitalWrite(PIN_BUZZER, LOW);
    playing_ = false;
  }
  warn_hz_ = 0;
}

void Audio::locate(uint16_t seconds) {
  mode_ = LOCATE;
  start_ = millis();
  until_ = start_ + (uint32_t)seconds * 1000UL;
}

void Audio::testSweep() {
  mode_ = SWEEP;
  start_ = millis();
  until_ = start_ + 3000;
}

void Audio::chirp(uint8_t count) {
  if (mode_ != OFF) return;
  mode_ = CHIRP;
  chirps_left_ = count;
  start_ = millis();
  until_ = start_ + count * 200UL;
}

void Audio::update(uint32_t now) {
  if (mode_ == OFF) return;
  if ((int32_t)(now - until_) >= 0) {
    mode_ = OFF;
    noTone(PIN_BUZZER);
    digitalWrite(PIN_BUZZER, LOW);
    playing_ = false;
    if (warning_ && warn_hz_) {
      tone(PIN_BUZZER, warn_hz_);
      playing_ = true;
    }
    return;
  }
  const uint32_t t = now - start_;
  switch (mode_) {
    case LOCATE: {  // 2700 Hz double chirp every second
      const uint32_t ph = t % 1000;
      const bool on = ph < 120 || (ph >= 200 && ph < 320);
      if (on && !playing_) { tone(PIN_BUZZER, 2700); playing_ = true; }
      if (!on && playing_) { noTone(PIN_BUZZER); playing_ = false; }
      break;
    }
    case SWEEP:
      tone(PIN_BUZZER, 600 + (uint16_t)(t * 2600UL / 3000UL));
      playing_ = true;
      break;
    case CHIRP: {
      const bool on = (t % 200) < 80;
      if (on && !playing_) { tone(PIN_BUZZER, 2000); playing_ = true; }
      if (!on && playing_) { noTone(PIN_BUZZER); playing_ = false; }
      break;
    }
    default:
      break;
  }
}
