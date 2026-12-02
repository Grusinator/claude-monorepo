// Buzzer: warning tone with variable pitch, plus non-blocking patterns (locate, test, chirps).
#pragma once
#include <stdint.h>

class Audio {
 public:
  void begin();
  void warning(uint16_t hz);    // continuous tone at hz (call on each fix)
  void stopWarning();
  void locate(uint16_t seconds);  // repeated double-chirps so you can find the sheep
  void testSweep();               // 3 s sweep 600 -> 3200 Hz
  void chirp(uint8_t count);      // short status chirps (boot, fence applied)
  void update(uint32_t now);      // drive patterns; call often (>= 20 Hz while active)
  bool busy() const { return mode_ != OFF || warning_; }

 private:
  enum Mode : uint8_t { OFF, LOCATE, SWEEP, CHIRP };
  Mode mode_ = OFF;
  bool warning_ = false;
  uint16_t warn_hz_ = 0;
  uint32_t until_ = 0, start_ = 0;
  uint8_t chirps_left_ = 0;
  bool playing_ = false;
};
