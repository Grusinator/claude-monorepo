// FlockFence base station: a transparent LoRa <-> USB-serial modem.
// Hardware: RAK4631 + RAK19007 + outdoor 868 MHz antenna, USB to the server (Raspberry Pi).
// All crypto and logic live on the server; this sketch only moves raw frames.
//
// Serial protocol (115200 baud, '\n' terminated), see docs/14-radio-protocol.md:
//   -> host  RX,<rssi>,<snr>,<hex>
//   <- host  TX,<hex>        -> host TXOK,<airtime_ms> | TXERR,<code>
//   <- host  PING            -> host PONG,flockbase,<fw>

#include <Arduino.h>
#include <radio_link.h>

#define FW_VERSION "1.0"

// Must match the collars (firmware/collar/config.h)
#define LORA_FREQ_MHZ 869.525f
#define LORA_BW_KHZ 125.0f
#define LORA_SF 9
#define LORA_CR 5
#define LORA_SYNC_WORD 0x12
#define LORA_TX_DBM 22  // + antenna gain must stay <= 27 dBm ERP (500 mW) on 869.4-869.65 MHz
#define LORA_PREAMBLE 8
#define LORA_TCXO_V 1.8f
#define DUTY_CYCLE_MAX_MS_PER_HOUR 330000UL  // 10 % = 360 s/h, keep margin

static RadioLink radio;
static char line[600];
static size_t lineLen = 0;

static int hexval(char c) {
  if (c >= '0' && c <= '9') return c - '0';
  if (c >= 'a' && c <= 'f') return c - 'a' + 10;
  if (c >= 'A' && c <= 'F') return c - 'A' + 10;
  return -1;
}

static void blink() {
  digitalWrite(LED_BLUE, HIGH);
  delay(5);
  digitalWrite(LED_BLUE, LOW);
}

static void handleLine(const char* s) {
  if (strcmp(s, "PING") == 0) {
    Serial.println("PONG,flockbase," FW_VERSION);
    return;
  }
  if (strncmp(s, "TX,", 3) == 0) {
    const char* h = s + 3;
    const size_t hl = strlen(h);
    uint8_t buf[255];
    if (hl % 2 || hl / 2 > sizeof(buf) || hl == 0) {
      Serial.println("TXERR,-100");
      return;
    }
    for (size_t i = 0; i < hl / 2; i++) {
      const int a = hexval(h[2 * i]), b = hexval(h[2 * i + 1]);
      if (a < 0 || b < 0) {
        Serial.println("TXERR,-101");
        return;
      }
      buf[i] = (a << 4) | b;
    }
    const size_t n = hl / 2;
    if (radio.airtimeThisHour() + radio.airtimeMs(n) > DUTY_CYCLE_MAX_MS_PER_HOUR) {
      Serial.println("TXERR,-102");  // duty cycle
      radio.startReceive();
      return;
    }
    digitalWrite(LED_GREEN, HIGH);
    const int st = radio.transmit(buf, n);
    digitalWrite(LED_GREEN, LOW);
    if (st == 0) Serial.printf("TXOK,%lu\n", (unsigned long)radio.airtimeMs(n));
    else Serial.printf("TXERR,%d\n", st);
    radio.startReceive();
    return;
  }
  Serial.println("#unknown command");
}

void setup() {
  pinMode(LED_GREEN, OUTPUT);
  pinMode(LED_BLUE, OUTPUT);
  Serial.begin(115200);
  const uint32_t t0 = millis();
  while (!Serial && millis() - t0 < 3000) delay(10);

  if (!radio.begin(LORA_FREQ_MHZ, LORA_BW_KHZ, LORA_SF, LORA_CR, LORA_SYNC_WORD, LORA_TX_DBM,
                   LORA_PREAMBLE, LORA_TCXO_V)) {
    while (true) {
      Serial.println("#radio init failed");
      digitalWrite(LED_GREEN, !digitalRead(LED_GREEN));
      delay(1000);
    }
  }
  radio.startReceive();
  Serial.println("BOOT,flockbase," FW_VERSION);
}

void loop() {
  if (radio.available()) {
    uint8_t buf[255];
    const size_t n = radio.read(buf, sizeof(buf));
    if (n) {
      Serial.printf("RX,%.1f,%.1f,", radio.lastRssi(), radio.lastSnr());
      for (size_t i = 0; i < n; i++) Serial.printf("%02x", buf[i]);
      Serial.println();
      blink();
    }
    radio.startReceive();
  }
  while (Serial.available()) {
    const char c = Serial.read();
    if (c == '\r') continue;
    if (c == '\n') {
      line[lineLen] = 0;
      if (lineLen) handleLine(line);
      lineLen = 0;
    } else if (lineLen < sizeof(line) - 1) {
      line[lineLen++] = c;
    }
  }
  delay(1);
}
