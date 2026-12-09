# 03 – BOM (udkast)

Den fulde liste med kilder og noter er [`../hardware/bom.csv`](../hardware/bom.csv). Opsætningen er:
**AiO v4.5 Micro, én antenne og BNO085, Keya-rattmotor og egen RTK-base.** Se valget i [01-research.md](01-research.md).

**Bestil intet, før spørgsmålene i [TASKS.md](../TASKS.md) er besvaret**, især navadapteren til
ratstammen (pos. 10), som afhænger af traktoren.

## Sum pr. gruppe (ca., inkl. moms, ekskl. fragt)

| Gruppe | Indhold (pos.) | ca. € | ca. kr. |
|---|---|---|---|
| Styreboks | printplade, Teensy, GPS-kit, jordplade, IMU, Ampseal, kapsling (1–8) | 435 | 3.200 |
| Styring | Keya-motor, adapter, stik, relæ, nødafbryder, hjulvinkelsensor, beslag, styrekontakt (9–16) | 633 | 4.700 |
| El | traktorstik, sikringer, kabel (17–19) | 65 | 500 |
| Tablet | brugt robust tablet, holder, strøm, Ethernet (20–23) | 400 | 3.000 |
| RTK-base | F9P-kit, antenne, Raspberry Pi, mast (24–27) | 370 | 2.800 |
| **I alt** | | **ca. 1.900** | **ca. 14.000** |

Kun tre priser er verificeret: ArduSimple-kittet (252 €), BNO085 hos ArduSimple (59 €) og Keya-motoren
(580 $ hos en amerikansk forhandler). Resten er skøn, så regn med ±25 %. Det stemmer med de 10–20.000 kr.
i `apps/farm-suite/README.md`.

## Hvad man kan spare eller vælge om

| Valg | Ændring | Hvornår |
|---|---|---|
| Ingen egen RTK-base, betalt NTRIP (GPSnet/SmartNet) | −2.800 kr. engang, +ca. 4–7.000 kr. om året | Hvis basen på laden ikke dækker alle marker (over ca. 15 km) eller nettet på gården er ustabilt |
| DIY-motor (Phidgets 24 V + Cytron MD13S + step-up + 3D-print) i stedet for Keya | ca. −2.000 kr. | Hvis man gerne vil bygge mekanik selv, eller hvis Keya-firmwaren driller |
| To antenner (ArduSimple UM982-kit 324 € + ekstra antenne) i stedet for én + IMU | ca. +1.000 kr. | Skrånende marker, hvor hældningen giver fejl; kræver 1,5 m mellem antennerne |
| Hydraulisk ventilblok i stedet for rattmotor | forespørg | Senere, når styringen på traktoren er kendt |
| Færdigsamlet board hos en EU-forhandler | +? | Hvis man ikke vil lodde Teensy-stifter og teste printpladen selv |

## Det skal man selv have i værkstedet

Loddekolbe, multimeter, gerne en laboratorie-strømforsyning med strømbegrænsning (fx 30 V/5 A), krympetang
til Ampseal-ben (eller køb stikket forkablet), boremaskine og et sæt værktøj til rattet (aftrækker til
ratnavet).
