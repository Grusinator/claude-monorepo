// FlockFence pulse supervisor: rules (plain C, no Arduino dependencies).
//
// Second, independent channel of the stimulus path (PB2 rev3, docs/04 and docs/16).
// The main MCU drives STIM -> Q2. This ATtiny drives EN -> Q3, in series with Q2. Current flows
// only when BOTH are on. The supervisor enables Q3 only when:
//   - STIM shows the request preamble: HIGH 20..45 ms, LOW 20..45 ms, then HIGH (the pulse)
//   - its own limits allow it (boot hold-off, duration, gap, rolling counts, toggle lockout)
// and ends the pulse when STIM falls or after SUP_MAX_PULSE_MS, whichever comes first.
//
// The numbers are slightly LOOSER than the main firmware's, so in normal operation the main
// firmware is the limiter and the supervisor only bites on a fault.
// server/tests/test_supervisor.py checks that supervisor_model.py uses the same numbers and
// the same state machine.
#pragma once
#include <stdint.h>

#define SUP_BOOT_HOLDOFF_MS   60000UL   // after the supervisor powers up (battery connected)
#define SUP_PRE_MIN_MS        20UL      // preamble HIGH and LOW phase: 20..45 ms each
#define SUP_PRE_MAX_MS        45UL
#define SUP_MAX_PULSE_MS      1100UL    // main firmware: <= 1000 ms
#define SUP_MIN_GAP_MS        4500UL    // end of one pulse to start of the next (main: 5000)
#define SUP_WIN_SHORT_MS      110000UL  // <= SUP_MAX_SHORT pulses per ~2 min (main: 3 / 120 s)
#define SUP_MAX_SHORT         3
#define SUP_WIN_HOUR_MS       3300000UL // <= SUP_MAX_HOUR pulses per 55 min (main: 10 / 60 min)
#define SUP_MAX_HOUR          10
#define SUP_WIN_DAY_MS        86400000UL
#define SUP_MAX_DAY           24        // rolling 24 h (main: 20 per calendar day)
#define SUP_TOGGLE_EDGES      8         // this many rising edges within SUP_TOGGLE_WIN_MS ...
#define SUP_TOGGLE_WIN_MS     2000UL
#define SUP_LOCKOUT_MS        600000UL  // ... locks the supervisor out for 10 min (fault)
#define SUP_RING              SUP_MAX_DAY

enum SupState { SUP_IDLE = 0, SUP_PRE_HIGH, SUP_PRE_LOW, SUP_PULSE, SUP_WAIT_LOW };

typedef struct {
  uint8_t state;
  uint8_t en;
  uint32_t t_edge;             // time of the last STIM edge
  uint32_t t_on;               // pulse start
  uint32_t t_end;              // last pulse end
  uint8_t ever;                // a pulse has been delivered since power-up
  uint32_t lockout_until;
  uint8_t locked;
  uint32_t ring[SUP_RING];     // start times of the last pulses (newest at ring_head-1)
  uint8_t ring_n;
  uint8_t ring_head;
  uint32_t edges[SUP_TOGGLE_EDGES];
  uint8_t edge_head;
  uint8_t edge_n;
  uint8_t last_stim;
  uint16_t delivered;          // pulses enabled since power-up (diagnostics)
  uint16_t refused;            // requests refused (diagnostics)
} Sup;

static inline void sup_init(Sup* s) {
  uint8_t* p = (uint8_t*)s;
  for (unsigned i = 0; i < sizeof(Sup); i++) p[i] = 0;
}

static inline uint8_t sup_count_since(const Sup* s, uint32_t now, uint32_t win) {
  uint8_t n = 0;
  for (uint8_t i = 0; i < s->ring_n; i++) {
    uint8_t idx = (uint8_t)((s->ring_head + SUP_RING - 1 - i) % SUP_RING);
    if ((uint32_t)(now - s->ring[idx]) < win) n++;
  }
  return n;
}

