// FlockFence collar firmware
// Hardware: RAK4631 + RAK19007 + RAK12500 (slot A) + RAK1904 (slot C) + buzzer + pulse gate.
// Build: firmware/scripts/build.ps1 collar   (see docs/07-firmware-flashing.md)
//
// Main loop (wakes every 1 s, or every 20 ms while a sound plays):
//   battery -> motion -> GNSS (continuous near the fence / periodic far away) -> fence logic
//   -> audio / stimulus -> queued events -> periodic STATUS -> downlink window -> sleep (delay)

#include <Arduino.h>
#include <radio_link.h>

#include "config.h"
#if __has_include("secrets.h")
#include "secrets.h"
#else
#error "secrets.h missing: run  python tools/provision.py --id <n> --name <name>  (docs/07)"
#endif

#include "src/audio.h"
#include "src/fence_logic.h"
#include "src/geofence.h"
#include "src/gnss.h"
#include "src/motion.h"
#include "src/power.h"
#include "src/proto.h"
#include "src/settings.h"
#include "src/stimulus.h"
#include "src/storage.h"

using namespace proto;

// ------------------------------------------------------------------ state
static CollarConfig cfg;
static Geofence fence;
static uint16_t fenceVer = 0;
static FenceLogic logic;
static Gnss gnss;
static RadioLink radio;
static Audio audio;
static Stimulus stim;
static Power power;
static Motion motion;
static PersistState pstate;

static uint32_t upCounter = 0;
static uint32_t lastDownCounter = 0;
static uint8_t resetReason = 0;
static bool rebootPending = false;

static uint32_t unixBase = 0, unixBaseMs = 0;
static FixInfo lastFix = {false, 0, 0, 0xFFFF, 0, 0};
static FixInfo lastGoodFix = {false, 0, 0, 0xFFFF, 0, 0};
static bool everGoodFix = false;

static uint16_t battMv = 0;
static uint32_t lastBattMs = 0;
static uint16_t warnToday = 0;
static uint32_t currentDay = 0;
static StimState stimState;  // persisted daily pulse count (survives reboots)
static uint16_t activitySec = 0;
static uint32_t lastMotionMs = 0;
static bool inhibitReported = false;

// Hardware-in-the-loop test mode (serial console, see docs/15-testing-lab.md)
static bool simGnss = false;     // SIM ON: real GNSS ignored, fixes come from "FIX" lines
static uint16_t simBattMv = 0;   // BATT <mv>: override battery reading (0 = real)
static bool radioMuted = false;  // RADIO OFF: no transmissions (bench without base station)
static uint16_t lastAudioHz = 0;

static uint32_t nextReportMs = 0;
static uint32_t nextFixMs = 0;
static bool fixWindowOpen = false;
static uint32_t fixWindowStart = 0;

struct PendingEvent {
  uint8_t code, arg;
  int32_t lat, lon;
  int16_t dist;
  uint16_t batt;
};
static PendingEvent evq[EVENT_QUEUE_LEN];
static uint8_t evHead = 0, evCount = 0;

struct FenceRx {
  bool active = false;
  uint16_t ver = 0;
  uint8_t count = 0, total = 0, mask = 0;
  LatLonE7 v[MAX_FENCE_VERTICES];
};
static FenceRx frx;
static Geofence fenceTmp;

#if DEBUG_SERIAL
#define LOG(...) Serial.printf(__VA_ARGS__)
#else
#define LOG(...)
#endif

// ------------------------------------------------------------------ helpers
static uint32_t unixNow() { return unixBase ? unixBase + (millis() - unixBaseMs) / 1000 : 0; }
static void setUnix(uint32_t t) {
  if (t > 1700000000UL) {
    unixBase = t;
    unixBaseMs = millis();
  }
}

static bool goodFix(const FixInfo& f) {
  return f.valid && f.sats >= GNSS_MIN_SATS && f.hacc_dm <= cfg.max_hacc_dm;
}

static int16_t distDm() {
  if (!logic.distanceKnown()) return DIST_UNKNOWN;
  float d = logic.distanceM() * 10.0f;
  if (d > 32767) d = 32767;
  if (d < -32767) d = -32767;
  return (int16_t)d;
}

