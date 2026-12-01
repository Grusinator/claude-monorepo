#include "radio_link.h"

#include <Arduino.h>
#include <RadioLib.h>
#include <SPI.h>

// RAK4631 internal SX1262 wiring (fixed by the module)
#define LORA_NSS 42
#define LORA_DIO1 47
#define LORA_RESET 38
#define LORA_BUSY 46
#define LORA_SCK 43
#define LORA_MISO 45
#define LORA_MOSI 44
#define LORA_POWER_EN 37  // antenna switch supply

// The LoRa SPI pins are not the WisBlock SPI pins, so use a dedicated SPIM instance.
static SPIClass loraSPI(NRF_SPIM2, LORA_MISO, LORA_SCK, LORA_MOSI);
static SX1262 radio = new Module(LORA_NSS, LORA_DIO1, LORA_RESET, LORA_BUSY, loraSPI);
static volatile bool dio1_flag = false;

static void onDio1() { dio1_flag = true; }

bool RadioLink::begin(float freq_mhz, float bw_khz, uint8_t sf, uint8_t cr, uint8_t sync,
                      int8_t dbm, uint16_t preamble, float tcxo_v) {
  pinMode(LORA_POWER_EN, OUTPUT);
  digitalWrite(LORA_POWER_EN, HIGH);
  delay(10);
  loraSPI.begin();
  int st = radio.begin(freq_mhz, bw_khz, sf, cr, sync, dbm, preamble, tcxo_v, false);
  if (st != RADIOLIB_ERR_NONE) return false;
  radio.setDio2AsRfSwitch(true);
  radio.setCurrentLimit(140.0);
  radio.setCRC(true);
  radio.setDio1Action(onDio1);
  hour_start_ = millis();
  return true;
}

uint32_t RadioLink::airtimeMs(size_t len) { return radio.getTimeOnAir(len) / 1000; }

uint32_t RadioLink::airtimeThisHour() {
  if (millis() - hour_start_ > 3600000UL) {
    hour_start_ = millis();
    hour_airtime_ = 0;
  }
  return hour_airtime_;
}

int RadioLink::transmit(const uint8_t* buf, size_t len) {
  airtimeThisHour();
  hour_airtime_ += airtimeMs(len);
  dio1_flag = false;
  int st = radio.transmit(const_cast<uint8_t*>(buf), len);
  dio1_flag = false;
  return st;
}

size_t RadioLink::receive(uint8_t* buf, size_t cap, uint32_t timeout_ms) {
  dio1_flag = false;
  if (radio.startReceive() != RADIOLIB_ERR_NONE) return 0;
  const uint32_t t0 = millis();
  while (!dio1_flag && millis() - t0 < timeout_ms) delay(5);
  if (!dio1_flag) {
    radio.standby();
    return 0;
  }
  return read(buf, cap);
}

void RadioLink::startReceive() {
  dio1_flag = false;
  radio.startReceive();
}

bool RadioLink::available() const { return dio1_flag; }

size_t RadioLink::read(uint8_t* buf, size_t cap) {
  dio1_flag = false;
  size_t len = radio.getPacketLength();
  if (len == 0 || len > cap) {
    radio.startReceive();
    return 0;
  }
  int st = radio.readData(buf, len);
  rssi_ = radio.getRSSI();
  snr_ = radio.getSNR();
  if (st != RADIOLIB_ERR_NONE) return 0;  // CRC error etc.
  return len;
}

void RadioLink::sleep() { radio.sleep(); }
