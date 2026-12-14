# 01 – Research: GPS-styrede retrofit-kits

Fundet december 2026. Priserne er vejledende. "Verificeret" betyder, at prisen stod hos forhandleren ved en
søgning i december 2026. "Skøn" betyder, at den ikke er tjekket. 1 € ≈ 7,45 kr.; 1 $ ≈ 6,9 kr.

## Tre måder at få autostyring på

| Vej | Pris (ca.) | Fordele | Ulemper |
|---|---|---|---|
| **Kommerciel retrofit** (Ag Leader SteadySteer, Trimble, FieldBee, FJ Dynamics AT2, AvMap G5) | FieldBee ca. 5.000 € (≈ 37.000 kr.). Ag Leader fra 8.500 $. Trimble og JD langt over. | Færdigt, support, monteringskit til mange traktorer | Lukket. Data ligger i producentens sky. Licenser til RTK og sektioner. Svært at få data ud til egen journal. |
| **Færdigsamlet AgOpenGPS-kit** fra en europæisk forhandler (raycorp.nl, autosteer.cc, agopen.shop, navisklep.pl) | Forespørg. Tidligere fundet ca. 2.750 £ (≈ 24.000 kr.) for et dobbeltantennekit. | Samme open source software, men samlet og testet | Dyrere end DIY. Forhandlerne er indsendt af brugerne selv, ikke godkendt af projektet. |
| **AgOpenGPS selvbyg** (anbefalet her) | ca. 1.200–1.500 € i dele + tablet (≈ 11–15.000 kr.) | Billigst. Åbne filformater, så kørslen kan importeres i markregister. Stort fællesskab. | Man samler selv og er selv ansvarlig for sikkerheden. Intet certificeret produkt. |

AgOpenGPS-projektet advarer selv mod sælgeren aggps.ca, som sælger overprissatte, istandsatte bærbare med
AgOpenGPS installeret.

## AgOpenGPS i dag

- **Software:** To Windows-programmer, AgOpenGPS (styring, sektioner, kortlægning) og AgIO (GPS,
  forbindelse til boardet og RTK-korrektion via NTRIP). Seneste udgave er **6.8.6**. WinForms-udgaven er i
  vedligeholdelse siden april 2026, og ny udvikling sker i en Avalonia-udgave. Apache-2.0.
- **Tablet:** Windows 10/11 på Intel eller AMD. ARM og Android virker ikke. Mindst 8 GB RAM, gerne SSD og
  Ethernet. 1920×1080 er ideelt og 1366×768 er nok. Skærmen bør give over 400 nits for at kunne læses i sol.
  Projektet nævner brugte Panasonic Toughpad FZ-G1, Toughbook FZ-G2 og Dell 5290.
- **Board:** "All-in-One" (AiO) **v4.5**, Standard eller Micro. De virker ens og er kun forskellige i
  størrelse. Boardet bestilles som printplade hos JLCPCB (kun topsiden samles der; mindst 2 samlede + 3 tomme)
  eller købes færdigt hos en forhandler. Der findes en side om en "AiO 5", men den var tom i december 2026,
  så **v4.5 er den, man køber nu**.
- **Hjerne:** **Teensy 4.1 med Ethernet-chip.** Teensy 3.2 og 4.0 virker ikke.
- **GPS:** ArduSimple simpleRTK2B (**ZED-F9P, ikke F9R**). Micro-modulet passer kun til Micro-boardet og
  omvendt. Alternativ: Unicore UM982, som har to antenner i ét modul.
- **Én antenne + IMU eller to antenner:** Projektet anbefaler at starte med én antenne og en **BNO085**-IMU
  (Adafruit 4754). Uden IMU er én antenne for unøjagtig i sidehældning. To antenner (mindst 150 cm fra hinanden)
  kræver ingen IMU og giver bedre retning og hældning, men koster en modtager og en antenne mere.
- **Antenne:** ArduSimple ANN-MB-00-IP67 på en metalplade på størrelse med en dvd. En kalibreret
  landmålerantenne er ikke nødvendig.
- **Hjulvinkelsensor (WAS):** Den kan ikke undværes. Brug traktorens egen, hvis den har en, ellers en
  Land Rover-højdesensor eller en Kyocera AVX 9168000010. Keya-motoren kan i nogle opsætninger køre uden WAS,
  men det er mindre præcist.
- **Påvirkning af styringen**, i AgOpenGPS-dokumentationens rækkefølge:
  1. **CAN-bus** på traktorer, der er klar til autostyring. Det er ikke relevant for en gammel traktor.
  2. **Keya-rattmotor** (KY170DD01005-08G), som erstatter rattet og styres via CAN fra boardet (Ampseal ben 16/17).
     Den skal have sin egen 12 V-forsyning med kontakt, ikke via boardet. CAN-firmwaren til Keya er en
     modificeret udgave, som stadig er i test (lansalot, AOG-Config-O-Matic).
     Navabsætningen skal passe til ratstammen: mål selv diameter og tæl riller.
  3. **DIY-motor** (Phidgets 24 V eller en 12 V-gearmotor) med tandhjul på rattet, Cytron MD13S-driver og
     3D-printet holder.
  4. **Hydraulisk ventilblok** på orbitrollen (OC til 4 slanger, LS til 5 slanger), med Cytron MD13S og en
     tryksensor til at koble fra.
  5. **Integreret Danfoss-ventil** på traktorer, der har den.