static uint32_t nextCounter() {
  upCounter++;
  if (upCounter >= pstate.counter_reserve) {
    pstate.counter_reserve = upCounter + 256;
    storage::saveState(pstate);
  }
  return upCounter;
}

static void queueEvent(uint8_t code, uint8_t arg = 0) {
  if (evCount == EVENT_QUEUE_LEN) {  // drop oldest
    evHead = (evHead + 1) % EVENT_QUEUE_LEN;
    evCount--;
  }
  PendingEvent& e = evq[(evHead + evCount) % EVENT_QUEUE_LEN];
  e = {code, arg, lastGoodFix.lat, lastGoodFix.lon, distDm(), battMv};
  evCount++;
  LOG("EVENT %u arg %u d=%.1f\n", code, arg, logic.distanceM());
}

static uint8_t statusFlags() {
  uint8_t f = 0;
  if (goodFix(lastFix) && millis() - lastFix.ms < 60000) f |= 0x01;
  if (stim.armed(cfg)) f |= 0x02;
  if (cfg.learning_mode) f |= 0x04;
  if (power.level() == PWR_ECONOMY) f |= 0x08;
  if (power.level() >= PWR_CRITICAL) f |= 0x10;
  if (millis() - lastMotionMs < 60000) f |= 0x20;
  if (stim.disarmed) f |= 0x40;
  if (motion.ok()) f |= 0x80;
  return f;
}

static uint32_t reportIntervalMs() {
  uint32_t s = cfg.report_interval_s;
  if (logic.state() == ST_ESCAPED) s = 120;
  if (power.level() == PWR_ECONOMY && s < 1800) s = 1800;
  if (power.level() >= PWR_CRITICAL && s < 3600) s = 3600;
  return s * 1000UL;
}

static uint32_t periodicIntervalMs(bool resting) {
  uint32_t s = resting ? cfg.rest_interval_s : cfg.far_interval_s;
  if (power.level() == PWR_ECONOMY && s < 120) s = 120;
  if (power.level() >= PWR_CRITICAL && s < 300) s = 300;
  return s * 1000UL;
}

// ------------------------------------------------------------------ radio
static void handleDownlink(uint8_t type, const uint8_t* pl, size_t plen, bool& more);

static bool transmitFrame(uint8_t type, const uint8_t* payload, size_t plen) {
  if (radioMuted) {
    LOG("TX muted type 0x%02X\n", type);
    return false;
  }
  uint8_t frame[MAX_FRAME];
  const size_t n = seal(DEVICE_KEY, type, DEVICE_ID, nextCounter(), DIR_UP, payload, plen, frame,
                        sizeof(frame));
  if (!n) return false;
  if (radio.airtimeThisHour() + radio.airtimeMs(n) > DUTY_CYCLE_MAX_MS_PER_HOUR) {
    LOG("duty cycle guard: skip TX\n");
    return false;
  }
  const int st = radio.transmit(frame, n);
  LOG("TX type 0x%02X len %u st %d\n", type, (unsigned)n, st);
  return st == 0;
}

static void sendPull() {
  uint8_t pl[8];
  Writer w(pl, sizeof(pl));
  w.u16(fenceVer);
  w.u16(cfg.cfg_ver);
  w.u16(frx.active ? frx.ver : 0);
  uint8_t next = 0xFF;
  if (frx.active) {
    for (uint8_t i = 0; i < frx.count; i++)
      if (!(frx.mask & (1 << i))) { next = i; break; }
  }
  w.u8(next);
  transmitFrame(UP_PULL, pl, w.len);
}

