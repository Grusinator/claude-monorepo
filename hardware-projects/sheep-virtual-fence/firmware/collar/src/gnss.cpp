#include "gnss.h"

#include <Arduino.h>
#include "../config.h"

#if GNSS_MODULE == GNSS_UBLOX
#include <SparkFun_u-blox_GNSS_Arduino_Library.h>  // v2.x
#include <Wire.h>

static SFE_UBLOX_GNSS ublox;

bool Gnss::begin() {
  pinMode(PIN_GNSS_POWER, OUTPUT);
  digitalWrite(PIN_GNSS_POWER, LOW);
  delay(200);
  digitalWrite(PIN_GNSS_POWER, HIGH);
  delay(1000);

  Wire.begin();
  ok_ = false;
  for (int attempt = 0; attempt < 3 && !ok_; attempt++) {
    ok_ = ublox.begin(Wire);
    if (!ok_) delay(500);
  }
  if (!ok_) return false;

  ublox.setI2COutput(COM_TYPE_UBX);
  ublox.setNavigationFrequency(1);
  ublox.setDynamicModel(DYN_MODEL_PEDESTRIAN);  // sheep move like walkers
  ublox.setAutoPVT(true);
  // GPS + Galileo + GLONASS + BeiDou with SBAS (EGNOS) are the M8 defaults. Keep them.
  ublox.saveConfiguration();
  asleep_ = false;
  return true;
}

bool Gnss::poll(FixInfo& fix) {
  if (!ok_ || asleep_) {
    // the receiver wakes by itself at the end of its backup period
    if (asleep_ && (int32_t)(wake_at_ - millis()) <= 0) asleep_ = false;
    if (asleep_ || !ok_) return false;
  }
  if (!ublox.getPVT()) return false;

  const uint8_t fix_type = ublox.getFixType();
  fix.valid = ublox.getGnssFixOk() && fix_type >= 3;
  fix.lat = ublox.getLatitude();
  fix.lon = ublox.getLongitude();
  const uint32_t hacc_mm = ublox.getHorizontalAccEst();
  fix.hacc_dm = hacc_mm / 100 > 65535 ? 65535 : (uint16_t)(hacc_mm / 100);
  fix.sats = ublox.getSIV();
  fix.ms = millis();
  if (ublox.getTimeValid() && ublox.getDateValid()) unix_ = ublox.getUnixEpoch();
  return true;
}

void Gnss::sleepFor(uint32_t ms) {
  if (!ok_ || ms < 5000) return;
  // UBX-RXM-PMREQ: backup mode, wakes automatically after `ms`. RTC + ephemeris are kept,
  // so the next fix is a hot start (~1-2 s).
  if (ublox.powerOff(ms)) {
    asleep_ = true;
    wake_at_ = millis() + ms + 500;
  }
}

void Gnss::powerDown() {
  digitalWrite(PIN_GNSS_POWER, LOW);
  ok_ = false;
  asleep_ = false;
}

#elif GNSS_MODULE == GNSS_L76K
// ------------------------------------------------------------------------------------------
// RAK12501 / Quectel L76K: NMEA 0183 at 9600 baud on Serial1 (slot D). We parse GGA (fix,
// position, satellites, HDOP, UTC time) and RMC (date). Between periodic fixes 3V3_S is switched
// off; the module keeps its RTC and ephemeris on VDD backup (7 uA "power saving" per datasheet),
// so the next fix should be a hot start. Verify the hot-start time on the bench (REQ-PWR-05).
// ------------------------------------------------------------------------------------------
static char line[100];
static uint8_t len = 0;
static uint32_t rmcDate = 0;  // ddmmyy, 0 = unknown

static int hexv(char c) { return c >= '0' && c <= '9' ? c - '0' : (c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1); }

static bool checksumOk(const char* s) {
  const char* star = strchr(s, '*');
  if (s[0] != '$' || !star || !star[1] || !star[2]) return false;
  uint8_t c = 0;
  for (const char* p = s + 1; p < star; p++) c ^= (uint8_t)*p;
  return hexv(star[1]) == (c >> 4) && hexv(star[2]) == (c & 0x0F);
}

// field i (0 = sentence id) of a comma-separated sentence, copied into out
static bool field(const char* s, uint8_t i, char* out, uint8_t n) {
  const char* p = s;
  for (uint8_t k = 0; k < i; k++) {
    p = strchr(p, ',');
    if (!p) return false;
    p++;
  }
  uint8_t j = 0;
  while (*p && *p != ',' && *p != '*' && j < n - 1) out[j++] = *p++;
  out[j] = 0;
  return true;
}

// ddmm.mmmm + hemisphere -> 1e-7 degrees
static int32_t toE7(const char* v, const char* hemi, uint8_t degDigits) {
  if (!v[0]) return 0;
  char d[4] = {0};
  memcpy(d, v, degDigits);
  const double deg = atof(d) + atof(v + degDigits) / 60.0;
  int32_t e7 = (int32_t)lround(deg * 1e7);
  return (hemi[0] == 'S' || hemi[0] == 'W') ? -e7 : e7;
}

