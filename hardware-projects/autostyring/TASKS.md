# Opgaveliste: autostyring

Tegn: `[x]` ligger i repoet · `[ ]` mangler · **(you)** kræver dine egne hænder

## Åbne spørgsmål (skal besvares før indkøb)

1. **Traktor:** Mærke, model og årgang på den traktor, der skal have kittet (den gamle IH?). Er der flere
   traktorer, der skal kunne bruge det? **(you)**
2. **Styring:** Hydrostatisk (orbitrol) eller mekanisk med servo? **(you)**
3. **Ratstamme:** Diameter og antal riller, med et billede. Det bestemmer navadapteren til Keya-motoren. **(you)**
4. **Mobildækning i markerne:** Har telefonen data i alle marker (til NTRIP via hotspot)? **(you)**
5. ~~RTK-base~~ **Besvaret 2026-12-09:** intet er sat op; der bygges én fælles base på masten for begge
   projekter (docs/06). Alle marker ligger inden for 15 km (svar 2026-12-09). Pi: formentlig en **Pi 3** (4 USB-porte, så ingen hub). Tjek modellen. **(you)**
6. ~~Korrektion ude i marken~~ **Besvaret 2026-12-09:** VPN (porte åbnes senere) og telefonens hotspot. Ikke RTK2go.
   Tilbage: Hvilken router har gården, og kan den køre WireGuard? **(you)**
7. **Tablet:** Du har en gammel tablet med dårligt batteri (svar 2026-12-09). Den kan bruges, hvis den er Windows 10/11 på
   Intel/AMD (ikke ARM/Android) med mindst 4 GB, helst 8 GB. Batteriet er ikke vigtigt, når den får strøm fra traktoren,
   men det skal kunne holde den kørende et par minutter, når tændingen slås fra. Ellers kan AgOpenGPS miste den
   sidste kørsel. Notér model, CPU, RAM og Windows-version. **(you)**
8. **Budget:** Er ca. 13.500 kr. i orden for første byg (inkl. tablet og egen base)?
9. **Første brug:** Hvilket arbejde skal styres først (såning, strigling, gødning, radrensning)? Det afgør, om
   fart og præcision kræver mere end en rattmotor.

## 1. Krav
- [x] Formål og brug (README, 02-arkitektur)
- [ ] Svar på de åbne spørgsmål ovenfor **(you)**

## 2. Research
- [x] Kommercielle kits og AgOpenGPS sammenlignet (docs/01-research.md)
- [x] AgOpenGPS' filformater læst i kildekoden (docs/02-arkitektur-og-integration.md)
- [ ] Priser hos en dansk/EU-forhandler på Keya-motor og færdigt board (raycorp.nl, autosteer.cc, navisklep.pl)
- [ ] Tilbud på GPSnet.dk som reserve til egen base

## 3. Arkitektur
- [x] Blokdiagram (README)
- [x] Forskelle fra den anbefalede opsætning og integration med markregister (docs/02)
- [x] Fælles RTK-base med FlockFence (docs/02, docs/06)
- [x] Forbindelse ud i marken: VPN via telefonens hotspot (docs/06)

## 4. Komponenter og BOM
- [x] Udkast til BOM (docs/03-bom.md, hardware/bom.csv)
- [ ] Ret BOM efter traktoren (navadapter, WAS-beslag, strømstik)
- [x] Indkøbsliste pr. forhandler i to bølger (hardware/orders/indkoeb-1.md)
- [ ] Indkøb bølge A (GPS, base, board, tablet) **(you)**
- [ ] Indkøb bølge B efter traktormålene **(you)**

## 6. Ledningsføring
- [x] Ampseal-ben til Keya-opsætningen (docs/04, trin 3.5)
- [ ] Ledningsdiagram for netop denne traktor

## 7. Mekanik
- [ ] Antenneplacering, Keya-beslag og WAS-beslag tilpasset traktoren **(you)**

## 8. Firmware
- [ ] Flash Teensy med AOG-Config-O-Matic (Keya CAN-firmware) **(you)**
- [ ] Konfigurér ZED-F9P (rover og base) **(you)**

## 9. Integration med markregister (kræver en brief i markregister/tasks.md før kode)
- [ ] Eksport af markgrænser som KML til AgOpenGPS
- [ ] Import af markmappe (Field.kml / Sections.txt / TrackLines.txt) som spor og kørsel (`kilde = aog_fil`)
- [ ] Senere: logger til live-data (`aog_live`)

## 10. Basen og forbindelsen
- [ ] Byg den fælles boks på masten (FlockFence docs/06 + docs/06 her) **(you)**
- [ ] ZED-F9P som base, survey-in, `str2str` som tjeneste på Pi'en **(you)**
- [ ] Mål basens position ind til cm (en dags GPSnet eller PPP) **(you)**
- [ ] VPN på router eller Tailscale, og test fra telefonens hotspot **(you)**

## 11–13. Byg og test
- [x] Udkast til samlevejledning med kontrolpunkter (docs/04-samlevejledning.md)
- [ ] Bordtest af boardet **(you)**
- [ ] Montering i traktoren **(you)**
- [ ] Frakoblingstest og pass-til-pass-test **(you)**
- [ ] Første rigtige kørsel og en gemt markmappe som testfil til importen **(you)**

## 14. Sikkerhed og regler
- [x] Udkast til regler (docs/05-sikkerhed.md)
- [ ] Spørg forsikringen **(you)**
- [ ] Afklar vejkørsel med rattmotor (Færdselsstyrelsen eller synsfirma) **(you)**

## 15. Drift
- [x] Vedligehold (docs/04, sidste afsnit)
- [ ] Fejlfindingsguide efter første sæson
