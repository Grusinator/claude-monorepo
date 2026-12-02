# farm-suite – research og forslag

Mål: Find ud af, hvor meget digitalisering der kan betale sig på et lille økologisk
planteavlsbrug (≤ 80 ha, reduceret jordbearbejdning, evt. market garden, gamle maskiner),
og hvad der skal købes og hvad der skal bygges selv.
Research udført december 2026. Detaljer og kilder ligger i `research/`.

## De vigtigste fund
1. **Reguleringen kræver data.** Ny emissionsbaseret N-regulering og et nationalt register fra 2027,
   digital sprøjtejournal senest 31/1-2028 og en afgift på landbrugskalk 2028-30. Kalkafgiften er den eneste
   klimaafgift, der rigtigt rammer et planteavlsbrug. → [01-lovgivning](research/01-lovgivning.md)
2. **Tilskuddene er større end markens DB.** Økologi (1.350 + 1.800 ved omlægning + 650 for reduceret N),
   ~1.500 kr./ha for kløvergræs, der ikke pløjes, ~715 for varieret planteproduktion, 615 for bælgsæd og ~3.300 for ekstensivering af lavbund.
   → [03-oekonomi](research/03-oekonomi.md)
3. **RTK-autostyring er næsten gratis nu.** AgOpenGPS (open source) med en u-blox F9P og en rattmotor
   koster ca. 10–20.000 kr. og virker på en gammel IH. Kommercielle systemer koster 40–200.000+ kr.
   → [02-udstyr-og-software](research/02-udstyr-og-software.md)
4. **Kamera og robotter betaler sig ikke på 80 ha korn.** En kamerastyret radrenser koster 250–650.000 kr. og en FarmDroid
   560–720.000 kr. Det giver først mening ved grøntsager. RTK-såning med en RTK-styret radrenser giver det meste af gevinsten.
5. **Bælgsæd og konsumafgrøder** (hestebønner, ærter, havre/rug til mølle) har de seneste år haft den
   bedste bundlinje blandt markafgrøderne. Grøntsager og kartofler ligger langt højere pr. ha, men kræver arbejdskraft og afsætning.
6. **Udbyttemodeller findes** (Daisy fra KU er open source og dansk; APSIM; NDICEA til økologisk N).
   De er gode til scenarier, men skal kalibreres med egne data. Start dataindsamlingen nu.
   → [04-modeller-og-data](research/04-modeller-og-data.md)
7. **SEGES** (Mark Online, CropManager, FarmTracking, Farmtal) er de facto-standard i DK, men priserne er ikke
   offentlige. Forespørg dem. Fællesskema og gødningsplan laves typisk med en konsulent.

## Forslag: KØB (år 1, ca. 30–60.000 kr. i alt)
| Hvad | Ca. pris | Hvorfor |
|---|---|---|
| AgOpenGPS-kit: ZED-F9P (gerne dobbeltantenne), rattmotor, robust tablet | 10–20.000 kr. | Autostyring og kortlægning af kørsel på den gamle traktor. Tilbagebetaling ~1 år. |
| Egen RTK-basestation (F9P på taget) *eller* NTRIP-abonnement | 2.000 kr. engangs / 5–7.000 kr./år | Stabil cm-korrektion |
| Jordprøver i grid (pH, P, K, Rt, tekstur) på alle marker | 5–10.000 kr. | Grundlag for kalk efter behov (afgiften fra 2028) og for modellerne |
| Brugt radrenser + hydraulisk sideforskydningsramme | 20–80.000 kr. (kan vente til år 2) | Bredere rækker i bælgsæd og korn. Styres af AgOpenGPS. |
| SEGES Mark Online/konsulent (fortsæt, hvis I allerede bruger det) | Forespørg | Fællesskema og gødningsplan, mens jeres egen suite modnes |

**Køb ikke nu:** kamerastyret radrenser, robot, ny ISOBUS-traktor eller sensorer til variabel N.
Lej, del eller brug maskinstation, indtil der er grøntsager eller rækkeafgrøder i stor skala.

## Forslag: BYG (in house, i monorepoet)
Byg moduler i rækkefølge efter værdi. Hvert modul bliver en app i `apps/` (FastAPI som demo-api).
Overvej **farmOS** som backend for data i stedet for at bygge registreringen helt fra bunden.

1. **Markregister og journal** (MVP): marker hentet fra Dataforsyningen, sædskifte, alle tiltag
   (dato, maskine, input, mængde), høstvejninger. Den skal kunne eksportere en **digital sprøjtejournal**
   og data til gødningsregnskab og det nye N-register. *Det er det vigtigste modul, fordi alt andet bygger på dets data.*
2. **Tilskudstjek:** For hver mark og hver afgrøde: hvilke ordninger kan søges, og hvad giver de i kr.
   Det har en direkte og stor kroneværdi.
3. **Økonomi og sædskifteplanlægger:** DB pr. afgrøde (input fra Farmtal) + tilskud + N-balance pr. sædskifte.
   Svarer på "hvad skal vi så næste år".
4. **AgOpenGPS-integration:** importér spor og arealer automatisk fra tabletten til journalen, og send AB-linjer og markgrænser ud.
5. **Satellit og vejr:** Sentinel-2 NDVI pr. mark og DMI-vejr, med alarmer (vandlidende pletter, svage zoner, sprøjtevejr).
6. **Scenariemodel:** Daisy eller NDICEA kørt mod egne marker ("hvad sker der med udbytte og N-udvaskning
   ved reduceret jordbearbejdning eller kløvergræs?"). Senere en ML-model på egne historiske data.
7. **Senere, når robotterne kommer:** et ISOBUS- og opgavefil-lag (AgIsoStack++, ISOXML) så planer kan sendes direkte
   til maskiner og robotter fra egne systemer.

## Næste skridt
- [ ] Bekræft traktormodel og om styringen er hydraulisk (afgør rattmotor eller ventil).
- [ ] Indhent priser hos SEGES (Mark Online, CropManager, Farmtal) og et NTRIP-tilbud (GPSnet.dk).
- [ ] Tjek fællesskema 2027 for ordningerne i [01-lovgivning](research/01-lovgivning.md), især lavbund og kløvergræs.
- [ ] Bestil jordprøver i foråret.
- [ ] Vælg backend (farmOS eller egen) og byg modul 1.
