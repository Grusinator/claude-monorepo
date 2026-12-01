// FlockFence pulse supervisor for ATtiny85 (DIP-8), the second channel of PB2 rev3.
//
// Board package: ATTinyCore (http://drazzy.com/package_drazzy.com_index.json)
//   FQBN: ATTinyCore:avr:attinyx5:chip=85,clock=1internal,bod=2v7,millis=enabled
// Program it with a USBasp or "Arduino as ISP" (docs/07). Burn the bootloader once first:
// that sets the fuses (1 MHz internal, brown-out at 2.7 V).
//
// Pins (DIP-8):
//   1 RESET  internal pull-up, leave unconnected (or 10k to VCC)
//   4 GND
//   5 PB0    STIM_IN  <- STIM through 10k (the main MCU's request line)
//   6 PB1    EN_OUT   -> Q3 gate through 100R, 100k gate pull-down
//   7 PB2    LED (optional, through 2.2k): blinks once per delivered pulse
//   8 VCC    BAT+ (3.0-4.2 V), 100 nF to GND at the pins
//
// Power: power-down sleep, woken by the watchdog every second (keeps a coarse clock for the
// rolling limits) or by a STIM edge. About 5 uA average at 3.7 V.
// The rules are in supervisor_rules.h, shared with the Python model used by the tests.
#include <avr/interrupt.h>
#include <avr/sleep.h>
#include <avr/wdt.h>

#include "supervisor_rules.h"

#define PIN_STIM_IN 0  // PB0
#define PIN_EN 1       // PB1
#define PIN_LED 2      // PB2

static Sup sup;
static volatile uint8_t wdtTicks = 0;
static uint32_t clockMs = 0;      // supervisor time base (ms since power-up)
static uint32_t lastMillis = 0;

ISR(WDT_vect) { wdtTicks++; }
ISR(PCINT0_vect) {}  // wake only

static void wdtStart1s() {
  cli();
  wdt_reset();
  MCUSR &= ~_BV(WDRF);
  WDTCR = _BV(WDCE) | _BV(WDE);
  WDTCR = _BV(WDIE) | _BV(WDP2) | _BV(WDP1);  // interrupt mode, ~1 s
  sei();
}

static uint32_t nowMs() {
  const uint32_t m = millis();
  clockMs += (uint32_t)(m - lastMillis);
  lastMillis = m;
  return clockMs;
}

static void sleepUntilEvent() {
  digitalWrite(PIN_EN, LOW);  // never sleep with EN on
  GIMSK |= _BV(PCIE);
  PCMSK |= _BV(PCINT0);
  ADCSRA &= ~_BV(ADEN);
  set_sleep_mode(SLEEP_MODE_PWR_DOWN);
  sleep_enable();
#if defined(sleep_bod_disable)
  sleep_bod_disable();  // BOD draws ~20 uA; off while asleep, back on at wake-up
#endif
  sei();
  sleep_cpu();
  sleep_disable();
  // millis() stops in power-down: advance the clock by the watchdog ticks we slept through
  uint8_t t;
  cli();
  t = wdtTicks;
  wdtTicks = 0;
  sei();
  clockMs += (uint32_t)t * 1000UL;
  lastMillis = millis();
}

void setup() {
  pinMode(PIN_EN, OUTPUT);
  digitalWrite(PIN_EN, LOW);  // first thing: switch off
  pinMode(PIN_STIM_IN, INPUT);  // external 100k pull-down on the STIM line (docs/04)
  pinMode(PIN_LED, OUTPUT);
  digitalWrite(PIN_LED, LOW);
  sup_init(&sup);
  lastMillis = millis();
  wdtStart1s();
}

void loop() {
  const uint8_t stim = digitalRead(PIN_STIM_IN);
  const uint8_t en = sup_step(&sup, nowMs(), stim);
  digitalWrite(PIN_EN, en ? HIGH : LOW);
  if (en) digitalWrite(PIN_LED, HIGH);
  else digitalWrite(PIN_LED, LOW);

  if (!stim && sup.state == SUP_IDLE && !en) {
    sleepUntilEvent();  // wakes on a STIM edge or the 1 s watchdog
  }
  // otherwise: keep polling (state machine needs ~1 ms resolution during a request)
}