static inline uint8_t sup_allowed(const Sup* s, uint32_t now) {
  if (now < SUP_BOOT_HOLDOFF_MS) return 0;
  if (s->locked && (int32_t)(now - s->lockout_until) < 0) return 0;
  if (s->ever && (uint32_t)(now - s->t_end) < SUP_MIN_GAP_MS) return 0;
  if (sup_count_since(s, now, SUP_WIN_SHORT_MS) >= SUP_MAX_SHORT) return 0;
  if (sup_count_since(s, now, SUP_WIN_HOUR_MS) >= SUP_MAX_HOUR) return 0;
  if (sup_count_since(s, now, SUP_WIN_DAY_MS) >= SUP_MAX_DAY) return 0;
  return 1;
}

static inline void sup_rising_edge(Sup* s, uint32_t now) {
  s->edges[s->edge_head] = now;
  s->edge_head = (uint8_t)((s->edge_head + 1) % SUP_TOGGLE_EDGES);
  if (s->edge_n < SUP_TOGGLE_EDGES) s->edge_n++;
  if (s->edge_n == SUP_TOGGLE_EDGES) {
    uint32_t oldest = s->edges[s->edge_head];  // the slot about to be overwritten next
    if ((uint32_t)(now - oldest) < SUP_TOGGLE_WIN_MS) {
      s->locked = 1;
      s->lockout_until = now + SUP_LOCKOUT_MS;
    }
  }
}

static inline void sup_end_pulse(Sup* s, uint32_t now) {
  s->en = 0;
  s->t_end = now;
}

// Call at least every 1 ms while STIM is high or state != SUP_IDLE. Returns EN (0/1).
static inline uint8_t sup_step(Sup* s, uint32_t now, uint8_t stim) {
  const uint8_t rise = stim && !s->last_stim;
  const uint8_t fall = !stim && s->last_stim;
  s->last_stim = stim;
  if (rise) sup_rising_edge(s, now);
  const uint32_t dt = (uint32_t)(now - s->t_edge);

  switch (s->state) {
    case SUP_IDLE:
      if (rise) { s->state = SUP_PRE_HIGH; s->t_edge = now; }
      break;
    case SUP_PRE_HIGH:
      if (fall) {
        if (dt >= SUP_PRE_MIN_MS && dt <= SUP_PRE_MAX_MS) { s->state = SUP_PRE_LOW; }
        else { s->state = SUP_IDLE; }
        s->t_edge = now;
      } else if (dt > SUP_PRE_MAX_MS) {
        s->state = SUP_WAIT_LOW;  // stuck or long high without preamble: never a pulse
      }
      break;
    case SUP_PRE_LOW:
      if (rise) {
        s->t_edge = now;
        if (dt >= SUP_PRE_MIN_MS && dt <= SUP_PRE_MAX_MS && sup_allowed(s, now)) {
          s->state = SUP_PULSE;
          s->en = 1;
          s->t_on = now;
          s->ever = 1;
          s->ring[s->ring_head] = now;
          s->ring_head = (uint8_t)((s->ring_head + 1) % SUP_RING);
          if (s->ring_n < SUP_RING) s->ring_n++;
          s->delivered++;
        } else {
          s->state = SUP_WAIT_LOW;
          s->refused++;
        }
      } else if (dt > SUP_PRE_MAX_MS) {
        s->state = SUP_IDLE;
      }
      break;
    case SUP_PULSE:
      if (fall) { sup_end_pulse(s, now); s->state = SUP_IDLE; s->t_edge = now; }
      else if ((uint32_t)(now - s->t_on) >= SUP_MAX_PULSE_MS) { sup_end_pulse(s, now); s->state = SUP_WAIT_LOW; }
      break;
    case SUP_WAIT_LOW:
      if (fall) { s->state = SUP_IDLE; s->t_edge = now; }
      break;
  }
  if (s->locked && (int32_t)(now - s->lockout_until) >= 0) s->locked = 0;
  return s->en;
}