// Receive window(s) after an uplink. Follows MORE flags with PULL requests.
static void downlinkSession() {
  for (int i = 0; i < MAX_DOWNLINKS_PER_SESSION; i++) {
    Power::watchdogFeed();
    uint8_t buf[MAX_FRAME];
    const size_t n = radio.receive(buf, sizeof(buf), LORA_RX_WINDOW_MS);
    if (!n) break;
    if (n < HEADER_LEN || buf[0] != VERSION) continue;
    const uint16_t dev = buf[2] | (buf[3] << 8);
    if (dev != DEVICE_ID) continue;  // another collar's downlink
    uint8_t type;
    uint16_t dev2;
    uint32_t ctr;
    uint8_t pl[MAX_PAYLOAD];
    size_t plen;
    if (!unseal(DEVICE_KEY, DIR_DOWN, buf, n, type, dev2, ctr, pl, plen)) {
      LOG("downlink auth fail\n");
      break;
    }
    if (ctr <= lastDownCounter) {
      LOG("downlink replay %lu\n", (unsigned long)ctr);
      break;
    }
    lastDownCounter = ctr;
    bool more = false;
    handleDownlink(type, pl, plen, more);
    if (!more) break;
    sendPull();
  }
  radio.sleep();
  if (rebootPending) {
    delay(100);
    NVIC_SystemReset();
  }
}

static bool uplink(uint8_t type, const uint8_t* payload, size_t plen) {
  if (!transmitFrame(type, payload, plen)) {
    radio.sleep();
    return false;
  }
  downlinkSession();
  return true;
}

static void sendHello() {
  uint8_t pl[8];
  Writer w(pl, sizeof(pl));
  w.u16(FW_VERSION);
  w.u8(resetReason);
  w.u16(fenceVer);
  w.u16(cfg.cfg_ver);
  uplink(UP_HELLO, pl, w.len);
}

static void sendStatus() {
  uint8_t pl[32];
  Writer w(pl, sizeof(pl));
  w.i32(lastGoodFix.lat);
  w.i32(lastGoodFix.lon);
  w.u16(lastGoodFix.hacc_dm);
  w.i16(distDm());
  w.u16(battMv);
  w.i8(power.readTemperatureC());
  w.u8(lastFix.sats);
  w.u8(power.level() == PWR_HIBERNATE ? ST_HIBERNATE : logic.state());
  w.u8(statusFlags());
  w.u16(fenceVer);
  w.u16(cfg.cfg_ver);
  w.u16(warnToday);
  w.u16(stim.pulsesToday());
  w.u16(activitySec);
  w.u16((uint16_t)(millis() / 3600000UL));
  if (uplink(UP_STATUS, pl, w.len)) activitySec = 0;
}

static void sendNextEvent() {
  const PendingEvent& e = evq[evHead];
  uint8_t pl[16];
  Writer w(pl, sizeof(pl));
  w.u8(e.code);
  w.u8(e.arg);
  w.i32(e.lat);
  w.i32(e.lon);
  w.i16(e.dist);
  w.u16(e.batt);
  uplink(UP_EVENT, pl, w.len);  // dropped if TX fails: events are best-effort, STATUS repeats state
  evHead = (evHead + 1) % EVENT_QUEUE_LEN;
  evCount--;
}

static void applyFenceChunk(Reader& r) {
  const uint16_t ver = r.u16();
  const uint8_t idx = r.u8(), count = r.u8(), total = r.u8(), n = r.u8();
  if (!r.ok) return;
  if (ver == fenceVer && !frx.active) return;  // duplicate of the fence we already run
  if (total == 0) {  // clear fence
    fence.clear();
    fenceVer = ver;
    storage::saveFence(fence, fenceVer);
    logic.reset();
    frx.active = false;
    queueEvent(EV_FENCE_APPLIED);
    return;
  }
  if (total < 3 || total > MAX_FENCE_VERTICES || count == 0 || count > 8 || idx >= count ||
      n > FENCE_VERTS_PER_CHUNK || idx * FENCE_VERTS_PER_CHUNK + n > total)
    return;
  if (!frx.active || frx.ver != ver || frx.count != count || frx.total != total) {
    frx.active = true;
    frx.ver = ver;
    frx.count = count;
    frx.total = total;
    frx.mask = 0;
  }
  for (uint8_t k = 0; k < n; k++) {
    LatLonE7& v = frx.v[idx * FENCE_VERTS_PER_CHUNK + k];
    v.lat = r.i32();
    v.lon = r.i32();
  }
  if (!r.ok) return;
  frx.mask |= (1 << idx);
  if (frx.mask == (uint8_t)((1u << count) - 1)) {
    if (fenceTmp.set(frx.v, total)) {
      fence = fenceTmp;
      fenceVer = ver;
      storage::saveFence(fence, fenceVer);
      logic.reset();
      queueEvent(EV_FENCE_APPLIED);
      audio.chirp(2);
      LOG("fence v%u applied, %u vertices\n", ver, total);
    }
    frx.active = false;
  }
}