static uint32_t unixFrom(uint32_t ddmmyy, const char* hhmmss) {
  const int dd = ddmmyy / 10000, mm = (ddmmyy / 100) % 100, yy = 2000 + ddmmyy % 100;
  const int h = (hhmmss[0] - '0') * 10 + hhmmss[1] - '0';
  const int mi = (hhmmss[2] - '0') * 10 + hhmmss[3] - '0';
  const int se = (hhmmss[4] - '0') * 10 + hhmmss[5] - '0';
  // days since 1970-01-01 (civil-from-days inverse, valid 2000-2099)
  int y = yy - (mm <= 2), m = mm + (mm <= 2 ? 9 : -3);
  const long era = y / 400, yoe = y - era * 400;
  const long doy = (153 * m + 2) / 5 + dd - 1, doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
  const long days = era * 146097 + doe - 719468;
  return (uint32_t)(days * 86400L + h * 3600L + mi * 60L + se);
}

bool Gnss::begin() {
  pinMode(PIN_GNSS_POWER, OUTPUT);
  digitalWrite(PIN_GNSS_POWER, HIGH);
  GNSS_SERIAL.begin(GNSS_BAUD);
  // the module talks within ~1 s of power-up: wait for one valid sentence to confirm it is there
  ok_ = false;
  const uint32_t t0 = millis();
  len = 0;
  while (millis() - t0 < 2500 && !ok_) {
    while (GNSS_SERIAL.available()) {
      const char c = GNSS_SERIAL.read();
      if (c == '$') len = 0;
      if (len < sizeof(line) - 1) line[len++] = c;
      if (c == '\n') {
        line[len] = 0;
        if (checksumOk(line)) ok_ = true;
        len = 0;
      }
    }
    delay(5);
  }
  asleep_ = false;
  return ok_;
}

bool Gnss::poll(FixInfo& fix) {
  if (asleep_) {
    if ((int32_t)(wake_at_ - millis()) > 0) return false;
    begin();  // power back on: hot start
  }
  if (!ok_) return false;
  bool got = false;
  while (GNSS_SERIAL.available()) {
    const char c = GNSS_SERIAL.read();
    if (c == '$') len = 0;
    if (len < sizeof(line) - 1) line[len++] = c;
    if (c != '\n') continue;
    line[len] = 0;
    len = 0;
    if (!checksumOk(line)) continue;
    char id[8], a[16], b[16], q[4], t[12];
    field(line, 0, id, sizeof(id));
    const char* type = id + 3;  // skip talker ($GP, $GN, $BD...)
    if (!strcmp(type, "RMC")) {
      char st[4], dt[8];
      field(line, 2, st, sizeof(st));
      field(line, 9, dt, sizeof(dt));
      rmcDate = (st[0] == 'A' && strlen(dt) == 6) ? (uint32_t)atol(dt) : rmcDate;
    } else if (!strcmp(type, "GGA")) {
      char lat[16], ns[3], lon[16], ew[3], sats[4], hdop[8];
      field(line, 1, t, sizeof(t));
      field(line, 2, lat, sizeof(lat));
      field(line, 3, ns, sizeof(ns));
      field(line, 4, lon, sizeof(lon));
      field(line, 5, ew, sizeof(ew));
      field(line, 6, q, sizeof(q));
      field(line, 7, sats, sizeof(sats));
      field(line, 8, hdop, sizeof(hdop));
      const int quality = atoi(q);
      fix.valid = quality >= 1 && lat[0] && lon[0];
      fix.lat = toE7(lat, ns, 2);
      fix.lon = toE7(lon, ew, 3);
      fix.sats = (uint8_t)atoi(sats);
      const float h = hdop[0] ? atof(hdop) : 99.0f;
      const float dm = h * GNSS_HDOP_TO_HACC_DM;
      fix.hacc_dm = dm > 65535 ? 65535 : (uint16_t)dm;
      fix.ms = millis();
      if (rmcDate && strlen(t) >= 6) unix_ = unixFrom(rmcDate, t);
      got = true;
    }
    (void)a; (void)b;
  }
  return got;
}

void Gnss::sleepFor(uint32_t ms) {
  if (!ok_ || ms < 5000) return;
  digitalWrite(PIN_GNSS_POWER, LOW);  // module keeps RTC + ephemeris on VDD backup
  GNSS_SERIAL.end();
  asleep_ = true;
  wake_at_ = millis() + ms;
}

void Gnss::powerDown() {
  digitalWrite(PIN_GNSS_POWER, LOW);
  GNSS_SERIAL.end();
  ok_ = false;
  asleep_ = false;
}
#else
#error "Set GNSS_MODULE in config.h"
#endif
