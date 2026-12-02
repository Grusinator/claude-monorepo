# 04: Wiring and pin map

## Pin map (collar)

| Function | Where | nRF52 / Arduino pin | Notes |
|---|---|---|---|
| LoRa SX1262 | inside RAK4631 | NSS 42, DIO1 47, RESET 38, BUSY 46, SCK 43, MISO 45, MOSI 44, RF-switch power 37 | Fixed by the module |
| GNSS **RAK12501** (Quectel L76K) | **slot D** | `Serial1` 9600 baud (P0.15 RX / P0.16 TX); power `WB_IO2` switches 3V3_S | UART-only module, so it must sit in slot A or D. Slot D keeps WB_IO1 free for the buzzer. Serial1 is also wired to **J10 TX1/RX1: connect nothing there** [REQ-SAF-14] |
| Accelerometer RAK1904 | **slot C**, I²C 0x18 | polled (INT pins unused) | Slot C has no UART pins |
| Buzzer driver | **J11 pin 2 "IO1"** | `WB_IO1` (P0.17) | PWM via `tone()`. Slots A and B (which also carry IO1) stay empty |
| Pulse gate STIM (Stimulus option) | **J11 pin 1 "AIN1"** | `WB_A1` (P0.31) as GPIO | Goes to the bottom pod. Unconnected in v1 |
| GND | J12 pin 2 | — | |
| (old) RAK12500 u-blox | slot C, I²C | `GNSS_MODULE GNSS_UBLOX` in config.h | End-of-life (u-blox sunset 2026). Supported if you have one |
| Battery voltage | on RAK19007 | `WB_A0` (divider on the base) | Calibrate `VBAT_DIVIDER` in `config.h` |
| Battery in | RAK19007 BAT JST-PH 2.0 | — | **Check polarity with a meter before plugging in** |

> **Leave J10 completely unconnected.** Pin 1 is BOOT, and pins 3/4 (TX1/RX1) are the GNSS UART.
> Pin map history: v1.0 used J10 for the buzzer and STIM, which collides with any UART GNSS (docs/16 F5, F10).

## Block wiring

```
TOP POD                                                        BOTTOM POD
┌───────────────────────────────────────────────┐              ┌───────────────────────────────┐
│  PV1 6V 1.5W ──(+)──► bq24074 IN+             │              │                               │
│              ──(−)──► bq24074 IN−             │              │  BT1 1S2P 18650 pack (PCM)    │
│                                               │   4-core     │   red  (+) ──────┐            │
│  bq24074 BAT+ ◄───────┬──────────────── BAT+ ─┼─── W2 ───────┼────────────────┤            │
│  bq24074 BAT− ◄───────┼──┬───────────── GND ──┼──────────────┼── black (−) ───┤            │
│  bq24074 THERM◄───────┼──┼───────────── THERM ┼──────────────┼── RT1 10k NTC ─┘ (to GND)   │
│      (jumper cut)     │  │                    │              │   taped to cells            │
│  RAK19007 BAT+ ◄──────┘  │                    │              │                               │
│  RAK19007 BAT− ◄─────────┤                    │              │  PB2 rev3 two-channel gate    │
│                          │                    │              │   BAT+ ─F1─┬─C3─┐  (+U6 VCC)  │
│  J12.2 GND ──────────────┤                    │              │            HV1 IN+  IN−       │
│  J11.1 AIN1 (P0.31) ───────────────── STIM ───┼──────────────┼──► Q2 gate + U6 supervisor   │
│  J11.2 IO1 (P0.17) ──► PB1 buzzer driver ► LS1│              │   HV1 OUT ═══ E1 electrodes   │
│                                               │              │   (40 mm apart, HV wire)      │
│  RAK12501 slot D, RAK1904 slot C, J10 unused  │              └───────────────────────────────┘
│  ANT1 LoRa FPC on side wall · GNSS patch under│
│  the lid window (NOT under the solar panel)   │
└───────────────────────────────────────────────┘
```

Cable W2 colour code (suggested): **red = BAT+, black = GND, white = STIM, green = THERM**.
Put a 4-pin JST-PH inside each pod so the pods can be separated for service.

## PB1: buzzer driver (top pod)

```
            VBAT (BAT+)
              │
       ┌──────┴──────┐
       │             │
     LS1 (+)       D1 1N4148 (cathode/band to VBAT)
     LS1 (−)         │
       └──────┬──────┘
              │ collector
  IO1 ──R1 1k─┤ base     Q1 BC337 (flat face toward you: C B E)
              │ emitter
             GND
```

The magnetic buzzer runs at battery voltage (3.3–4.2 V) and the MCU switches it with a square
wave. D1 absorbs the coil's flyback spike. If you use a piezo instead, replace D1 with a
1 kΩ resistor across the piezo.

