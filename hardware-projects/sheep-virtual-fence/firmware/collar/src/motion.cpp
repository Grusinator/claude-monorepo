#include "motion.h"

#include <Arduino.h>
#include <Wire.h>

#include "../config.h"

// LIS3DH registers
#define REG_WHO_AM_I 0x0F  // = 0x33
#define REG_CTRL1 0x20
#define REG_CTRL2 0x21
#define REG_CTRL3 0x22
#define REG_CTRL4 0x23
#define REG_CTRL5 0x24
#define REG_REFERENCE 0x26
#define REG_INT1_CFG 0x30
#define REG_INT1_SRC 0x31
#define REG_INT1_THS 0x32
#define REG_INT1_DUR 0x33

bool Motion::write(uint8_t reg, uint8_t val) {
  Wire.beginTransmission(addr_);
  Wire.write(reg);
  Wire.write(val);
  return Wire.endTransmission() == 0;
}

bool Motion::read(uint8_t reg, uint8_t& val) {
  Wire.beginTransmission(addr_);
  Wire.write(reg);
  if (Wire.endTransmission(false) != 0) return false;
  if (Wire.requestFrom(addr_, (uint8_t)1) != 1) return false;
  val = Wire.read();
  return true;
}

bool Motion::begin() {
  Wire.begin();
  uint8_t who = 0;
  ok_ = false;
  const uint8_t candidates[] = {(uint8_t)LIS3DH_ADDR, (uint8_t)0x19};
  for (uint8_t a : candidates) {
    addr_ = a;
    if (read(REG_WHO_AM_I, who) && who == 0x33) { ok_ = true; break; }
  }
  if (!ok_) return false;
  write(REG_CTRL1, 0x2F);     // 10 Hz, low-power mode, X/Y/Z enabled (~6 uA)
  write(REG_CTRL2, 0x01);     // high-pass filter on interrupt 1 (ignore gravity/orientation)
  write(REG_CTRL3, 0x40);     // IA1 routed to INT1 pin (optional wake source)
  write(REG_CTRL4, 0x00);     // +-2 g
  write(REG_CTRL5, 0x08);     // latch interrupt 1 until INT1_SRC is read
  write(REG_INT1_THS, 0x06);  // ~96 mg in LP mode (16 mg/LSB): walking, grazing head moves
  write(REG_INT1_DUR, 0x01);
  uint8_t dummy;
  read(REG_REFERENCE, dummy);  // reset HP filter
  write(REG_INT1_CFG, 0x2A);  // OR of X/Y/Z high events
  read(REG_INT1_SRC, dummy);  // clear
  return true;
}

bool Motion::poll() {
  if (!ok_) return false;
  uint8_t src = 0;
  if (!read(REG_INT1_SRC, src)) return false;
  return (src & 0x40) != 0;  // IA: interrupt active (latched)
}
