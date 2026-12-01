# Pilot order: 1 collar (Sound, v1) + base station radio

For the first article ([docs/16 §8](../../docs/16-design-verification.md), [docs/11](../../docs/11-testing-and-commissioning.md)).
You already have: a Raspberry Pi, a 3D printer, a soldering iron and multimeter, and a PoE switch.
Prices are approximate one-off prices incl. VAT. Check stock on the day.

## DigiKey (digikey.dk: EU stock, 2–3 days to Denmark, VAT and duty included)

| Qty | Part | Manufacturer P/N | DigiKey P/N | Used for |
|---|---|---|---|---|
| 2 | RAK4631 WisBlock Core, 868 MHz (**not** the -R version) | RAK4631-8-WB-I | 4735-RAK4631-8-WB-I-ND | collar + base station |
| 2 | RAK19007 WisBlock Base Board | RAK19007-0-BB-N | search "RAK19007-0-BB-N" | collar + base station |
| 1 | RAK12501 WisBlock GNSS (Quectel L76K) | RAK12501 | search "RAK12501" | collar, slot D |
| 1 | RAK1904 accelerometer (LIS3DH) | RAK1904-0-SS-N | search "RAK1904-0-SS-N" | collar, slot C |
| 1 | Adafruit bq24074 solar/USB charger | 4755 | 1528-4755-ND | collar charger |
| 1 | 10k NTC thermistor, 3950 (skip if your pack has one built in) | Adafruit 372 | search "Adafruit 372" | cold-charge cut-off |
| 2 | Magnetic transducer, externally driven, 2.4 kHz, 85 dB @ 3 V, washable | Same Sky CMT-1295-85T | search "CMT-1295-85T" | buzzer (1 spare) |
| 2 | BC337-40 NPN, TO-92 | onsemi BC33740TA | search "BC33740TA" | buzzer driver (1 spare) |
| 2 | 1N4148, DO-35 | onsemi 1N4148 | search "1N4148TR" | flyback diode |
| 5 | 1 kΩ 1/4 W resistor | Yageo CFR-25JB-52-1K | search "CFR-25JB-52-1K" | buzzer driver |

≈ €110 at DigiKey. If the RAK modules are out of stock, order them from store.rakwireless.com
(often cheaper, 1–2 weeks shipping) and keep the rest at DigiKey.

## AliExpress (or local shops)

| Qty | Part | Search for | Notes |
|---|---|---|---|
| 1 | 6 V 1.5 W ETFE solar panel, about 115 × 85 mm | "6V 1.5W ETFE solar panel" | measure it, then set `panel_w/panel_l` in the SCAD |
| 1 | 1S2P 18650 pack 7000 mAh with protection board (PCM), JST-PH 2.0 lead, ideally with a 10k NTC lead | "1S2P 18650 7000mAh PCM JST PH2.0" | lithium ships slowly from China; a Danish battery shop that builds packs is faster |
| 1 | JST-PH 2.0 pre-crimped pigtails, 2-pin and 4-pin | "JST PH 2.0 pigtail 2pin 4pin" | |
| 1 | M3 brass heat-set inserts (M3 × 5 mm) + M3 × 25 A2 stainless screws | "M3x5 heat set insert", "M3x25 A2 stainless" | 12 of each per collar |
| 2 | PG7 / M12 nylon cable gland, IP68 | "PG7 cable gland IP68" | |
| 1 | O-ring cord 2 mm NBR, 1 m | "2mm NBR o-ring cord" | or print the TPU gasket |
| 1 | 868 MHz outdoor fibreglass omni antenna, 5–6 dBi, N-female | "868MHz fiberglass antenna 5.8dBi N female" | base station |
| 1 | IPEX (u.FL) to N-female bulkhead pigtail, 15 cm | "IPEX to N female bulkhead" | base station |
| 1 | N-male to N-male low-loss coax, 1 m (LMR-240) | "N male N male LMR240 1m" | base station |
| 1 | PoE splitter 802.3af → 5 V (connector to match your Pi) | "PoE splitter 5V USB-C" / "micro USB" | base station, powered by your PoE switch |

## Local (hardware store, outdoor shop)
- IP65 ABS junction box about 150 × 110 × 70 mm, cable glands and a U-bolt mast clamp (base station)
- 0.8 m PUR cable 4 × 0.25 mm² (between the pods; 3 cores used in v1)
- 38 mm polypropylene webbing 0.8 m, 2 tri-glides, 1 plastic side-release buckle (breakaway)
- ASA filament (PETG is fine for the first prototype), conformal coat, silica gel, UV-stable sealant, heat shrink
- Perfboard (2.54 mm), if you don't have some

## Not needed for v1
Everything marked `[stim]` in `hardware/bom.csv` (pulse path, ATtiny85, electrodes, HV module),
the RAK12500, a USBasp, and the Pi Zero (you have a Pi).