Perfboard layout (component side, 2.54 mm grid, 4 rows × 8 columns):

```
        1    2    3    4    5    6    7    8
  row1  IN ──[ R1 1k ]── B
  row2                   Q1 (C B E in columns 4,5,6 → put C at col 4)
  row3  VBAT ──[ D1, band at VBAT ]── C
  row4  GND ──────────────────────── E
  wires off-board: IN ← J11.2 (IO1), GND ← J12.2, VBAT ← BAT+, LS1(+) → VBAT, LS1(−) → C
```

In words: R1 to the base, emitter to GND, collector to LS1(−), LS1(+) to BAT+, and D1 across
LS1 with the band at BAT+. Cover it in heat shrink. Some people solder this "dead-bug" style
straight onto the buzzer leads, which is fine too.

## PB2: two-channel pulse gate, rev3 (bottom pod, Sound + Stimulus variant only)

Two switches in series. Current flows through the HV module only when **both** are on:

- **Q2**, driven by STIM from the main MCU (channel 1, all the firmware welfare rules)
- **Q3**, driven by an **ATtiny85 supervisor** (U6) with its own independent rules
  (channel 2, `firmware/supervisor`)

```
 BAT+ ── F1 PTC 1.5A ──┬──────────────────────────► HV1 IN+
                       C3 470µF (+ to F1 side)
                       │                         HV1 IN− ──► Q2 drain
                      GND
 STIM ──┬── R3a 1k ──► Q2 gate ── R4a 100k ── GND
        │                         Q2 source ──► Q3 drain
        │                                       Q3 source ── GND
        └── R3c 10k ──► U6 pin 5 (PB0, STIM_IN)
                        U6 pin 6 (PB1, EN) ── R3b 100R ──► Q3 gate ── R4b 100k ── GND
                        U6 pin 7 (PB2) ── R3d 2.2k ── LED2 ── GND   (optional)
 BAT+ ──────────────►   U6 pin 8 (VCC) ── C4 100nF ── GND (at the pins)
 GND ───────────────►   U6 pin 4 (GND)          U6 pin 1 (RESET): leave open
```

**How it works.** The main firmware sends a short **request preamble** before every pulse
(30 ms HIGH, 30 ms LOW, then HIGH for the pulse, see `Stimulus::fire`). The supervisor enables Q3
only after that exact pattern, and only within its own limits: ≤ 1.1 s per pulse, ≥ 4.5 s gap,
≤ 3 per 110 s, ≤ 10 per 55 min, ≤ 24 per 24 h, nothing within 60 s of power-up, and a 10-minute
lockout if STIM toggles. So:

- STIM stuck high, floating, toggling, or carrying a `tone()` → **no pulse at all** (no preamble)
- firmware hangs mid-pulse → the supervisor ends it at 1.1 s
- main MCU in a crash loop → the supervisor's counts don't reset (it is powered from BAT+ directly)
- Q2 or Q3 fails short → the other channel still limits

Verified by SPICE co-simulation (`python hardware/sim/run.py rev3`) and by
`server/tests/test_supervisor.py`. See [docs/16](16-design-verification.md).

**Build notes.** Program U6 *before* you fit it, then put it in a socket ([docs/07](07-firmware-flashing.md#pulse-supervisor-attiny85)).
Both AO3400A go on SOT-23 adapters. The 100k pull-downs keep both gates off whenever a driver
floats. U6 draws about 5 µA from BAT+.

> **Previous designs (rev1 RC one-shot, rev2 Schmitt one-shot)** failed the worst-case analysis
> in docs/16. With datasheet tolerances, legit pulses were cut short, and no one-shot can stop a
> toggling STIM line. Don't build them.

### HV wiring rules
- Silicone HV wire (20 kV) from HV1 to the electrodes. Keep the two wires at least 10 mm apart
  and away from the low-voltage wiring.
- Ring terminals on the inside nuts of E1, then pot the inside of the electrode bosses with
  neutral-cure silicone or hot glue so moisture cannot track between them.
- **Never** fit the electrodes and power up on the bench while holding the pod. Test with
  [docs/11](11-testing-and-commissioning.md).

## Base station wiring

```
[5.8 dBi antenna]═N coax═[N bulkhead]─pigtail─IPEX─[RAK4631 LoRa]  (RAK19007, no battery)
                                                    │ USB-C
[PoE injector]══Ethernet══[PoE splitter]─5V─[Pi Zero 2 W]─USB OTG─┘
```

- **Never power the RAK4631 without an antenna connected.** It can damage the SX1262 PA.
- The RAK4631 has two IPEX connectors: LoRa and BLE. The LoRa one is marked **LoRa**.
