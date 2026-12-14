# 02 – Eksisterende udstyr og software

Priserne er fundet dec. 2026. Mange stammer fra UK-artikler uden dato. Omregnet groft:
1 £ ≈ 8,7 kr. og 1 € ≈ 7,45 kr. Bed altid om et tilbud.

## RTK-GPS og autostyring på gammel traktor
En traktor fra 80'erne har ingen CAN-bus og ingen styreventil. Der er to veje:
1. **Rattmotor** (motor på ratstammen). Den virker på alt med servostyring og kræver ingen indgreb i hydraulikken.
   Det er den nemmeste vej på en IH.
2. **Hydraulisk ventil** på orbitrol. Den er mere præcis, men kræver mere montage.

| Løsning | Pris (ca.) | Note |
|---|---|---|
| **AgOpenGPS (DIY)**, open source, u-blox ZED-F9P | 700 $ i dele; komplet byg ca. 1.100 £ (≈ 10.000 kr.) | Ca. 3 timers montage, 2 cm. Kører på en Windows-tablet. Har sektionskontrol og redskabsstyring. |
| Færdigt AgOpenGPS-kit (fx RTK Precision, dobbeltantenne) | ca. 2.750 £ (≈ 24.000 kr.) | Samme software, købt færdigsamlet |
| UK-retrofitkit på hydraulisk styring | ca. 2.950 £ (≈ 26.000 kr.) | 2 cm pass-til-pass |
| Mærkevarer (Trimble, JD, Raven) | 5.000–30.000+ $ (40–200.000+ kr.) | Lukket økosystem og dyre licenser |

**RTK-korrektion i DK:** GPSnet.dk (Geoteam), HxGN SmartNet, Trimble VRS og RTKdata m.fl.
Kommercielle NTRIP-abonnementer koster ca. 450–800 £ om året pr. maskine.
Alternativet er **egen basestation** (en ZED-F9P til ca. 1.500–2.500 kr. på taget). Den giver gratis
korrektion i ca. 10–20 km radius og kan deles på rtk2go. Galileo HAS er gratis, men kun på dm-niveau.
Uden korrektion holder F9P'en kun RTK i ca. 4 min, så en stabil forbindelse er afgørende.

## Mekanisk ukrudt med kamera eller RTK
| Maskine | Pris ny (ca.) | Note |
|---|---|---|
| Garford Robocrop (kamera), 6 m, 25 cm rækker | ca. 30.000 £ (≈ 260.000 kr.) | Fås brugt, typisk "pris på forespørgsel" |
| Garford Robocrop, 12 rækker | fra 42.000 £ | |
| Steketee IC (kamera), 8 rækker, 6 m | ca. 75.000 £ | Grøntsager |
| Einböck Chopstar med Row-Guard | ca. 35.000 £ | Radrenser med sensorstyring |
| Brugt radrenser uden styring og en sideforskydningsramme | 20–80.000 kr. | Kan styres med AgOpenGPS-redskabsstyring |

**Pointe:** Sås der med RTK, ved man præcist hvor rækkerne er. En simpel radrenser med
hydraulisk sideforskydning styret af RTK gør derfor det meste af kameraets arbejde i korn og bælgsæd
til en brøkdel af prisen. Kamera eller intra-row (mellem planterne i rækken) giver først
mening i grøntsager.

## Robotter
| Robot | Pris | Egnet til |
|---|---|---|
| **FarmDroid FD20** (dansk, solcelle) | 75–97.000 € ex moms + RTK-base (≈ 560–720.000 kr.). Brugt 2022: 27.500 £ | Såning og lugning i grøntsager/roer. Kører på RTK og har intet kamera. |
| Agrointelli Robotti (dansk) | 150D sidst kendt 187.000 €. LR: forespørg | Redskabsbærer til tungere arbejde |

Robotterne giver først mening ved 3–10+ ha rækkeafgrøder med høj værdi. Lej eller brug maskinstation
først, og byg software, der kan tale med dem (ISOBUS/opgavefiler), når det bliver aktuelt.

## SEGES Innovation (software)
- **Mark Online:** markplan, gødningsplan, fællesskema, sprøjte- og markjournal. Det er standardværktøjet
  i DK og bruges typisk sammen med en planteavlskonsulent.
- **CropManager:** satellitkort (biomasse/NDVI, også "skyfri" via radar), tildelingsfiler til variabel gødning og kalk.
- **FarmTracking:** registrering fra marken (app), kobles til Mark Online.
- **KemiTjek / CRiskA:** pesticidlager og risikoværktøjer.
- **Farmtal Online:** budgetkalkuler og dækningsbidrag pr. afgrøde, også økologiske.
- **Priser:** De blev ikke fundet offentligt. Der har været gratis prøveperioder (FarmTracking og
  CropManager til 31/3-2026). Forespørg SEGES eller den lokale landboforening. Regn med et par tusinde kr. om året
  pr. modul plus konsulenttimer. *Dette er et skøn og ikke verificeret.*

## Open source byggeklodser
- **AgOpenGPS / AgIO:** styring, sektionskontrol, kortlægning af kørte spor.
- **AgIsoStack++** (MIT): ISOBUS-bibliotek i C++. Med det kan man selv lave en virtuel terminal eller opgavestyring.
- **farmOS:** open source driftsregistrering (marker, logs, høst, input). Den er et godt fundament at bygge den interne suite på.
- **QGIS:** markkort, prøveudtagningsgrid, tildelingskort.

## Kilder
- [FWI: RTK for £1,100](https://www.fwi.co.uk/machinery/technology/how-to-get-ultra-accurate-rtk-guidance-for-one-off-1100-cost)
- [FWI: kit til £3k](https://www.fwi.co.uk/machinery/technology/uk-made-kit-converts-any-tractor-to-rtk-autosteer-for-3k)
- [FWI: købsguide til retrofit-autostyring](https://www.fwi.co.uk/machinery/technology/buyers-guide-retrofit-entry-level-guidance-systems)
- [u-blox: DIY precision ag](https://www.u-blox.com/en/blogs/diy-precision-ag)
- [AgHardware: hvad skal jeg købe](https://github.com/AgHardware/Boards/wiki/tl-dr-cut-to-the-chase-what-do-i-buy)
- [RTKdata: Danmark](https://rtkdata.com/dk/)
- [FWI: kamerastyrede radrensere](https://www.fwi.co.uk/machinery/root-crop-equipment/buyers-guide-camera-guided-sugar-beet-hoes)
- [FAO: FarmDroid FD20](https://agritechobservatory.review.fao.org/en/farmdroid-fd20)
- [FWI: Opico FarmDroid](https://fwi.co.uk/machinery/technology/opico-to-sell-farmdroid-drilling-and-weeding-robot)
- [FAO: Robotti](https://agritechobservatory.review.fao.org/en/robotti-agrointelli)
- [LandbrugsAvisen: gratis prøveperiode SEGES](https://landbrugsavisen.dk/mark/gratis-proeveperiode-paa-hjaelpevaerktoejer-fra-seges-243075)
- [LandbrugsAvisen: SEGES plante-IT](https://landbrugsavisen.dk/seges-vil-vaere-nordeuropas-stoerste-leverandoer-af-plante-it-236332)
- [AgIsoStack++](https://github.com/Open-Agriculture/AgIsoStack-plus-plus)
