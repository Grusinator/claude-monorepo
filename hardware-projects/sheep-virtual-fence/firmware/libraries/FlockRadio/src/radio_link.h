// SX1262 inside the RAK4631, driven with RadioLib. Shared by collar and base station.
#pragma once
#include <stddef.h>
#include <stdint.h>

class RadioLink {
 public:
  bool begin(float freq_mhz, float bw_khz, uint8_t sf, uint8_t cr, uint8_t sync, int8_t dbm,
             uint16_t preamble, float tcxo_v);
  // Blocking transmit. Returns RadioLib status (0 = OK).
  int transmit(const uint8_t* buf, size_t len);
  // Blocking receive with timeout. Returns length (>0) or 0 on timeout/error.
  size_t receive(uint8_t* buf, size_t cap, uint32_t timeout_ms);
  // Continuous receive (base station): start once, then poll available().
  void startReceive();
  bool available() const;
  size_t read(uint8_t* buf, size_t cap);
  void sleep();
  float lastRssi() const { return rssi_; }
  float lastSnr() const { return snr_; }
  uint32_t airtimeMs(size_t len);
  // Airtime used in the current rolling hour (duty-cycle guard).
  uint32_t airtimeThisHour();

 private:
  float rssi_ = 0, snr_ = 0;
  uint32_t hour_start_ = 0, hour_airtime_ = 0;
};
