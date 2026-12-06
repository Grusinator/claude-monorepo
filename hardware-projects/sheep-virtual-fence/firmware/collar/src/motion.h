// RAK1904 / LIS3DH motion detection by direct register access (no library needed).
// The latched high-pass interrupt flag is polled once per loop, so no interrupt wire is required.
#pragma once
#include <stdint.h>

class Motion {
 public:
  bool begin();
  bool ok() const { return ok_; }
  // Returns true if motion above threshold happened since the last call.
  bool poll();

 private:
  bool write(uint8_t reg, uint8_t val);
  bool read(uint8_t reg, uint8_t& val);
  uint8_t addr_ = 0x18;
  bool ok_ = false;
};