- **RTK-korrektion:** AgIO har en NTRIP-klient (caster, port 2101, mountpoint, brugernavn og kodeord; send
  GGA). Gratis netværk: **RTK2go** og **Centipede**. Centipede dækker ikke Danmark med sikkerhed, så her
  vil RTK2go kræve en **egen basestation** (projektet FreeRTK) inden for 10–20 km. Betalte i DK:
  **GPSnet.dk** (Geoteam, ca. 80 stationer) og **HxGN SmartNet** (57 stationer). Ingen af dem viser priser, så
  forespørg. Tidligere fundet: ca. 450–800 £ om året.

## Priser fundet

| Del | Pris | Kilde |
|---|---|---|
| ArduSimple "AIO RTK kit" ZED-F9P (simpleRTK2B Micro + ANN-MB-00 IP67) | 252 € | verificeret, ardusimple.com |
| ArduSimple AIO-kit med UM982 (dobbeltantenne) | 324 € | verificeret, ardusimple.com |
| BNO085 hos ArduSimple | 59 € | verificeret, ardusimple.com |
| Keya-rattmotor V4.0 (12/24 V, 50 W, 7 N·m, maks. 13 N·m) | 580 $ (≈ 4.000 kr.) | verificeret, ozrobotics.com (USA) |
| FieldBee komplet RTK-autostyring | ca. 5.000 € | profi.co.uk (testartikel) |
| Ag Leader SteadySteer | fra 8.500 $ | futurefarming.com |
| Teensy 4.1, Cytron MD13S, Ampseal-stik, WAS, tablet | se [03-bom.md](03-bom.md) | skøn |

## Hvorfor Keya-motoren er førstevalget her

- Den virker på enhver traktor med servostyring og kræver **ingen indgreb i hydraulikken**. Det passer til en
  gammel traktor, hvor styringen ikke er kendt i detaljer.
- Den har motorstyring indbygget, så der skal ingen Cytron og ingen tandhjul eller 3D-print til.
- Den kan tages af og flyttes til en anden traktor med en anden navabsætning.
- Prisen er ca. 300–400 € højere end en DIY-motor, men der spares mange timers mekanisk arbejde og fejlfinding.
  Det er i tråd med reglen i `../README.md`: betal lidt mere for et færdigt modul, hvis det sparer fumlen.
- **Ulempen:** CAN-firmwaren til Keya er endnu ikke i hovedudgaven af AgOpenGPS-firmwaren. Hvis det giver
  problemer, er DIY-motoren med Cytron den modne vej (samme board, andre ben).

En hydraulisk ventil er mere præcis ved høj hastighed og på tunge redskaber. Den kan komme senere, hvis
traktoren og styringen viser sig at være egnede.

## Kilder

- [AgOpenGPS docs: hardware](https://docs.agopengps.com/hardware/), [styringsvalg](https://docs.agopengps.com/hardware/steering-options/),
  [Keya-motor](https://docs.agopengps.com/hardware/steering-options/keya-motor/),
  [DIY-motor](https://docs.agopengps.com/hardware/steering-options/diy-motor/),
  [hydraulisk ventil](https://docs.agopengps.com/hardware/steering-options/hydraulic-valve/),
  [tablet](https://docs.agopengps.com/hardware/other-components/tablet/),
  [Ampseal-ben](https://docs.agopengps.com/hardware/boards/all-in-one-boards/pinout/),
  [sikkerhed](https://docs.agopengps.com/safety/),
  [NTRIP i AgIO](https://docs.agopengps.com/software/agio-orientation/rtk-corrections/),
  [test af boardet](https://docs.agopengps.com/hardware/boards/all-in-one-boards/assembling-the-board/electrical-testing-and-validation/),
  [forhandlere og svindlere](https://docs.agopengps.com/hardware/suppliers-and-scammers/)
- [AgOpenGPS starters guide: hvad skal jeg købe](https://agopengps.gitbook.io/agopengps/starters-guide/what-to-buy/tl-dr-cut-to-the-chase-what-do-i-buy)
- [AgOpenGPS på GitHub](https://github.com/AgOpenGPS-Official/AgOpenGPS), [boards](https://github.com/AgOpenGPS-Official/Boards)
- [ArduSimple AIO-kit](https://www.ardusimple.com/?p=102285), [simpleRTK2B Micro](https://www.ardusimple.com/product/simplertk2b-micro)
- [Oz Robotics: Keya-motor](https://ozrobotics.com/shop/tractor-autopilot-steering-wheel-motor-for-agopen-navigation-system/)
- [profi: FieldBee-test](https://www.profi.co.uk/test-centre/fieldbee-autosteer-what-more-autosteer/),
  [Future Farming: Ag Leader SteadySteer](https://www.futurefarming.com/ag-leader-steadysteer-autosteer-retrofit-kits-catalogue)
- [RTKdata: Danmark](https://rtkdata.com/dk/), [RTKdata: AgOpenGPS](https://docs.rtkdata.com/integration-hub/agriculture/agopengps)
- Tidligere research: `apps/farm-suite/research/02-udstyr-og-software.md`
