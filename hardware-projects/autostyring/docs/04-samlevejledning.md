# 04 – Samlevejledning (udkast)

Rækkefølgen er: **mål traktoren → byg og test på bordet → montér → indstil → prøvekør i en tom mark.**
Hvert trin har et kontrolpunkt (☐), som skal være i orden, før man går videre.
Benumre gælder AiO **v4.x** (på v2.x betyder ben 18/19 noget andet). Tjek altid
[Ampseal-oversigten](https://docs.agopengps.com/hardware/boards/all-in-one-boards/pinout/) mod dit eget board.

## 0. Før du bestiller: mål traktoren

1. Notér traktorens mærke, model og årgang. Notér om styringen er hydrostatisk (orbitrol, intet mekanisk
   træk til forhjulene) eller mekanisk med servo.
2. Tag rattet af. Mål ratstammens **diameter** og **tæl rillerne**. Tag et billede med en lineal ved siden af.
   Det bestemmer navadapteren til Keya-motoren (pos. 10).
3. Find et sted til antennen midt på kabinetaget, så langt fremme som muligt og med fri himmel.
   Mål højden fra jorden til antennen og afstanden fra antennen til bagakslen (fremad er plus).
4. Mål akselafstanden (midt forhjul til midt baghjul).
5. Find et sted på forakslen til hjulvinkelsensoren, hvor en stang kan følge hjulets drejning uden at
   kollidere ved fuldt udslag og ved pendling af akslen.
6. Find en 12 V-forsyning, der er tændt med tændingen (3-polet stik DIN 9680 eller direkte fra batteriet via relæ).

☐ Mål og billeder ligger i TASKS.md, og navadapteren er bekræftet med forhandleren.

## 1. Styreboksen på bordet

1. **Printpladen:** Kontrollér den samlede side for loddefejl. Lod de dele på, som JLCPCB ikke leverer
   (stik, kondensatorer m.m.) efter listen i Boards-repoet.
2. **Strømtest uden Teensy, GPS og IMU** (efter AgOpenGPS' testvejledning):
   - Laboratorieforsyning med strømgrænse ca. 0,05 A. Start ved 3 V. Der må næsten intet strømtræk være.
   - Hæv langsomt. Ved 4–6 V vågner regulatorerne, og strømgrænsen kan hæves.
   - Gå op til 14–15 V. Mål 5 V på WAS-5V (Ampseal ben 1) og 3,3 V / 5 V på testpunkterne.
   ☐ Ingen kortslutning, rette spændinger, under ca. 0,2 A uden motor.
3. **Teensy 4.1:** Lod de lange stifter i Ethernet-hullerne. Flash firmwaren med **AOG-Config-O-Matic**
   (til Keya: den modificerede CAN-firmware, se [Keya-siden](https://docs.agopengps.com/hardware/steering-options/keya-motor/)).
   **Aldrig USB og 12 V på samme tid**, ellers kan USB-porten på tabletten eller pc'en tage skade. Tag Teensy
   af ved flashing, eller skær sporet under Teensy som beskrevet i testvejledningen.
4. **GPS:** Sæt simpleRTK2B Micro i. Konfigurér ZED-F9P med AgOpenGPS' konfigurationsfil (460.800 baud,
   og **gem konfigurationen** i modulet).
5. **IMU:** Montér BNO085 lodret, med X- eller Y-aksen i kørselsretningen. Retningen sættes i softwaren.
6. Byg boardet ind i kapslingen med kabelforskruninger. Mærk Ampseal-ledningerne.

☐ Boardet starter på 12 V, tabletten ser det i AgIO via Ethernet, og GPS-position og IMU-data vises
(udendørs eller ved et vindue).

## 2. Tabletten

1. Installér Windows-opdateringer. Slå dvale, automatisk genstart og strømsparing på USB/Ethernet fra.
2. Hent AgOpenGPS (+ AgIO) **6.8.6** fra GitHub-udgivelserne. Pak ud og kør `AgOpenGPS.exe`.
3. Sæt tabletten på samme net som boardet (fast IP efter AgOpenGPS' vejledning).
4. **AgShare slås fra.** Gårdens data skal ikke i skyen.
5. Prøv simulatoren, så du kender skærmene, før traktoren kører.

☐ AgIO viser grøn forbindelse til boardet, GPS og IMU.

## 3. Montering i traktoren

> Arbejd med motoren slukket og nøglen ude. Hydraulik kan stå under tryk, også med motoren slukket.

1. **Antenne:** Skru jordpladen fast midt på taget, sæt antennen på og før kablet ind uden knæk.
2. **Keya-motor:** Tag rattet af med en aftrækker. Montér navadapteren og motoren på ratstammen og sæt
   det medfølgende rat på motoren. Spænd momentstangen (anti-rotation) til et fast punkt på førerhuset, så
   motoren ikke kan dreje med rundt.
   ☐ Rattet kan drejes frit med hånden fra stop til stop, og intet slår imod.
3. **Hjulvinkelsensor:** Montér sensoren på forakslen og stangen til styrearmen, så sensoren bruger det meste
   af sit område fra fuldt venstre til fuldt højre, men aldrig går i stop.
   ☐ Drej fra stop til stop med motoren i gang og se, at intet strammer eller slår imod.
4. **Strøm:**
   - Boardet: 12 V via en 5 A-sikring til Ampseal ben 22, og stel til ben 23.
   - Keya-motoren: **sin egen** 12 V-forsyning via en 10 A-sikring og relæet (pos. 12) med nødafbryderen
     (pos. 13) i relæets styrestrøm. Den må ikke forsynes gennem boardet.
   - Tabletten: egen sikring og 12 V-lader.
5. **Signaler:**
   - Keya CAN: motorens CANH til Ampseal ben 16 og CANL til ben 17 (tjek motorens stik, 4. generation bruger
     Deutsch med en anden benrækkefølge).
   - WAS: 5 V ben 1, signal ben 2, stel ben 4.
   - Styrekontakt mod stel på ben 8. Arbejdskontakt (redskab nede, valgfri) mod stel på ben 9.
6. Fastgør alle ledninger væk fra varme, bevægelige dele og skarpe kanter.

☐ Med tændingen på: boardet tænder, nødafbryderen slår motorstrømmen fra, og tabletten viser hjulvinklen
ændre sig, når der drejes.

## 4. Indstilling i AgOpenGPS

1. **Køretøj:** akselafstand, antennens højde og afstand til bagakslen, sporvidde.
2. **Redskaber:** én profil pr. maskine med **samme arbejdsbredde som i markregister** (fx spreder 15 m).
3. **WAS:** Kør ligeud på fast underlag og nulstil. Kalibrér tællinger pr. grad efter vejledningen.
4. **IMU:** Stil traktoren på plant underlag og nulstil hældningen. Tjek fortegnet ved at køre på skrå.
5. **RTK:** AgIO → NTRIP: caster (gårdens base: Pi'ens adresse på wifi eller VPN, se [06](06-gaardens-base-og-forbindelse.md); reserve: GPSnet), port 2101, mountpoint, brugernavn og
   kodeord. Slå "send GGA" til, hvis casteren kræver det. Tabletten får net via telefonens hotspot.
   ☐ Status viser **RTK fix**, og positionen står stille inden for et par cm, når traktoren holder stille.
6. **Styregevinst:** Start med lave værdier og hæv langsomt (se trin 5).

## 5. Første prøvekørsel (tom mark, ingen personer i nærheden)

1. **Frakobling først:** Slå autostyring til i lav fart (3–4 km/t). Tjek at den slår fra, når
   - der trykkes på styrekontakten,
   - der drejes på rattet (hvis motorens frakobling er sat op),
   - nødafbryderen slås fra.
   ☐ Alle tre virker hver gang. Ellers stop og fejlfind, før du kører videre.
2. Lav en AB-linje og kør frem og tilbage. Hæv styregevinsten, til traktoren holder linjen uden at slingre.
3. **Pass-til-pass-test:** Kør tre spor ved siden af hinanden, sæt pinde i jorden ved hver hjulmidte, og
   kom tilbage næste dag. Afvigelsen bør være 2–3 cm.
4. Kør op i den fart, du normalt arbejder med.

## 6. Prøve sammen med markregister

1. Hent en markgrænse som KML (manuelt fra markregister, indtil eksporten er bygget) og lav en mark i
   AgOpenGPS med "Fra KML".
   ☐ Grænsen ligger rigtigt i forhold til kørslen.
2. Kør en kørsel. Kopiér markmappen hjem og gem den. Den bruges som testfil, når importen i markregister
   bygges (se [02-arkitektur-og-integration.md](02-arkitektur-og-integration.md)).

## Vedligehold

- Før hver sæson: Tjek motorbeslag, WAS-stang og stik for slid. Gentag frakoblingstesten (trin 5.1).
- Efter enhver ændring af ledninger, firmware eller indstillinger: Gentag frakoblingstesten.
- Tag backup af AgOpenGPS-mappen (marker og køretøjsprofiler) på gårdens pc.