static void handleDownlink(uint8_t type, const uint8_t* pl, size_t plen, bool& more) {
  Reader r(pl, plen);
  const uint8_t dl_flags = r.u8();
  more = (dl_flags & DL_FLAG_MORE) != 0;
  switch (type) {
    case DN_ACK:
      setUnix(r.u32());
      break;
    case DN_CONFIG: {
      CollarConfig c = cfg;
      c.cfg_ver = r.u16();
      c.warn_dist_m = r.u8();
      c.near_dist_m = r.u8();
      c.pulse_dist_m = r.u8();
      const uint8_t f = r.u8();
      c.stim_enabled = f & CFG_FLAG_STIM;
      c.learning_mode = f & CFG_FLAG_LEARNING;
      c.report_interval_s = r.u16();
      c.far_interval_s = r.u16();
      c.rest_interval_s = r.u16();
      c.pulse_ms = r.u16();
      c.min_audio_ms = r.u16();
      c.max_pulses_event = r.u8();
      c.max_pulses_day = r.u8();
      c.max_hacc_dm = r.u16();
      if (!r.ok || c.cfg_ver == cfg.cfg_ver) break;  // malformed or duplicate
      c.clamp();
      cfg = c;
      storage::saveConfig(cfg);
      queueEvent(EV_CONFIG_APPLIED);
      LOG("config v%u applied (stim %d learning %d)\n", cfg.cfg_ver, cfg.stim_enabled, cfg.learning_mode);
      break;
    }
    case DN_FENCE_CHUNK:
      applyFenceChunk(r);
      break;
    case DN_COMMAND: {
      const uint8_t cmd = r.u8();
      const uint16_t arg = r.u16();
      if (!r.ok) break;
      switch (cmd) {
        case CMD_LOCATE: audio.locate(arg ? (arg > 300 ? 300 : arg) : 30); break;
        case CMD_DISARM: stim.disarmed = pstate.disarmed = true; storage::saveState(pstate); break;
        case CMD_REARM: stim.disarmed = pstate.disarmed = false; storage::saveState(pstate); break;
        case CMD_REBOOT: rebootPending = true; break;
        case CMD_CLEAR_ESCAPE: logic.clearEscape(); break;
        case CMD_TEST_TONE: audio.testSweep(); break;
        default: break;
      }
      LOG("command %u arg %u\n", cmd, arg);
      break;
    }
    default:
      break;
  }
}

// ------------------------------------------------------------------ fence logic glue
static void processFix(const FixInfo& f) {
  lastFix = f;
  const bool good = goodFix(f);
  if (good) {
    lastGoodFix = f;
    everGoodFix = true;
  }
  setUnix(gnss.unixTime());

  LogicOutput out;
  logic.onFix(f, fence, cfg, out);

  if (out.audio_on) audio.warning(out.audio_hz);
  else audio.stopWarning();
  const uint16_t hz = out.audio_on ? out.audio_hz : 0;
  if ((hz == 0) != (lastAudioHz == 0)) LOG("AUDIO %u\n", hz);
  lastAudioHz = hz;

  if (out.event) {
    if (out.event == EV_WARNING_START) {
      warnToday++;
      inhibitReported = false;
    }
    queueEvent(out.event, out.event_arg);
  }

  if (out.request_pulse) {
    const bool fresh = good && (millis() - f.ms) < GNSS_FIX_STALE_MS;
    StimResult res = power.level() >= PWR_CRITICAL
                         ? STIM_REFUSED_BATTERY
                         : stim.tryPulse(cfg, logic.pulsesThisEvent(), battMv, fresh, millis());
    LOG("PULSE result %u\n", res);
    if (res == STIM_DELIVERED) {
      stimState.today = stim.pulsesToday();
      storage::saveStim(stimState);
      LogicOutput o2;
      const uint8_t maxEv = cfg.max_pulses_event < STIM_HARD_MAX_PER_EVENT ? cfg.max_pulses_event
                                                                           : STIM_HARD_MAX_PER_EVENT;
      logic.onPulseDelivered(maxEv, o2);
      queueEvent(o2.event, o2.event_arg);
      if (logic.state() == ST_ESCAPED) audio.stopWarning();
    } else if (res != STIM_REFUSED_TOO_SOON && !inhibitReported) {
      inhibitReported = true;
      queueEvent(EV_STIM_INHIBITED, res);
    }
  }
}

