# 02: Bill of materials

The machine-readable BOM is [`hardware/bom.csv`](../hardware/bom.csv). Prices are rough
late-2026 street prices in EUR, before shipping.

## Collar (per sheep) ≈ €130

| Group | Parts | ≈ € |
|---|---|---|
| Brain + radio | RAK4631 core, RAK19007 base, LoRa antenna | 34 |
| Sensors | RAK12501 GNSS (Quectel L76K), RAK1904 accelerometer | 17 |
| Power | bq24074 charger, 10 k NTC, 7 Ah 1S2P 18650 pack with protection, 6 V 1.5 W ETFE panel | 33 |
| Sound | passive magnetic buzzer, BC337, 1N4148, 1 k, perfboard | 3 |
| Pulse (optional, rev3) | 2× AO3400A + adapters, ATtiny85 supervisor + socket, resistors, 470 µF, PTC fuse, HV module, HV wire, electrodes | 13 |
| Mechanics | ASA filament, glands, cable, JST pigtails, O-ring, inserts + screws, strap + buckle | 20 |
| Consumables | conformal coat, silica gel, sealant, heat shrink | 3 |

**Sound-only build** (no pulse path, v1): about €109. Sound + Stimulus: about €122 (REQ-CST-01). Cheaper options are compared in [docs/19](19-cost-down-and-mesh.md).

## Base station + server (once per farm) ≈ €160

RAK4631 + RAK19007, 5.8 dBi fibreglass antenna, coax + pigtail, IP65 box, Raspberry Pi Zero 2 W,
SD card, PoE splitter + injector, glands and clamp. If you already have an always-on PC or a
Raspberry Pi, the base station radio alone is about €80 including the antenna.

## Why these parts (cost vs ease of assembly)

| Choice | Cheaper alternative | Why we pay a bit more |
|---|---|---|
| RAK WisBlock modules | ESP32 + loose SX1262 + NEO-6M ≈ €25 | Plug together, no wiring errors, and 5–10× lower power, which is what makes winter solar work |
| bq24074 charger | TP4056 module €0.50 | Temperature-qualified charging (no charging below 0 °C) and a 6 V panel input with power-path |
| Pre-made 18650 pack with protection | Loose cells + holder | No cell soldering, protection against deep discharge and short circuit, and holders lose contact when vibrated |
| Pre-crimped JST-PH pigtails | Crimp tool + loose housings | JST-PH crimping is fiddly and a frequent source of bad contacts |
| ASA print | PLA | PLA creeps and goes soft in the sun. ASA is UV-stable and tough |

## Suppliers

- **RAKwireless store** (official). Also sold through Mouser, Digi-Key and many EU resellers.
  Starter kits bundle RAK19007 + RAK4631 + antennas.
- **Adafruit bq24074 #4755**: Adafruit, Pimoroni, Mouser, The Pi Hut, Elektor.
- Generic parts (panel, buzzer, pack, HV module, glands): AliExpress or local electronics shops.
  For the battery pack, ask the seller for "1S2P 18650, PCM, JST-PH 2.0, with 10K NTC wire".

## Spares worth buying

- One extra RAK4631 and RAK12501 per 10 collars
- Extra strap, buckles (breakaway links are meant to break) and O-ring cord
- One spare battery pack
