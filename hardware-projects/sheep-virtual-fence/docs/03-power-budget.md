# 03: Power budget (solar, winter)

Run the calculator yourself and change the assumptions:

```powershell
python tools/power_budget.py
python tools/power_budget.py --panel-w 2.0 --near-hours 1 --far-interval-s 60
```

## Default scenario

A sheep rests 10 h (one fix every 15 min), grazes away from the fence for 12 h (one fix every
30 s), spends 2 h within 30 m of the fence (GNSS at 1 Hz), reports every 10 min, and hears the
warning tone for about 60 s per day.

| Consumer | mAh/day | Share |
|---|---|---|
| GNSS near fence (1 Hz) | 54 | 54 % |
| GNSS grazing (30 s fixes) | 33 | 33 % |
| MCU awake while GNSS is on | 8 | 8 % |
| Sleep floor (nRF52, regulator, accelerometer, charger leakage) | 1.4 | 1 % |
| LoRa TX (54-byte frame, 349 ms at SF9, +20 dBm) | 1.4 | 1 % |
| GNSS resting | 1.2 | 1 % |
| Buzzer, LoRa RX windows, pulse | 1.5 | 2 % |
| **Total** | **≈ 100 mAh/day (0.37 Wh, 4.2 mA average)** | |

**GNSS is about 90 % of the energy.** The time spent near the fence is the most important
setting: fewer hours near the fence mean less power. Put fences where sheep do not graze along
them all day, or lower `near_dist`.

## Harvest at 56° N (Denmark), 1.5 W panel, derate 0.4

| Month | Harvest mAh/day | Balance |
|---|---|---|
| Nov | 105 | +5 |
| **Dec** | **57** | **−44** (a full battery lasts about 128 days) |
| Jan | 89 | −11 |
| Feb | 195 | +94 |
| Mar–Oct | 240–890 | strongly positive |

The derate of 0.4 covers: the panel is horizontal and rarely faces the sun on a moving animal,
wool and dirt shade it, efficiency drops in low light, and the charger loses some. **The winter
months are close to break-even, and the 7 Ah battery bridges them.** With zero sun, a full
battery lasts about 56 days.

## Winter-specific measures

1. **No lithium charging below 0 °C.** The bq24074 THERM input with a 10 k NTC on the pack pauses
   charging outside about 0–45 °C. This prevents lithium plating, which would permanently
   damage the cells.
2. **The battery sits at the throat** in the bottom pod, against the warm neck and under wool.
   In practice it stays well above the ambient temperature.
3. **Cold capacity loss** (about 20 % at −10 °C) is covered by the "usable 80 %" assumption.
4. **Low-battery ladder** in firmware ([`power.cpp`](../firmware/collar/src/power.cpp)):

| Battery | Behaviour |
|---|---|
| > 3.55 V | normal |
| < 3.55 V | **economy**: reports every 30 min, far-from-fence fixes every 120 s, LOW_BATTERY event |
| < 3.35 V | **critical**: no stimulus (sound only), fixes every 300 s, reports every 60 min |
| < 3.20 V | **hibernate**: GNSS off, radio sleeps, wakes hourly to check voltage. The pack's PCM cuts off at about 2.5–2.8 V as a last resort |

5. Snow on the panel: sheep shake, and the panel is small. Expect a few days with no harvest,
   which the buffer covers.

## How to cut power further if your measurements disagree

- `far_interval_s` 30 → 60 s saves about 16 mAh/day.
- `near_dist_m` 30 → 20 m reduces the 1 Hz hours.
- 2 W panel: +33 % harvest. The lid is parametric (`panel_w`, `panel_l`).
- Upgrade the GNSS to a u-blox M10 module (about 40 % less current at the same accuracy).

## Measure it

Feed the RAK19007 battery input from a bench supply at 3.7 V through a µCurrent or a
Nordic PPK2 and log one hour in each state (the `DIAG` serial command prints the current state).
Put your numbers into the calculator.