static void closeFixWindow(uint32_t now, bool resting) {
  fixWindowOpen = false;
  if (fence.valid() && logic.needsContinuousGnss(cfg)) return;  // stay awake at 1 Hz
  const uint32_t interval = periodicIntervalMs(resting);
  gnss.sleepFor(interval > 3000 ? interval - 2000 : 0);
  nextFixMs = now + interval;
}

static void handleGnss(uint32_t now, bool resting) {
  FixInfo f;
  if (simGnss) {  // fixes are injected over serial; only enforce the stale-position rule
    if (now - lastFix.ms > GNSS_FIX_STALE_MS) audio.stopWarning();
    return;
  }
  const bool continuous = fence.valid() && logic.needsContinuousGnss(cfg);
  if (continuous) {
    if (gnss.poll(f)) processFix(f);
    // never keep warning on a stale position
    if (now - lastFix.ms > GNSS_FIX_STALE_MS) audio.stopWarning();
    return;
  }
  if (!fixWindowOpen && (int32_t)(now - nextFixMs) >= 0) {
    fixWindowOpen = true;
    fixWindowStart = now;
  }
  if (!fixWindowOpen) return;
  const uint32_t timeout = everGoodFix ? GNSS_FIX_TIMEOUT_MS : 120000UL;  // first fix = cold start
  if (gnss.poll(f)) {
    processFix(f);
    if (goodFix(f) || now - fixWindowStart > timeout) closeFixWindow(now, resting);
  } else if (now - fixWindowStart > timeout) {
    closeFixWindow(now, resting);
  }
}

static void onPowerLevelChange(PowerLevel before, PowerLevel after) {
  LOG("power level %u -> %u (%u mV)\n", before, after, battMv);
  if (after > before) queueEvent(EV_LOW_BATTERY, after);
  if (after == PWR_HIBERNATE) {
    audio.stopWarning();
    sendStatus();
    gnss.powerDown();
    radio.sleep();
  }
  if (before == PWR_HIBERNATE) {
    gnss.begin();
    nextReportMs = millis();
  }
}

// ------------------------------------------------------------------ serial console (USB)
static void printDiag() {
  Serial.printf("FlockFence collar fw %04X id %u\n", FW_VERSION, DEVICE_ID);
  Serial.printf(" batt %u mV level %u temp %d C\n", battMv, power.level(), power.readTemperatureC());
  Serial.printf(" gnss ok %d  fix valid %d sats %u hacc %.1f m  lat %.7f lon %.7f\n", gnss.ok(),
                lastFix.valid, lastFix.sats, lastFix.hacc_dm / 10.0f, lastFix.lat * 1e-7, lastFix.lon * 1e-7);
  Serial.printf(" fence v%u valid %d vertices %u  state %u  dist %.1f m\n", fenceVer, fence.valid(),
                fence.count(), logic.state(), logic.distanceM());
  Serial.printf(" cfg v%u warn %u near %u stim %d learning %d armed %d disarmed %d\n", cfg.cfg_ver,
                cfg.warn_dist_m, cfg.near_dist_m, cfg.stim_enabled, cfg.learning_mode, stim.armed(cfg),
                stim.disarmed);
  Serial.printf(" motion ok %d activity %u  counter %lu  pulses today %u warnings %u\n", motion.ok(),
                activitySec, (unsigned long)upCounter, stim.pulsesToday(), warnToday);
}

