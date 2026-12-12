# Indkøb 1: fælles base + autostyring (udkast)

Delt i to bølger. **Bølge A** afhænger ikke af traktoren og kan bestilles nu. **Bølge B** venter på målene fra
traktoren ([TASKS.md](../../TASKS.md), spørgsmål 1–3). Pos.-numre henviser til [`../bom.csv`](../bom.csv).
Priser er ca. inkl. moms. Tjek lager og pris på dagen. Du har allerede: Raspberry Pi, PoE-switch, 3D-printer,
loddekolbe og multimeter.

## Bølge A – kan bestilles nu (ca. 1.100 € ≈ 8.000 kr. inkl. brugt tablet)

### ArduSimple (ardusimple.com, Spanien, EU-moms)
| Antal | Del | Pos. | ca. € | Bruges til |
|---|---|---|---|---|
| 1 | AIO RTK kit for AgOpenGPS (simpleRTK2B **Micro, ZED-F9P** + ANN-MB-00-IP67) | 4 | 252 | traktor |
| 1 | Ground plate for GNSS antenna | 5 | 15 | traktor |
| 1 | simpleRTK2B Basic (ZED-F9P), uden antenne hvis muligt | 24 | 180 | base |
| 1 | Survey GNSS multiband antenna + kabel | 25 | 90 | base |
| 1 | BNO085 IMU (eller Adafruit 4754 via DigiKey, billigere) | 6 | 59 | traktor |

### JLCPCB (jlcpcb.com)
| Antal | Del | Pos. | ca. € | Note |
|---|---|---|---|---|
| 5 | AiO v4.5 **Micro** printplade, "assemble top side", 2 samlede + 3 tomme | 1 | 60 pr. samlet | Gerber, BOM og CPL fra `AgOpenGPS-Official/Boards/TeensyModules/Board/Micro`. Bland ikke Std og Micro. |

### DigiKey (digikey.dk, EU-lager, moms og told inkl.)
| Antal | Del | Pos. | ca. € |
|---|---|---|---|
| 1 | Teensy 4.1 **med Ethernet** (PJRC) | 2 | 40 |
| 1 | Samtec MTMM-103-10-T-D-355 (2 mm stifter til Teensy Ethernet) | 3 | 3 |
| 1 | Adafruit 4754 BNO085 (hvis den ikke købes hos ArduSimple) | 6 | 25 |
| 1 | Ampseal 23-bens stik TE 776087-1 + kontaktben (eller forkablet fra AliExpress) | 7 | 20 |

### Brugt
| Antal | Del | Pos. | ca. kr. | Note |
|---|---|---|---|---|
| (1) | Windows-tablet: Panasonic FZ-G1/FZ-G2 eller Dell 5290, Intel, 8 GB, Win 10/11 | 20 | 2.000–3.000 | **Prøv først din egen gamle tablet** (se TASKS 7). Køb kun, hvis den ikke duer. Ikke ARM/Android. Ikke aggps.ca. |
| 1 | Tabletholder RAM-HOL-TAB25U + kopper | 21 | 450 | Kan også købes brugt |

### FlockFence-delen af basen
Bestil base-delen af [FlockFence pilot-ordren](../../../sheep-virtual-fence/hardware/orders/pilot-1-collar.md)
samtidig (RAK4631 + RAK19007, 868 MHz-antenne, pigtail, coax, PoE-splitter, IP65-boks), hvis hegnet også skal
i gang. Vælg en **lidt større boks** (ca. 200 × 150 × 75 mm), så simpleRTK2B også kan være der.

## Bølge B – efter traktormålene (ca. 800 € ≈ 6.000 kr.)

| Antal | Del | Pos. | ca. € | Hvor |
|---|---|---|---|---|
| 1 | Keya-rattmotor KY170DD01005-08G (V4.x) med rat | 9 | 540 | navisklep.pl (EU) eller Keyas officielle AliExpress-butik |
| 1 | Navadapter, type efter **målt** diameter og riller | 10 | – | følger med / samme forhandler |
| 1 | Deutsch DT06-8S til Keya (4. gen.) | 11 | 8 | DigiKey |
| 1 | Hjulvinkelsensor Kyocera AVX 9168000010 + stik | 14 | 30 | Mouser/Conrad |
| 1 | Relæ 12 V 30 A + sokkel, nødafbryder, styrekontakt | 12, 13, 16 | 35 | el-grossist |
| 1 | DIN 9680-stik, sikringsholdere, sikringer, kabel | 17–19 | 65 | landbrugs-/bilforhandler |
| 1 | 12 V-strøm til tablet, USB-Ethernet hvis nødvendigt | 22, 23 | 40 | |
| 1 | IP65-kapsling til styreboksen, WAS-beslag | 8, 15 | 40 | el-grossist / smed |

## Gratis software

AgOpenGPS + AgIO 6.8.6, AOG-Config-O-Matic, u-center (u-blox), RTKLIB (`str2str`), og senere WireGuard eller
Tailscale til VPN.