static void printState() {
  Serial.printf("STATE st=%u d=%.2f known=%d audio=%u pulses_event=%u pulses_today=%u warn_today=%u "
                "batt=%u level=%u armed=%d fence=%u sim=%d\n",
                logic.state(), logic.distanceM(), logic.distanceKnown(), lastAudioHz, logic.pulsesThisEvent(),
                stim.pulsesToday(), warnToday, battMv, power.level(), stim.armed(cfg), fence.count(), simGnss);
}

// Hardware-in-the-loop commands. Returns true if handled. `cmd` is upper-cased.
static bool handleTestCommand(const String& cmd) {
  if (cmd == "STATE") { printState(); return true; }
  if (cmd == "SIM ON") { simGnss = true; Serial.println("OK SIM ON"); return true; }
  if (cmd == "SIM OFF") { simGnss = false; Serial.println("OK SIM OFF"); return true; }
  if (cmd == "RADIO OFF") { radioMuted = true; Serial.println("OK RADIO OFF"); return true; }
  if (cmd == "RADIO ON") { radioMuted = false; Serial.println("OK RADIO ON"); return true; }
  if (cmd.startsWith("BATT ")) {
    simBattMv = (uint16_t)cmd.substring(5).toInt();
    lastBattMs = millis() - 60000;  // re-evaluate the power ladder on the next loop
    Serial.printf("OK BATT %u\n", simBattMv);
    return true;
  }
  if (cmd == "NOFIX" || cmd.startsWith("FIX ")) {
    if (!simGnss) { Serial.println("ERR send SIM ON first"); return true; }
    FixInfo f = {false, lastFix.lat, lastFix.lon, 9999, 0, millis()};
    if (cmd.startsWith("FIX ")) {
      char buf[96];
      cmd.substring(4).toCharArray(buf, sizeof(buf));
      char* p = buf;
      const double lat = strtod(p, &p), lon = strtod(p, &p), hacc = strtod(p, &p);
      const long sats = strtol(p, &p, 10);
      f = {true, (int32_t)lround(lat * 1e7), (int32_t)lround(lon * 1e7),
           (uint16_t)constrain(lround(hacc * 10), 0, 65535), (uint8_t)constrain(sats, 0, 60), millis()};
    }
    processFix(f);
    printState();
    return true;
  }
  if (cmd.startsWith("SIMFENCE ")) {
    static LatLonE7 v[MAX_FENCE_VERTICES];
    uint8_t n = 0;
    char buf[1024];
    cmd.substring(9).toCharArray(buf, sizeof(buf));
    char* p = buf;
    while (*p && n < MAX_FENCE_VERTICES) {
      const double lat = strtod(p, &p);
      if (*p == ',') p++;
      const double lon = strtod(p, &p);
      v[n++] = {(int32_t)lround(lat * 1e7), (int32_t)lround(lon * 1e7)};
      while (*p == ' ') p++;
    }
    if (fenceTmp.set(v, n)) {
      fence = fenceTmp;  // RAM only: a reboot restores the stored fence
      logic.reset();
      Serial.printf("OK SIMFENCE %u\n", n);
    } else {
      Serial.println("ERR SIMFENCE needs 3..64 vertices");
    }
    return true;
  }
  return false;
}

static void serialConsole() {
  static char line[1024];  // SIMFENCE can be long
  static uint16_t len = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\r') continue;
    if (c != '\n' && len < sizeof(line) - 1) {
      line[len++] = c;
      continue;
    }
    line[len] = 0;
    len = 0;
    String cmd(line);
    cmd.trim();
    cmd.toUpperCase();
    if (handleTestCommand(cmd)) continue;
    if (cmd == "DIAG") printDiag();
    else if (cmd == "BEEP") audio.chirp(3);
    else if (cmd == "SWEEP") audio.testSweep();
    else if (cmd == "REPORT") nextReportMs = millis();
    else if (cmd == "FENCE") {
      for (uint8_t i = 0; i < fence.count(); i++)
        Serial.printf(" %u: %.7f, %.7f\n", i, fence.vertex(i).lat * 1e-7, fence.vertex(i).lon * 1e-7);
    } else if (cmd == "STIMTEST YES") {
      // Bench test into a 500 Ohm test load ONLY. Requires stimulus enabled from the server.
      StimResult r = stim.benchPulse(cfg, battMv, millis());
      Serial.printf("stim bench pulse result %u (0 = delivered)\n", r);
    } else if (cmd == "FACTORYRESET") {
      storage::factoryReset();
      Serial.println("config + fence erased, rebooting");
      delay(200);
      NVIC_SystemReset();
    } else if (cmd.length()) {
      Serial.println("commands: DIAG STATE BEEP SWEEP REPORT FENCE STIMTEST YES FACTORYRESET");
      Serial.println("test mode: SIM ON|OFF, FIX <lat> <lon> <hacc_m> <sats>, NOFIX, BATT <mv>|0,");
      Serial.println("           RADIO ON|OFF, SIMFENCE <lat,lon> <lat,lon> ... (RAM only)");
    }
  }
}

// ------------------------------------------------------------------ setup / loop
void setup() {
  stim.begin();  // first: pulse pin LOW
  audio.begin();
  Serial.begin(115200);
  Power::watchdogStart(WATCHDOG_S);
  resetReason = Power::resetReason();
  power.begin();
  battMv = power.readBatteryMv();
  power.update(battMv);
  lastBattMs = millis();

  storage::begin();
  if (!storage::loadConfig(cfg)) {
    cfg = CollarConfig();
    cfg.clamp();
  }
  storage::loadFence(fence, fenceVer);
  storage::loadState(pstate);
  upCounter = pstate.counter_reserve;  // never reuse a counter after reboot
  pstate.counter_reserve = upCounter + 256;
  storage::saveState(pstate);
  stim.disarmed = pstate.disarmed;
  if (storage::loadStim(stimState)) stim.restoreToday(stimState.today);
  logic.reset();

  motion.begin();
  lastMotionMs = millis();
  if (power.level() != PWR_HIBERNATE) gnss.begin();
  if (!radio.begin(LORA_FREQ_MHZ, LORA_BW_KHZ, LORA_SF, LORA_CR, LORA_SYNC_WORD, LORA_TX_DBM,
                   LORA_PREAMBLE, LORA_TCXO_V)) {
    LOG("radio init FAILED\n");
  }

  audio.chirp(fence.valid() ? 2 : 1);
  LOG("FlockFence collar %u up, batt %u mV, fence v%u, gnss %d, motion %d\n", DEVICE_ID, battMv,
      fenceVer, gnss.ok(), motion.ok());
  sendHello();
  nextReportMs = millis() + 30000;
  nextFixMs = millis();
}

void loop() {
  Power::watchdogFeed();
  const uint32_t now = millis();
  serialConsole();

  if (now - lastBattMs >= 60000) {
    lastBattMs = now;
    battMv = simBattMv ? simBattMv : power.readBatteryMv();
    const PowerLevel before = power.level();
    if (power.update(battMv)) onPowerLevelChange(before, power.level());
  }

  if (power.level() == PWR_HIBERNATE) {
    delay(50000);  // < watchdog timeout; battery is re-checked every minute
    return;
  }

  if (motion.poll()) {
    lastMotionMs = now;
    if (activitySec < 65535) activitySec++;
  }
  const bool resting = motion.ok() && (now - lastMotionMs > REST_AFTER_NO_MOTION_MS);

  const uint32_t u = unixNow();
  if (u) {
    const uint32_t day = u / 86400UL;
    if (day != currentDay) {
      currentDay = day;
      warnToday = 0;
      if (day != stimState.day) {  // a reboot on the same day keeps the count
        stimState.day = day;
        stimState.today = 0;
        stim.resetDay();
        storage::saveStim(stimState);
      }
    }
  }

  handleGnss(now, resting);
  audio.update(now);

  // Radio sessions block for 2+ s; never start one while a warning is in progress.
  if (logic.state() != ST_WARNING) {
    if (evCount) {
      sendNextEvent();
    } else if ((int32_t)(millis() - nextReportMs) >= 0) {
      sendStatus();
      nextReportMs = millis() + reportIntervalMs();
    }
  }

  delay(audio.busy() ? 20 : (logic.needsContinuousGnss(cfg) ? 250 : 1000));
}
