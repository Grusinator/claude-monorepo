# Markregister – backlog v2

Bygger på `produktplan.md` v0.3 (godkendt af PO 2026-12-02). Den gamle backlog (T0.x–T10.x) ligger i `docs/backlog-v1.md`.

**Størrelse:** S ≈ ½ dag, M ≈ 1–2 dage, L ≈ 3–5 dage.
Acceptkriterierne (AC) skal kunne blive til automatiske tests (pytest mod test-DB med PostGIS, Playwright med Edge til skærme).
Hver opgave er færdig, når CLAUDE.md's "Definition of done" er opfyldt.

## Allerede bygget (fra backlog v1)
Fundament (skelet, datamodel, login med 2FA, HTTPS på wifi, backup), import af afgrødekoder og marker, kort med tegning,
deling med linje og snap, fletning, navne og afgrøder pr. stribe, nyt år, input-katalog og registrering af arbejde (`/log/ny`).
Bevis: `docs/verifikation.md`.

## Milepæle
| Milepæl | Opgaver | Kan bruges til |
|---|---|---|
| **M3 Ny model** | P1, P2, P3, B5 | Sæsoner, dyrkningsområder og sammensætninger fra tabeller |
| **M4 Drift** | D1, D2, D3, D4, D9, D6 | Forårsarbejdet 2027 registreres digitalt |
| **M5 Plan** | P4, P5, P6, P7, P8 | Vinterens planlægning ved pc'en |
| **M6 Ejendom** | B6, B1, B2, B3, B7 | Egne marker og historik fra SGAV, matrikler, markblokke og jordbund |
| **M7 Høst og notater** | D5, D7, D8, O3 | Høst 2027 og markvandring |
| **M8 Overblik** | O1, O2, O4, O5 | Markside, kort, fællesskema-liste, markplan til traktoren |
| **M10 Flere bedrifter** | F1, F2, F3 | Flere gårde i samme system (licenser), hver ser kun sit eget |
| **M11 GUI-oprydning** | U1, U2, U3, U4, U5 | Færre, mere ensartede sider |
| **M9 Viden og beslutningsstøtte** | V0–V23 | Kend markerne, regler og tilskud, N-budget og kvote, dækningsbidrag, scenarier og optimering |

---

## M3 – Ny model

### P1 Sæson (høstår) i stedet for år (S)
**Løsning:** `aar` omdøbes til `saeson` i model, migration, URL'er (`?saeson=2027`) og tekster ("Sæson 2027").
Aktuel sæson ud fra dato: fra 1. september er det næste års sæson (vintersæd sås til næste høst).
**AC:**
- [ ] Migrationen bevarer alle eksisterende værdier og kan køres ned igen.
- [ ] Aktuel sæson: 31. august 2027 → 2027. 1. september 2027 → 2028.
- [ ] Sider viser "Sæson", og `?saeson=` vælger sæsonen. "Opret næste sæson" kopierer marker og opdeling (som "nyt år").

### P2 Dyrkningsområder (M)
**Løsning:** `Delareal` bliver til `Dyrkningsomraade` (tabel, model, kode og tekster). Nyt felt `dyrket` (standard ja).
Del, flet, navngiv og reglen om fuld dækning er uændrede.
**AC:**
- [ ] Migrationen bevarer områdernes id, navn, geometri, areal og koblinger til arbejde.
- [ ] Et område kan markeres "ikke dyrket" (randzone, vej, brak). Det kan så ikke få en sammensætning (afvises med 422), vises gråt
      på kort og markside, og marklisten viser dyrket og ikke-dyrket areal hver for sig.
- [ ] Del, flet og ny sæson virker som før (de eksisterende tests er grønne efter omdøbningen).

### P3 Sammensætning pr. område (M)
**Løsning:** Et område har en sammensætning (fra tabellen, B5), evt. en efterafgrøde (en sammensætning af slagsen efterafgrøde), sort,
rækkeafstand og en indberetningskode. Tabellen `afgroedevalg` lægges ind i området.
**AC:**
- [ ] Indberetningskoden er som standard hovedkomponentens afgrødekode og kan overstyres med en anden gyldig kode.
- [ ] Migrationen flytter eksisterende valg: kode 1 + sort "Laureate" + efterafgrøde "Olieræddike" bliver sammensætningen med kode 1
      (findes den ikke, oprettes den), efterafgrøden "Olieræddike" og sorten "Laureate".
- [ ] Marksiden har dropdowns for sammensætning og efterafgrøde. Kort og liste farves efter hovedkomponentens afgrødegruppe som i dag.
- [ ] Såning i loggen sætter sammensætningen på de valgte områder og bevarer en efterafgrøde, der allerede er sat.

### B5 Tabeller: sammensætninger, arbejdstyper, redskaber (M)
**Løsning:** Tre tabeller med de gængse værdier fra produktplanen. `markregister import-standarder` (køres ved containerstart)
tilføjer de manglende standardværdier efter navn. Sider under Bedrift: liste, tilføj, ret, skjul.
**AC:**
- [ ] En tom database får mindst 15 sammensætninger, 15 arbejdstyper og 10 redskaber. En anden kørsel laver ingen dubletter,
      og en standardværdi, som brugeren har rettet eller skjult, bliver ikke genskabt eller ændret.
- [ ] En sammensætning har mindst én komponent. Er andele angivet, skal de give 100 %. En komponent har en afgrødekode eller et navn.
- [ ] Et redskab foreslår "vender jorden" (plov: ja). En arbejdstype har en slags (jord, gødning, såning, pleje, høst, halm, andet).
- [ ] Skjulte værdier forsvinder fra dropdowns, men vises stadig på eksisterende registreringer.
- [ ] Oprettelse, ændring og skjul skrives i auditloggen.
- [ ] Siderne kan bruges på 375 px uden vandret scroll.

---

## M4 – Drift

### D1 Kørselsformularer pr. slags arbejde (L)
**Løsning:** `Aktivitet` bliver til `Koersel` (dato, status, områder, note, hvem) med ét eller flere `Arbejde`
(arbejdstype, redskab, typefelter, inputs). `/koersel/ny` spørger først, hvad der er lavet (jordbearbejdning, gødning og kalk,
såning, pleje, høst, halm, andet), og viser så en formular med kun de felter (`/koersel/ny/saaning` osv.). Kombinerede kørsler er
afkrydsning i formularen ("gødning i samme kørsel" ved såning). *Ændret 2026-12-02 efter PO: én fri formular virkede rodet.*
Domænelogikken fra `aktiviteter.py` (dosis/total, fordeling på områder, dubletsikring) genbruges.
**AC:**
- [ ] Én kørsel med såning (vårbyg, 180 kg/ha) og handelsgødning (NS 27-4, 300 kg/ha) på 4,8 ha gemmes som én kørsel med to arbejder:
      864 kg udsæd, 1.440 kg gødning og 81 kg N/ha.
- [ ] Jord kræver et redskab. Gødning kræver et input. Såning kræver en sammensætning. Fejl afvises med 422, og intet gemmes.
- [ ] Migrationen gør hver eksisterende aktivitet til én kørsel med ét arbejde. Antal, arealer, inputs og hvem er uændrede.
- [ ] Hver formular viser kun sine egne felter (fx har gødningsformularen ingen sort eller rækkeafstand).
- [ ] Formularerne kan udfyldes og sendes på 375 px i Edge, også såning med gødning i samme kørsel.

### D2 Flere områder i flere marker (S)
**AC:**
- [ ] Én kørsel over Mosen 3a (4,8 ha) og Bakken 1 (12,1 ha) gemmes med to områder og samlet areal 16,9 ha. Mængder fordeles efter areal.
- [ ] Fejler ét område validering, gemmes intet.
- [ ] Områder kan vælges fra en liste grupperet efter mark, med "hele marken" som genvej.

### D3 Planlagt → udført, delvist udført (M)
**AC:**
- [ ] En kørsel kan gemmes som planlagt med en uge i stedet for en dato. Planlagte kørsler tæller ikke med i opgørelser.
- [ ] "Udfør" åbner formularen udfyldt fra den planlagte kørsel med dagens dato. Gem gør den til udført (samme række).
- [x] Udføres kun 12 af 20 ha, bliver kørslen udført med 12 ha, og en ny planlagt kørsel med de samme arbejder dækker de 8 ha.
      *(2026-12-05, D6: når kørslen udføres med GPS-spor i Drift; resten skal være mindst 0,1 ha og 5 %. `rest_af_id`
      peger på den udførte. Udført med en tegnet del i Plan laver endnu ingen rest.)*
- [ ] En registrering, der passer med en planlagt kørsel (samme arbejdstype og område i sæsonen), foreslår at udføre den i stedet.

### D4 Gentag og kørselsnummer (S) – færdig 2026-12-05
**AC:**
- [x] Den tredje udførte ukrudtsharvning på 3a i sæson 2027 vises som "3. kørsel". Planlagte tælles ikke med.
      *(2026-12-05: samme slags arbejde på samme område; annullerede tælles ikke; en kørsel over flere områder får det
      højeste nummer. Mærket vises fra 2. kørsel i Drift-loggen, Plan, I dag og marksiden. `tests/test_koerselsnummer.py`.)*
- [x] "Gentag" åbner formularen med samme områder, arbejder og doser, dagens dato og et nyt klient-id.
      *(2026-12-05, D6: fra I dag, `/plan?gentag=<id>`; en ny række, hele områderne, markeret udført.)*

### D9 Log: filtre, ret og slet (M)
**AC:**
- [ ] `/log?saeson=2027&mark=…&arbejdstype=…&status=…&vender_jord=1&bruger=…` filtrerer korrekt (test med 3 typer og 2 marker).
- [ ] En rettelse gemmer før- og efterværdier i auditloggen.
- [ ] Sletning er blød: kørslen skjules, men findes stadig i databasen og auditloggen.

### D6 I dag (S) – færdig 2026-12-05
**Bygget:** `/idag` er forsiden (`/` og efter login; uden marker sendes man til Marker). Forfaldne og de næste 14 dage
med Kør (Drift) og Udført (Plan-formularen udfyldt), rester med "rest: x ha tilbage", de 5 seneste udførte med Gentag og
Vis. Migration 0034 (`aktivitet.rest_af_id`). Test: `tests/test_idag.py`, `tests/test_drift.py`.
**AC:**
- [x] Forsiden viser planlagte kørsler for de næste 14 dage og forfaldne, delvist udførte med "x ha tilbage" og de 5 seneste udførte
      med "Gentag".
- [x] Et tryk på en planlagt kørsel åbner "Udfør" (D3).

---

## M5 – Plan

### P4 Sæsonplan (M) – færdig 2026-12-06
**AC:**
- [x] `/plan?saeson=2028` viser alle marker med deres områder, areal, sammensætning (kan rettes direkte), indberetningskode og
      planlagte kørsler. *(Tabellen ligger på `/plan/saeson?saeson=2028`; `/plan?saeson=2028` åbner kortplanen med knappen "Sæsonplan".)*
- [x] Nederst står arealet pr. sammensætning i alt.

### P5 Planlæg kørsler for flere områder (S) – færdig 2026-12-06
**AC:**
- [x] Områder vælges med afkrydsning i sæsonplanen → "Planlæg kørsel" åbner kørselsformularen som planlagt med de valgte områder.

### P6 Kopiér plan (S) – færdig 2026-12-06
**AC:**
- [x] De planlagte kørsler fra område 3a kan kopieres til 3b. Doser bevares, og mængder regnes om efter 3b's areal.
- [x] Kørslerne på et område i sidste sæson (udførte eller planlagte) kan kopieres som planlagte til et område i denne sæson,
      med ugen flyttet et år frem.

### P7 Sædskiftematrix (S) – færdig 2026-12-06
**AC:**
- [x] `/plan/saedskifte` viser denne sæsons områder som rækker og de seneste 5 sæsoner som kolonner. Hver celle er sammensætningen på det
      område i den sæson, der overlapper mest, farvet efter afgrødegruppe. *(Uden afgrøde på et område det år bruges markens
      indberettede afgrøde fra Markdata, vist med stiplet kant.)*

### P8 Behov (S) – færdig 2026-12-05
**AC:**
- [x] `/plan/behov?saeson=2028` summerer de planlagte mængder pr. input og udsæd pr. sammensætning og sort (kg) med 0 decimaler.

---

## M6 – Ejendom

### B6 Hent egne marker og historik fra SGAV (M) – færdig 2026-12-02
**Løsning:** SGAV's åbne WFS-lag `Marker:Marker_<år>` filtreret på bedriftens CVR (`decisions/003-datakilder.md`).
Vis et preview som ved filimport, og opret marker, sæsoner og dyrkningsområder med indberetningskode for de valgte år.
**Som bygget:** `/bedrift` (navn og CVR; CVR kan findes ved at trykke på en mark på kortet), `/bedrift/faellesskema` (hent år →
`faellesskema_mark`, vis hvad der bliver lagt ind, læg ind). Ældre år kobles til en eksisterende mark, når de deler mindst halvdelen af
det mindste areal. Afgrødekoden sættes på områderne (bliver til indberetningskode med P3).
**AC:**
- [x] Med CVR og år (fixture med en optaget respons) vises markerne med marknr., areal, afgrødekode og markblok, før noget gemmes.
- [x] Import af 2026 opretter marker med grænse og ét dyrkningsområde pr. indberettet mark med indberetningskoden.
- [x] Import af flere år (fx 2020–2026) giver en sæson pr. år. Findes sæsonen allerede for en mark, springes den over med en besked.
- [x] Marker, der i fællesskemaet hedder `3-0`, `3-1` (samme hovednummer), kan samles til én mark med to dyrkningsområder.

### B1 Hent matrikler (M) – delvist færdig 2026-12-02
**Løsning:** Matriklen2-WFS på Datafordeleren med API-nøglen (afprøvet, se `decisions/003-datakilder.md`): `mat:Jordstykke_Gaeldende`
med matrikelnummer, ejerlav, BFE og geometri i EPSG:25832 (GML). Adapter i `adapters/datafordeler.py`, filupload (GeoJSON) som reserve.
**AC:**
- [x] Søgning med ejerlav + matrikelnr. og omkring markerne (bbox, i felter på højst 4,5 km) giver jordstykker med geometri i EPSG:25832 (test mod optaget GML-fixture).
- [x] Valgte jordstykker gemmes som kopi med kilde og dato. Samme jordstykke kan ikke vælges to gange.
- [ ] En fil med jordstykker (GeoJSON) kan uploades i stedet. *(mangler)*
- [x] Nøglen står aldrig i en side, en fejlbesked eller loggen.

### G1 Gødning: typer, lager og mængder (M) – færdig 2026-12-03
**Løsning:** Se `docs/verifikation.md`. Afløser T3.2 (husdyrgødning) og en del af C5 (lager) for gødning.
**AC:**
- [x] Gødningstyper med N-P-K-S (handelsgødning i %, husdyrgødning i kg pr. t med N-udnyttelse), oprettet fra standardtyper.
- [x] Lager: køb, egen produktion, optælling og andet; beholdning = tilgang minus udført spredning; planlagt forbrug vises for sig.
- [x] I planen vælges gødning med lagerbeholdning; mængden angives pr. ha, i alt eller kg N pr. ha og omregnes ud fra arealet.
- [ ] Flere gødninger eller midler i samme kørsel (tankblanding). *(mangler)*
- [x] Lager for frø og kalk (G2 og Gødning-siden). Midler er udeladt indtil videre (PO 2026-12-03).

### G2 Såsæd og maskiner (M) – færdig 2026-12-03
**Løsning:** Se `docs/verifikation.md`. Migration 0014.
**AC:**
- [x] Side "Såsæd": afgrøde, sort, tusindkornsvægt, spireevne; lager som for gødning (køb, egen udsæd, optælling).
- [x] Såning vælger såsæd fra lageret; afgrøde og sort udfyldes; udsæd i kg/ha, kg i alt eller frø/m² (kg/ha = frø/m² × TKV / 100).
- [x] Side "Maskiner": navn, slags, arbejdsbredde, dybde, vender jorden, kørehastighed, note; ret og fjern (skjules, hvis brugt).
- [x] Kørsler vælger maskine (filtreret efter arbejde); dybde og "vender jorden" udfyldes fra maskinen og kan rettes.
      Maskinen gemmes på kørslen (`redskab_id`, låst på udført arbejde) og en ny version kan skifte den.
- [x] Udfør eller ret en kørsel på en del: det planlagte stykke vises og er valgt, så linjen ikke skal tegnes igen.
- [x] Sprøjtning og midler er taget ud af menuerne indtil videre.
- [ ] Arbejdstimer og brændstof pr. kørsel. *(senere)*

### D10 Drift: udfør planlagt arbejde med GPS-spor fra telefonen (M) – færdig 2026-12-04 (screenshots af optagelsen mangler)
**Løsning:** Se `docs/verifikation.md`. Migration 0016. "Easy"-vejen; samme dataformat tager senere AgOpenGPS og sensorer.
**AC:**
- [x] Fanen "Drift" viser planlagt arbejde som store kort med Start (i dag / forfalden markeret).
- [x] Start optager telefonens GPS (et punkt i sekundet, nøjagtighed, fart), holder skærmen tændt og gemmer punkterne på
      telefonen; de sendes i nummererede bidder og gemmes kun én gang, også når de sendes igen efter et netudfald.
- [x] Stop viser det dækkede areal: sporet med maskinens arbejdsbredde (kan rettes), klippet til opgavens områder, med km,
      kørselstid og arbejdstid. Punkter med dårlig nøjagtighed og spring/pauser udelades.
- [x] "Gem som udført" gør den planlagte opgave udført med sporets flade (`flade_kilde = spor`); planen viser "GPS-spor" og linjen.
- [x] Et spor uden for opgavens områder afvises; et spor kan kasseres, men ikke når udført arbejde bygger på det.
- [x] GPS-punkter kan ikke ændres, og koblingen kørsel ↔ spor er låst på udført arbejde (triggere).
- [ ] Afprøvet i traktoren på en Android-telefon. *(manuel test hos PO)*
- [ ] Screenshots af optagelse og færdig-visning. *(PC'en løb tør for hukommelse; tages igen)*
- [x] Virker uden net: siden og dens filer gemmes af service workeren (netværk først), opgavernes omrids står i siden,
      og en kørsel stoppet uden net venter i "Kørsler på telefonen" og sendes, når nettet er tilbage; så Afslut.
      Kopien af siden slettes på login-siden (efter log ud). Viste luftfoto-fliser gemmes (højst 3.000).
- [x] Maskinen vælges på opgavens kort i Drift (den planlagte er valgt; kun maskiner til arbejdet); dens bredde bruges
      (antaget fast) i stedet for at blive tastet, og maskinen gemmes på den udførte kørsel. Uden bredde på maskinen tastes den.
- [ ] Nyt arbejde direkte fra Drift (uden plan), GPX-import, AgOpenGPS-import. *(senere)*

### G3 Andre midler: kalk, kompost, jordforbedring (S) – færdig 2026-12-04
**Løsning:** Se `docs/verifikation.md`. Migration 0015.
**AC:**
- [x] Side "Andre midler": navn, art (kalk eller andet), enhed, koncentration i % af noget (fx CaCO₃), vægt pr. enhed, beskrivelse.
- [x] Lager som for gødning og såsæd. Kalk er flyttet fra Gødning-siden hertil.
- [x] Planens "Kalk og andre midler" vælger midlet med lager; mængden pr. ha eller i alt, og vist som kg af stoffet pr. ha.
- [x] En type med lagerposter arkiveres ved "Fjern" i stedet for at give en databasefejl (gælder alle tre sider).

### D1b Kørsler med egen flade, detaljer pr. arbejde, kun en del, lås efter såning (L) – færdig 2026-12-03
**Løsning:** Se `docs/verifikation.md` og CLAUDE.md ("Field work"). Erstatter D1 (kørselsformularer pr. slags arbejde).
**AC:**
- [x] En kørsel har sin egen flade; koblingen til områder (ha pr. område) regnes ud fra den.
- [x] Detaljer pr. slags arbejde i egne tabeller; gødning gemmer kg N/P/K pr. ha.
- [x] "Kun en del": midlertidig deling af de valgte områder; de valgte stykker bliver kørslens flade, og mængder regnes af det areal.
- [x] Et område med udført såning kan ikke deles eller samles; før da flytter planlagt arbejde med, og udført arbejde bliver på det nedlagte område.
- [x] Én formular pr. slags arbejde (jordbearbejdning, gødning, kalk, sprøjtning, såning, høst, andet) med planlæg/udført og "hvor".
- [x] Værktøjslinjen er "Kørsel ▾", "Afgrøde", "Opdeling ▾".

### D3b Plan rettes, udført arbejde versioneres (M) – færdig 2026-12-03
**Løsning:** PO-beslutning: planen rettes frit (audit med før/efter). Udfør gør en planlagt opgave til udført (samme række).
Udført arbejde overskrives aldrig: Ret laver en ny version (`erstatter_id`), Annullér beholder rækken med begrundelse.
Databasen håndhæver det med triggers; auditloggen kan kun skrives til (migration 0011). Delvist udført og "lås sæson" venter.
**AC:**
- [x] Planlagt arbejde kan rettes (dato, redskab, dybde, dosis, note) og slettes; ændringen står i auditloggen med før og efter.
- [x] Udfør: dato (ikke i fremtiden) og dosis kan rettes, og opgaven bliver udført (samme række, `udfoert_af`).
- [x] Ret udført arbejde: ny version med valgfri begrundelse; den gamle er uændret og markeret erstattet; kun den nyeste kan rettes.
- [x] Annullér kræver en begrundelse; annulleret arbejde vises overstreget med grunden og tæller ikke med i loggen.
- [x] Databasen afviser at ændre eller slette udført arbejde (også dets områder og input) og at ændre auditloggen.

### P9 Planlægningsside på kortet (L) – færdig 2026-12-03
**Løsning:** PO: vælg afgrøder, tilføj gødning, sprøjtning, jordbearbejdning og høst med datoer, med klik på markerne og deling og
samling af områder. `/plan?aar=`: tryk områder til på kortet; værktøjslinjen åbner én formular ad gangen; planlagt arbejde
gemmes som planlagte aktiviteter (én pr. mark) og vises i en liste efter dato. Erstatter P4/P5 i første omgang (P6–P8 venter).
**AC:**
- [x] Afgrøde (med sort og efterafgrøde) sættes på alle valgte områder, også i flere marker.
- [x] Jordbearbejdning (redskab, dybde), gødning (input fra kataloget, dosis), sprøjtning (middel, dosis), høst og andet arbejde planlægges med dato.
- [x] Planlagt arbejde vises efter dato med område, areal og detaljer og kan slettes.
- [x] Del område med en tegnet linje (snap); stykkerne beholder afgrøden; resten af marken røres ikke.
- [x] Saml naboområder i samme mark til ét område; saml flere marker til én mark (områder, afgrøder og arbejde følger med).
- [x] Områder med markarbejde deles og samles ikke; fejl forklares.

### B9 Bedrift: oversigt og markår-editor (M) – færdig 2026-12-03
**Løsning:** PO: for rodet; ét skridt ad gangen. `/bedrift` viser kun et oversigtskort over markåret (dropdown) og knapperne
"Opret nyt markår" og "Rediger markår". Editoren (`/bedrift/markaar/<år>`) viser de indberettede marker fra et valgt år i kortets
udsnit; tryk vælger/fravælger (grøn = valgt), "Vælg alle fra CVR", "Fravælg alle", Gem. Øvrige bedriftssider er skjult (B6, B1, B8
findes stadig, men linkes ikke).
**AC:**
- [x] Oversigten viser markårets marker farvet efter afgrøde, med årsvælger; uden marker kun "Opret nyt markår".
- [x] Opret nyt markår: vælg år og hvilket års indberetninger der søges i → editoren.
- [x] Tryk på en mark vælger den (hver stribe for sig, rettet 2026-12-03); valgte skifter farve; antal og ha vises; Gem står over kortet og er kun aktiv ved ændringer.
- [x] Valgte striber med samme hovednummer (5-0, 5-0a1, 5-3) bliver dyrkningsområder i én mark; det, der ikke gemmes, står i beskeden.
- [x] "Vælg alle fra CVR" vælger alle markerne under et CVR i kildeåret.
- [x] Gem lægger nye marker ind og fjerner fravalgte striber fra markåret (ikke striber med markarbejde); auditlog.

### B8 Adresse og marker pr. dyrkningsår fra kandidater (M) – færdig 2026-12-02
**Løsning:** PO: jord kan være udlejet og indberettet af lejeren. Bedriften får en adresse (DAR via Datafordeleren), som alle kort
åbner ved. Ejendommen findes ud fra jordstykket på adressen og alle jordstykker med samme BFE; jordstykker lægges til og fjernes ved
at trykke på kortet. `/bedrift/marker?aar=` viser kandidatmarker: bedriftens CVR ∪ marker på ejendommens matrikler (andet CVR,
fx udlejet) ∪ marker inden for 1,5 km af adressen. Tryk på en mark lægger den ind i sæsonen med sine delmarker.
**AC:**
- [x] Adressen søges som "vej nr by" og gemmes med punkt, slået op på serveren. Kortene åbner ved adressen.
- [x] "Find ejendommen ud fra adressen" vælger alle jordstykker med samme BFE som jordstykket på adressen.
- [x] Tryk på kortet lægger et jordstykke til eller fjerner det, gemt med det samme og i auditloggen.
- [x] Kandidater er markeret som egne, på ejendommen eller i nærheden, og om de allerede er lagt ind i sæsonen.
- [x] En udlejet mark (andet CVR) kan lægges ind; delmarker følger med; to gange giver "findes allerede".

### B2 Ejendom (S) – færdig 2026-12-02 (bygget med B1)
**AC:**
- [x] `/bedrift/ejendom` viser jordstykkerne på kort og i en liste med beregnet areal og samlet areal (Matriklen2 har intet registreret areal i dette lag). Forvalgt: jordstykker, som en mark dækker mindst 0,1 ha og 20 % af.
- [x] Et jordstykke kan fjernes fra ejendommen (fravælges; det bliver i databasen som kandidat).

### B3 Marker inden for ejendommen (S)
**AC:**
- [ ] "Ny mark fra jordstykke" opretter en mark med jordstykkets geometri, som derefter kan rettes til.
- [ ] En mark, der ligger mere end 0,05 ha uden for ejendommens jordstykker, får en advarsel på marksiden og i marklisten.

### B7 Referencelag: markblokke og jordbund (S)
**AC:**
- [ ] Kortet kan vise markblokke (SGAV, aktuelt år) og jordbundskortet (JB-nr.) som lag, hentet for bedriftens område og gemt som kopi.
- [ ] Marksiden viser markblok og den dominerende JB-nr. for marken. En mark, der stikker mere end 0,05 ha uden for sin markblok, får en advarsel.

---

## M7 – Høst og notater

### D5 Høst og halm som skøn (S)
**AC:**
- [x] Høst med skønnet 5,0 t/ha på 4,8 ha giver 24,0 t. Angives i stedet 24 t i alt, beregnes 5,0 t/ha. (`tests/test_hoest.py`)
- [x] Angives vand %, vises også mængden ved standardvand (15 % for korn, kan rettes pr. sammensætning): `t × (100−vand)/(100−standard)`.
  Afvigelse: standardvand er en antagelse pr. afgrødegruppe (korn/bælgsæd 15 %, olie 9 %) på /viden/antagelser, ikke pr. sammensætning.
- [x] Halm: 40 baller à 0,25 t giver 10 t. Metoden (skøn, læs, vejet) gemmes, så vejning kan komme senere. (migration 0032)
- Screenshots mangler.

### D7 Notat med foto og position (M) – færdig 2026-12-05
**Bygget:** `notater.py`, `/notater` (tekst, foto fra kameraet, telefonens position med "Brug min position"), tabellen
`notat` (migration 0033, RLS). Fotos skaleres med Pillow, drejes rigtigt og gemmes som JPEG uden EXIF.
**AC:**
- [x] Et notat med et punkt inde i 3b kobles til 3b. Et punkt uden for alle marker gemmes uden område. (`tests/test_notater.py`)
- [x] Et foto op til 10 MB gemmes nedskaleret til højst 2000 px og uden EXIF-position.
- [x] Notater vises som punkter på kortet og i loggen. Loggen: driftsloggen under Drift; kortet: `/api/notater` (GeoJSON), laget Notater på kortet (O2).

### D8 "Her": område ud fra telefonens position (S) – færdig 2026-12-05
**Bygget:** `GET /api/her` (`notater.area_at`) og knappen "Her" på Plan. Den henter en frisk position og vælger området.
**AC:**
- [x] En position inde i 3b vælger 3b i kørselsformularen. En position uden for alle marker giver en besked. API: `tests/test_notater.py`;
      Playwright med geolocation kørt mod demo-databasen ("Du står i 3b", "Du står ikke i nogen af sæsonens marker"). `docs/screenshots/d8-her-mobil.png`.

### O3 Sæsonopgørelse og udbyttehistorik (S)
**AC:**
- [x] `/overblik?saeson=2027` viser pr. sammensætning: areal, høstet mængde og t/ha, samt antal kørsler pr. arbejdstype.
  Sammensætning = afgrøde + sort; t/ha også ved standardvand; planlagte kørsler i parentes. (`tests/test_overblik.py`)
- [x] Marksiden viser udbytte pr. sæson for markens områder: fanen Historik på marksiden (O1), også indtastede
  udbytter fra tidligere år (V6). (`tests/test_markside_faner.py`)
- Screenshots mangler.

---

## M8 – Overblik

### O1 Markside med faner (S) – færdig 2026-12-05
**Bygget:** `markside.py`; fanerne vælges med `?fane=` (ingen JS). Kørsler: planlagte og udførte i sæsonen. Historik:
sammensætning, høst pr. område (delt efter ha) og t/ha pr. sæson, indtastede udbytter, og "Pløjet i x af y sæsoner"
(redskab Plov tæller som vendt). Grænse: kortskitse og arealer pr. område.
**AC:**
- [x] Marksiden har fanerne Oversigt, Kørsler, Historik og Grænse. Historik viser sammensætning og udbytte pr. sæson og hvor ofte jorden er vendt.

### O2 Kort med lag og handlinger (S) – færdig 2026-12-05
**Bygget:** lagvælger på `/bedrift/tegn` (`kort.js`). "Ny kørsel her" åbner Plan med området valgt (`?omraade=`); "Notat her" åbner
notatet med det trykkede punkt.
**AC:**
- [x] Lagene matrikler, marker, områder og notater kan slås til og fra. (Playwright mod demo-databasen)
- [x] Tryk på et område giver "Ny kørsel her", "Notat her" og "Åbn mark". (Playwright; `tests/test_notater.py` for notatet;
      `docs/screenshots/o2-kort-popup-mobil.png`)

### O4 Fællesskema-liste (S) – færdig 2026-12-05
**Bygget:** `indberetning.py`, side `/bedrift/indberetning` (knap "Fællesskema-liste" under Marker), CSV med semikolon,
decimalkomma og BOM, så dansk Excel åbner den.
**AC:**
- [x] `/overblik/faellesskema?saeson=2028` viser pr. mark: områder, areal (2 decimaler), indberetningskode og efterafgrøde, og kan hentes som CSV.
      *(adressen er `/bedrift/indberetning`, da appen ikke har et /overblik-menupunkt; `test_indberetning.py`)*
- [x] Et dyrket område uden kode vises som en advarsel.

### O5 Markplan til traktoren (S) – færdig 2026-12-05 (screenshots og en prøveudskrift mangler)
**Bygget:** `udskrift.py`, side `/bedrift/udskrift` (knap "Markplan til traktoren"): kortet er en SVG tegnet på serveren
(ST_AsSVG), så den kan udskrives uden kortfliser; afkrydsningsfelt "Udført" og en linje til noter kun på papiret.
**AC:**
- [x] `/overblik/markplan?saeson=2028` har én side pr. mark ved udskrift (print-CSS): kort over områderne, sammensætninger og planlagte kørsler.
      *(adresse `/bedrift/udskrift`; `test_udskrift.py`; selve sideskiftet er ikke tjekket på papir)*

---

## Senere
| Emne | Hvad vi gør nu for at holde døren åben |
|---|---|
| Registrering uden net (offline) | Klient-id på kørsler fra start |
| Domæne, offentlig HTTPS, passkeys | Auth er bygget til internettet |
| GPS-spor fra AgOpenGPS (import, kørsel ud fra spor, snap til spor) | `Redskab.arbejdsbredde_m`; spor kobles til kørsler |
| Udledningsgrænser og kvælstofretention (N-regulering 2027) som lag | SGAV's lag er afprøvet (`decisions/003-datakilder.md`) |
| Jordprøver, næringsstoffer pr. mark, N-register | Inputs har N/P/K; notater har punkter |
| Lager, fuld eksport, API | Kernen er adskilt fra adaptere |
| Afgrødegenkendelse fra satellit (radar + Sentinel-2): tjek af registrerede afgrøder, tidlig fremspiring, høst og pløjning set fra radar. Træning på Landbrugsstyrelsens åbne indberetninger i området, test på bedriftens egne 5 år. Først en prøve: ca. 500 marker i 2025, kan byg og havre skelnes? *(idé fra PO 2026-12-09)* | V7 gemmer radar pr. dag; openEO kan regne middel pr. mark hos CDSE |

---

## M10 – Flere bedrifter *(godkendt af PO 2026-12-04)*

I dag er systemet bygget til én bedrift: `bedrift_id` findes på marker og matrikler, men ikke på kørsler, inputs,
maskiner, lager og spor, og brugere er ikke knyttet til en bedrift. Det skal på plads, før der kommer flere tabeller
med gårdens data (jordprøver, priser, scenarier), ellers bliver ombygningen dyrere for hver opgave.

### F1 Bedriften som lejer (L) – færdig 2026-12-04
**Løsning (migration 0017):** Databasen holder bedrifterne adskilt med PostgreSQL Row-Level Security, så ingen forespørgsel
kan glemme det: webappen arbejder som rollen `markregister_app` (ikke superbruger), hver forespørgsel sætter den aktive
bedrift, tabeller med gårdens data har `bedrift_id` (standard: den aktive bedrift) og en regel; tabeller under en mark,
kørsel eller et spor ses kun gennem forælderen. En bruger hører til bedrifter med en rolle (ejer, medarbejder, konsulent
med læseadgang) og skifter bedrift i menuen. Id'er fra telefonen (spor, offline-kørsler) er unikke pr. bedrift.
**AC:**
- [x] Migrationen lægger alle eksisterende data og brugere på den nuværende bedrift og kan køres ned igen (testene kører alle migrationer ned og op).
- [x] Test med to bedrifter: plan, maskiner, gødning, Drift og kortets områder viser kun egne data; den anden bedrifts
      opgave, område, maskine og spor giver 404/422; samme spor-id giver et eget spor uden at røre den andens.
- [x] RLS holder bedrifterne adskilt direkte i databasen (som app-rollen, uden appens hjælp), og en ny række lander i den aktive bedrift.
- [x] Auditloggen viser bedriften.
- [x] En konsulent kan læse, men ikke gemme; skift til en bedrift, man ikke hører til, afvises.
- [ ] Backup-rundtur på en frisk server med den nye rolle (`MARKREGISTER_DOCKER_TESTS=1`, `test_backup.py`). *(gendannelsen opretter
      rollen først; testen er ikke kørt pga. PC'ens hukommelse)*

### F2 Fælles viden og egne data (S) – færdig 2026-12-05
**Løsning:** Afgrødekoder, normer, tilskudsordninger, vidensbase og modelkoefficienter er fælles for alle bedrifter
(én kilde, opdateres ét sted). Gødnings- og frøtyper kan være fælles skabeloner, men lager og priser er bedriftens egne.
**AC:**
- [x] Datamodellen har en tydelig grænse: fælles tabeller har ikke `bedrift_id`, bedriftens tabeller har (eller ses gennem
      forælderen) og har RLS. `tests/test_faelles_data.py` fejler, hvis en ny tabel ikke er placeret på en af siderne.
- [x] En ny bedrift starter med standardtyperne som skabeloner (formularens standardtyper; eget lager starter tomt).

### F3 Nye bedrifter og brugere (M) – færdig 2026-12-05 (drift uden for wifi mangler)
**Løsning:** Administrator opretter en bedrift og inviterer ejeren (link + 2FA-opsætning). Drift uden for gårdens wifi
(domæne, T0.6) er en forudsætning for andre brugere. Betaling og licensstyring er uden for denne opgave.
**AC:**
- [x] `markregister opret-bedrift` og `markregister inviter`; ejeren kan også invitere fra Marker → "Brugere". Linket virker
      én gang, i 7 dage, for én e-mail; kun en hash af tokenet gemmes. Ny bruger vælger navn og kodeord og får 2FA (QR og
      gendannelseskoder); en eksisterende bruger (samme e-mail) tilknyttes, når vedkommende er logget ind.
- [x] En inviteret bruger ser kun sin bedrift; en medarbejder kan ikke invitere.
- [ ] Andre brugere skal kunne nå appen uden for gårdens wifi (domæne, T0.6). *(ikke gjort)*

---

## M9 – Viden og beslutningsstøtte *(godkendt af PO 2026-12-04)*

**Mål:** Et "konsulent-modul", der hjælper med at vælge afgrøder, sorter, metoder og gødning: hvad giver mest, hvad
udleder mindst, og hvad kan søges i tilskud. Både konventionel og økologisk drift skal kunne regnes igennem.

**Principper:**
- **Forklarbart:** hvert tal viser sine forudsætninger og kilder ("N-norm 136 kg N/ha: vårbyg, JB 4, forfrugt korn,
  gødskningsbekendtgørelsen 2026/27"). Ingen sort boks.
- **Faktormodel, der kan vokse:** udbytte og udledning beregnes som et grundtal (afgrøde × jordtype × region) ganget med
  faktorer (forfrugt, N-tilførsel, sort, såtid, vejr, markens egen historik). Hver faktor er en tabel med koefficienter,
  kilde, gyldighedsområde og usikkerhed. Nye faktorer kan tilføjes én ad gangen uden at ændre resten; mellem forsøgspunkter
  interpoleres (lineært eller med en tilpasset kurve, fx N-respons).
- **Usikkerhed vises:** lav / forventet / høj, når data er tynde. Hellere et interval end et falsk præcist tal.
- **Officielle tal vinder:** vores kvælstofberegning er et planlægningsestimat; den officielle kvote står i SGAV's værktøj.

### Fase 0 – afklaring

### V0 Datakilder: adgang, licens og kvalitet (M) – delvist færdig 2026-12-04 (SGAV var nede; tjekkes igen)
**Løsning:** Prøv hver kilde fra koden og skriv resultatet i `decisions/004-datakilder-viden.md` (som 003):
jordbundskort med JB-nr. (Miljøportalens Arealdata / Landbrugsstyrelsens Jordbundskort), Danmarks Højdemodel og lavbund
(Dataforsyningen), oversvømmelseskort (Klimadataportalen), SGAV's udledningsgrænser pr. ha (kortlag), DMI (observationer,
klimadata og prognose; ifølge DMI nu uden API-nøgle), Landsforsøgene / SortInfo og de økologiske sortsforsøg (Zenodo),
Danmarks Statistiks høststatistik, Sentinel-2.
**AC:**
- [ ] For hver kilde: virker (ja/nej), format, licens, opdatering, eksempel-svar gemt som testfixture.
      *(alle undtagen SGAV's GeoServer, der var nede til vedligeholdelse, og oversvømmelseskort, der ikke er fundet maskinelt;
      se `decisions/004-datakilder-viden.md`)*
- [x] Kilder, der ikke kan hentes maskinelt (fx SortInfo), har en plan B (manuel indtastning eller PDF-tabeller).

### Fase 1 – kend dine marker

### V1 Afgrødehistorik pr. mark (M) – færdig 2026-12-05 (fælles side "Markdata", migration 0023)
**Løsning:** SGAV's markkort for de seneste 5–10 år hentes for bedriftens marker (overlap), så hver mark har sin forhistorie.
**AC:**
- [x] Hver mark viser afgrøde pr. år de seneste 10 år (den største afgrøde; andel, hvis den dækker under 90 %).
- [x] Forfrugten for planåret udledes automatisk (`FieldFacts.forfrugt`); V9 og V12 skal bruge den.

### V2 Jordbund pr. mark (M) – færdig 2026-12-05 (kortlag mangler)
**AC:**
- [x] Hver mark har fordeling på JB-nr. og en dominerende jordtype (SGAV Jordbundskort 2024), vist på Markdata.
      *(kortlag mangler)*
- [x] Kan rettes manuelt (fx efter en jordbundsanalyse), og kilden vises; rettelsen beholdes, når kortene hentes igen.

### V3 Terræn, lavbund og oversvømmelse (M) – delvist færdig 2026-12-05
**Løsning:** Migration 0021 (`mark_terraen` pr. markversion), `terraen.py` (DHM-terræn fra Datafordeleren som TIFF, egen
læser; hældning; lavninger med "priority flood"), siden Marker → "Terræn".
**AC:**
- [x] Pr. mark: højde (middel, min, max), hældning (middel og stejleste 2 %), lavninger hvor vand samles (% og ha, dybeste).
- [ ] Andel lavbund og oversvømmelsesrisiko, og visning som kortlag. *(lavbund venter på SGAV; oversvømmelseskort er ikke fundet
      maskinelt; kortlag mangler)*
- [x] Marker med lavninger på mindst 10 % markeres med begrundelse (dræn eller ekstensivering). Lavbund kommer med SGAV.

### V4 Jordprøver (M) – færdig 2026-12-05
**Løsning:** Migration 0018 (`jordproeve`, adskilt pr. bedrift), `jordproever.py`, siden Marker → "Jordprøver".
**AC:**
- [x] Import af laboratoriets fil (CSV) og manuel indtastning: prøvepunkt, dato, Rt/pH, Pt, Kt, Mgt, humus.
      CSV med ; eller , som skilletegn, decimalkomma, cp1252, danske/engelske overskrifter, UTM eller bredde/længde;
      fejl vises med linjenummer. Prøver lægges på den mark, punktet ligger i; andre kan lægges på en mark i hånden.
- [x] Kort og tal pr. mark med prøvernes alder; marker uden prøver eller med prøver over 5 år gamle markeres.
- [ ] Screenshots. *(ikke taget: PC'ens hukommelse)*

### V5 Vejr: historik og prognose (M) – færdig 2026-12-05 (indstråling og daglig automatik mangler)
**Løsning:** Migration 0019 (`vejr_doegn` pr. station/dag/parameter, fælles; bedriftens stationer), `adapters/dmi.py`,
`vejr.py`, siden Marker → "Vejr", `markregister hent-vejr`, prognoselinjen på Drift.
**AC:**
- [x] Daglig nedbør (nærmeste regnmåler) og temperatur (middel, min, max; nærmeste vejrstation) fra DMI fra 2000,
      gemt lokalt; "Hent vejrdata" og `markregister hent-vejr` henter kun det manglende.
- [ ] Indstråling og daglig automatisk opdatering. *(indstråling findes ikke på de nærmeste stationer; automatik kræver en
      planlagt kørsel af `hent-vejr`, fx Windows' Opgavestyring – spørgsmål til PO)*
- [x] Pr. sæson: nedbør pr. måned med normal, vinternedbør okt.–mar. med normal, temperatursum; prognose for de næste
      dage på Drift og Vejr-siden (Plan mangler). Normal = gennemsnit af arkivets andre hele år.
- [x] Vejrdata ligger i en form, V12 kan bruge (station, dag, parameter, værdi; vinternedbør som udvaskningsindikator).

### V6 Udbytte pr. mark og år (S) – færdig 2026-12-05 (pr. jordtype og V12-brug mangler)
**Løsning:** Migration 0020 (`udbytte` til indtastede år, adskilt pr. bedrift; `statistik_udbytte` fælles; bedriftens
område), `adapters/dst.py` (Danmarks Statistik HST77 2006–2024 + HST88 2025-), `udbytte.py`, siden Marker → "Udbytte".
**AC:**
- [x] Udbyttehistorik pr. mark, år og afgrøde: fra udførte høstkørsler (mængde / areal, også ved 15 % vand) og indtastede
      ældre år; sammenlignet med Danmarks Statistiks gennemsnit for afgrøden i det valgte område samme år (indeks 100).
- [ ] Sammenligning pr. jordtype. *(Danmarks Statistik deler ikke på jordtype; kræver V2 og forsøgsdata, V11)*
- [x] Bruges som "egen-mark-faktor" i V12. *(fra 1 år, men trukket mod 100: 1 år tæller en tredjedel)*

### V7 Satellit: afgrødens tilstand pr. mark (L) – færdig og deployet 2026-12-09 (migration 0039)
**Mål:** Se afgrødens tilstand på hver mark gennem sæsonen uden at gå dem alle, sammenligne med tidligere år og
bygge data op til udbyttemodellen (V12). For PO og konsulenten. PO har oprettet en konto hos Copernicus Data Space
(CDSE) og givet lov til at sende markgrænser (2026-12-09).

**Adfærd (Given/When/Then):**
- [x] Givet nøglerne i `.env`, når "Hent satellitdata" (eller `markregister hent-satellit`) køres, så hentes
      **pixelværdierne** (10 m) fra Sentinel-2 (NDVI, NDRE, NDMI) inden for markerne for alle datoer siden sidste
      hentning, første gang fra 1/1-2024 (tre sæsoner), og gemmes lokalt. Alt videre regnes lokalt, uden nye kald.
      *(PO 2026-12-09: år før bedriftens første markgrænser bruger de første grænser, så 2024–25 hentes med
      2026-grænserne.)*
- [x] Hentningen sker for **hele bedriften på én gang**: markerne samles i klynger (marker inden for ca. 5 km af
      hinanden), og hver klynge er ét openEO-job med alle markernes polygoner. Kun polygoner sendes, ingen navne.
- [x] Skyer pr. pixel: kun pixels, som Sentinel-2's egen klassificering (SCL) kalder vegetation eller bar jord, får en
      værdi; resten gemmes som "ingen data". En dag gemmes, så snart én pixel i marken er gyldig. *(PO 2026-12-09:
      også en dag med 20 % skyfri er brugbar.)*
- [x] **Kort med punkter:** På et satellitkort over marken kan man sætte et eller flere punkter. Ved siden af vises
      tidsserien for hvert punkt (gennemsnit af pixels inden for 10 m af punktet, kun gyldige). Punkterne kan gemmes
      pr. mark og bruges igen næste år.
- [x] Kortet viser valgfri dag som farvelag (NDVI m.fl.) med skyer som tomme pixels, og man kan bladre mellem dage.
- [x] Markens gennemsnit vises **med dækning**: hver dag har et tal og "x % af marken set". Dage under 50 % dækning
      vises tydeligt svagere, og man kan selv vælge grænsen. Gennemsnittet regnes kun over de samme pixels, når to
      dage sammenlignes, så skyer ikke flytter tallet. *(PO: forsigtighed med middelværdier.)*
- [x] Kantpixels: pixels, der ikke ligger helt inden for marken (10 m indad), bruges ikke. En mark med under 10
      pixels tilbage vises som "for lille eller smal til satellit".
- [x] Sentinel-1-radar (VH/VV) hentes på samme måde (radaren har ingen skyer), så der også er data i overskyede perioder.
- [x] Graferne viser i år mod de tidligere år; radaren som en separat graf (ingen dobbelt y-akse); og teksten
      "Contains modified Copernicus Sentinel data <år>" under kort og grafer.
- [x] Ændres en marks grænse, hentes sæsonen for den mark igen, og tallene for den gamle grænse slettes.
- [x] En ny kørsel samme dag laver ingen dubletter.
- [x] Hver kørsel henter de sidste 3 dage igen, så billeder, som Copernicus først gør færdige senere, kommer med
      (ingen dubletter; koster ikke flere jobs). *(PO 2026-12-09)*

**Ikke med (senere, egne opgaver):** automatisk zoneinddeling (kortet viser pixels, men inddeler ikke selv), varsel om
tynde efterafgrøder, forslag til journalen
ud fra høst og pløjning set fra radar, HR-VPP, data fra før 2024, kommercielle satellitter (Contributing Missions) og
automatisk daglig kørsel (samme åbne spørgsmål som for `hent-vejr`).

**Fejl og kanttilfælde:**
- Ingen nøgler: Knappen og kommandoen forklarer, hvordan man opretter en OAuth-klient. Intet går i stykker.
- CDSE nede, timeout eller afvist (401/403): De gemte tal bevares, fejlen vises og logges, og næste kørsel prøver igen.
- Kvoten brugt op (402/429): Kørslen stopper pænt, og det, der nåede at komme hjem, gemmes.
- Et job, der fejler for én klynge, stopper ikke de andre.
- Afbrudt kørsel: Næste kørsel fortsætter fra den sidste gemte dato pr. mark.

**Data:** PostGIS' egen rastertype (udvidelsen `postgis_raster`, som findes i vores PostGIS-image). Ny tabel
`satellit_billede` (bedrift, sæson, klynge, dato, kilde `s2`/`s1`, et raster med ét bånd pr. indeks i EPSG:25832 på et fast
10 m-gitter, "ingen data" for skyer og alt uden for markerne, hash af de brugte grænser): én række pr. klynge og dag.
Plus `satellit_punkt` (bedrift, mark, navn, punkt) og `satellit_koersel` (start, slut, fejl, credits brugt). Alle er
bedriftens egne og har row-level security. Skøn: under 50 MB pr. år for ca. 80 ha. Gemmes for altid og er med i den
almindelige backup. *(PO 2026-12-09: brug de rigtige grænser; brief godkendt; rasterpakker må tilføjes.)*

**Opsætning:** `MARKREGISTER_CDSE_CLIENT_ID` og `MARKREGISTER_CDSE_CLIENT_SECRET` (OAuth-klient med Client Credentials,
lavet af PO i Sentinel Hub Dashboard). Kun i `.env`; tomme linjer i `.env.example`.
**Ny afhængighed:** Python-pakken `openeo` (Apache-2.0), låst med `uv add`. *(godkendt af PO 2026-12-09)*
Plus `rasterio` til CDSE's GeoTIFF'er (godkendt af PO 2026-12-09). Client credentials virkede i openEO (prøvet
2026-12-09), så reserven med Sentinel Hubs Process API blev ikke brugt. OAuth-klienten er **ikke** en "single page application".
Client credentials i openEO kaldes "eksperimentel" af CDSE; virker det ikke, er reserven at hente via Sentinel Hubs
Process API med samme klient.

**Grænseflader:** Udgående HTTPS til `openeo.dataspace.copernicus.eu` og `identity.dataspace.copernicus.eu`. Knap på
Markdata-siden, kommandoen `hent-satellit` og en graf på marksiden. Ingen nye porte.

**Begrænsninger:** Skal holde sig inden for den gratis kvote (10.000 openEO-credits pr. måned). Forbruget måles ved
første rigtige kørsel og skrives i `docs/verifikation.md`. Beregningen sker hos CDSE, ikke på pc'en. Privatliv: kun
polygoner forlader bedriften (godkendt af PO 2026-12-09).

**Verifikation:** Tests med optagede svar (ingen net i testene) for klynger, skyfilter pr. pixel, kantpixels,
punktets tidsserie, gennemsnit med dækning (samme pixels ved sammenligning), dubletter, ændret grænse og fejl.
Browsertest af kortet: sæt et punkt, se tidsserien, blad mellem dage. Én manuel kørsel mod CDSE med rigtige nøgler. Screenshot af grafen på mobil og desktop.

### V7b Satellitbilleder som lag: RGB, falsk farve, lagvælger og bedriftskort (M) – bygget 2026-12-09, ikke deployet (migration 0040)
**Mål:** Se væksten med øjnene gennem sæsonen: et farvebillede pr. dag oven på luftfotoet, så man kan bladre og se,
hvornår marken bliver grøn, gul, høstet eller pløjet, hvor der står vand, og større pletter. For PO. Ønsket 2026-12-09.

**Adfærd (Given/When/Then):**
- [x] Givet en hentning, så hentes også blå og grøn (B02, B03), og der gemmes et RGB-lag og et falsk-farve-lag
      (nær-infrarød, rød, grøn) pr. dag, med skyer som gennemsigtige pixels, ligesom indeksene.
- [x] Givet dage, der allerede er hentet uden RGB, når man trykker "Hent satellitdata", så hentes de igen med de nye bånd
      (én gang; derefter kun det nye).
- [x] På satellitsiden vælges laget direkte på kortet (NDVI, NDRE, NDMI, radar, RGB, falsk farve) uden at genindlæse siden,
      og en skyder styrer gennemsigtigheden (0–100 %, start 85 %). Valget huskes, når man blader mellem dage.
- [x] Et nyt **bedriftskort** (`/bedrift/satellit`, fane under Marker) viser alle marker på én gang med samme lagvælger,
      skyder og bladring mellem dage. Dagene er dem, hvor mindst én mark har data; marker uden data den dag er tomme.
      Et klik på en mark åbner dens satellitside.
- [x] RGB og falsk farve strækkes ens for alle dage (fast skala), så dagene kan sammenlignes; ikke automatisk pr. billede.
- [x] Kildeteksten "Contains modified Copernicus Sentinel data <år>" står under kortet.

**Ikke med:** billeder uden for markerne (omgivelser), egen zoneinddeling, animation/afspilning, download af billeder,
afgrødegenkendelse (egen idé under Senere).

**Fejl og kanttilfælde:** Dage med lutter skyer på en mark vises tomme for den mark. Mangler RGB for en dag (hentet før
V7b og ikke hentet igen endnu), er RGB-laget tomt, og siden siger "hentes ved næste hentning". Fejl ved hentning som i V7.

**Data:** RGB og falsk farve gemmes som et ekstra raster pr. klynge og dag i `satellit_billede` (kilde `rgb`, fire bånd
8-bit: blå, grøn, rød, nær-infrarød; 0 = ingen data), ikke som float-bånd: 4 byte pr. pixel. Skøn: under 5 MB ekstra pr. år for jeres 8,8 ha.
Ny migration udvider tjekket på `kilde`.

**Opsætning og afhængigheder:** ingen nye nøgler, ingen nye pakker.

**Grænseflader:** `/bedrift/satellit` (ny side), `/api/satellit/bedrift/dage`, `/satellit/bedrift/billede/<dato>.png`;
lagvælger og skyder på `/marker/<id>/satellit`. Ingen nye porte.

**Begrænsninger:** credits: samme antal jobs, lidt mere data pr. job; den første genhentning er 6 jobs for 2024–26.
Hele bedriften i ét PNG pr. dag og lag (beskåret til markernes omrids).

**Verifikation:** tests med den falske Copernicus for de nye bånd, genhentning af gamle dage, RGB-skala, bedriftsdage og
billede; browsertest: skift lag, skyder, blad mellem dage på bedriftskortet. Skærmbilleder på mobil og desktop.
- Skala: synlige bånd 0–0,3 og nær-infrarød 0–0,6 i reflektans; lysere klippes. Ældre dage hentes igen, når en klynge
  har Sentinel-2-billeder, men ingen farvebilleder. *(valg ved bygning 2026-12-09)*

### U9 Kortet som overblik: farvekod efter felt, lag til og fra, live position (L) – listen godkendt af PO 2026-12-09, brief skrives
**Ønske (PO):** På kortet vælges, hvad markerne farvekodes efter, så man kan sidde og forstå bedriften. Baggrunde og lag
slås til og fra. Live markør for en medarbejder, der kører.

**Farvekod efter (K = kompleksitet, V = værdi; S/M/L):**
| Felt | Kilde (har vi?) | K | V |
|---|---|---|---|
| Afgrøde | har (i dag) | – | H |
| Forfrugt / sidste års afgrøde | sædskifte, Markdata-historik (har) | S | H |
| Status i sæsonen: sået, gødet, høstet, forsinket arbejde | kørsler (har) | S | H |
| Planlagt og givet kvælstof, kg N/ha | Kvælstof (har) | S | H |
| Vandingsbehov: underskud i rodzonen, mm | Vanding (har, pr. mark) | S | H (vandede marker) |
| Jordtype (JB) | Markdata (har) | S | M |
| Kalkbehov (Rt) og Pt/Kt | Jordprøver (har, punkter → middel pr. mark) | S | M |
| Hældning og lavninger | Terræn (har) | S | M |
| Tørverig lavbund og udledningsgrænse | Markdata (har) | S | M |
| Udbytte t/ha og dækningsbidrag kr/ha | Udbytte, DB (har) | S–M | M |
| NDVI seneste dag og ændring på 14 dage | V7 (har efter hentning) | M | H |
| Nattetemperatur pr. mark | DMI har kun stationer og 2,5 km-prognose: ens for alle marker inden for 15 km. Frostlommer kan anslås fra terrænet (lavninger) | M–L | L–M |

**Lag og baggrunde til og fra:**
| Lag | Kilde | K | V |
|---|---|---|---|
| Luftfoto, OpenStreetMap | har | – | H |
| Skyggekort / hældning | Danmarks Højdemodel via Datafordeler (samme nøgle) | S | M |
| Bluespots (lavninger, hvor vand samles ved skybrud) | Klimadatastyrelsen / Dataforsyningen (lagnavn tjekkes) | S–M | M–H |
| Oversvømmelse fra hav og vandløb | Klimaatlas / Kystdirektoratet (tjekkes) | S–M | L–M (afhænger af beliggenhed) |
| Jordbundskort, lavbund | SGAV's kort (bruges allerede som data) | S | M |
| Kvælstofretention og udledningsgrænser 2027 | SGAV's WFS-polygoner (hentes allerede til Markdata); vises som polygoner farvet på en skala fra hvid (lav) til blå (høj) med forklaring af skalaen, og tal ved klik; ikke som GeoTIFF *(PO 2026-12-09)* | S | M–H |
| Matrikler | Datafordeler (har nøgle) | S | M |
| Satellit pr. dag: NDVI, RGB m.fl. | V7/V7b | M | H |
| Jordprøvepunkter, notater med foto | har | S | M–H |
| Udførte kørsler med GPS-spor | har sporene | S–M | H |
| Live position af en, der kører | Drift sender punkter hvert 10. s, når der er net | M | M–H |

**Live position:** Drift sender allerede GPS-punkter hvert 10. sekund, mens der optages, *når telefonen kan nå serveren*.
I dag kan den kun det på gårdens wifi; ude på marken venter punkterne, til der er net. Live kræver adgang udefra
(VPN/Tailscale eller domæne, T0.6), så det hænger sammen med den beslutning. *(PO 2026-12-09: VPN til PO's telefon findes nu,
så live position kan bygges.)*

**Brief, første omgang (U9a) – godkendt af PO 2026-12-09; bygget 2026-12-09:**
- **Hvor:** oversigtskortet Marker → "Kort og markliste" (`/bedrift`). Et panel over kortet: "Farv efter" (én ad gangen)
  og "Lag" (afkrydsning, flere ad gangen). Valget huskes i browseren.
- **Farv efter:** afgrøde (som i dag), forfrugt, status i sæsonen (planlagt / sået / gødet / høstet / forsinket),
  kvælstof givet og planlagt (kg N/ha), vandingsbehov (underskud i mm), retention (%), jordtype (JB).
  Talværdier på en fast skala i én farve, hvid til blå; kategorier med faste farver. Forklaring under kortet, og et klik på
  en mark viser værdien. Mangler en værdi, er marken grå med skraveringen "ingen data".
- **Lag:** hældning (skyggekort fra Danmarks Højdemodel via Datafordeler), bluespots (Klimadatastyrelsen, lagnavn
  bekræftes), kvælstofretention og udledningsgrænser 2027 (SGAV-polygoner, hvid til blå, tal ved klik), kørte spor i året,
  live position.
- **Live position:** en markør pr. igangværende optagelse i Drift med førerens navn, opdateret hvert 10. s fra de punkter,
  der allerede sendes. Ældre end 2 minutter: grå og "sidst set kl. …". Kun brugere i samme bedrift.
- **Ikke med:** nattetemperatur, NDVI som farve (V7b dækker det), udbytte og DB som farve (U9b), oversvømmelse fra hav
  (U9b, efter tjek af kilde), nye datakilder ud over de nævnte.
- **Fejl:** en ekstern kilde, der ikke svarer, giver laget "kunne ikke hentes" og resten virker. Ingen nøgle til
  Datafordeler: hældningslaget er skjult med en forklaring.
- **Data:** intet nyt gemt; eksterne lag caches som i dag. Ingen migration.
- **Verifikation:** tests pr. farvning (værdier og forklaring), lag-endpoints med falske kilder, live-API (kun aktive
  optagelser, kun egen bedrift), browsertest (skift farvning, slå lag til og fra); skærmbilleder mobil og desktop.
- [x] Farv efter: afgrøde, forfrugt, status, kvælstof, vandingsbehov, retention, JB (`kortfarver.py`).
- [x] Lag: jordprøver, hældning (Datafordeler `dhm_terraen_skyggekort`), kvælstofretention og udledningsgrænser 2027
      (under markerne), kørte spor, live position (`kortlag.py`).
- [x] Bluespots: beregnet selv ud fra højdemodellen (PO 2026-12-09), samme metode som Terræn: fyldt til overløbspunktet,
      vand dybere end 20 cm vises hvid til blå (0–1 m). Hele området rundt om markerne i ét billede; huskes et døgn.
- Live position i dag: én markør pr. optagelse, der ikke er afsluttet, med det nyeste punkt inden for 12 timer;
  grå efter 2 minutter uden nye punkter. Opdateres hvert 10. s, mens laget er tændt.

### Fase 2 – regler og tilskud

### V8 Tilskudskatalog (L) – færdig 2026-12-05 (lavbund og kortlag ikke tjekket)
**Løsning:** Alle arealordninger (grundbetaling, bio- og økoordninger, koblet støtte, varieret planteproduktion, miljø- og
klimavenligt græs, ekstensivering, økologisk arealstøtte m.fl.) med satser pr. år, kilde og betingelser. Betingelser, der kan
tjekkes ud fra planen (afgrødekode, areal, dyrkningsform, lavbund), kodes som regler.
**AC:**
- [x] Pr. planår: liste over ordninger, bedriften opfylder eller næsten opfylder, med kroner og "hvad mangler"
      (`/bedrift/tilskud`, `tilskud.py`): grundbetaling, varieret planteproduktion, økologisk arealstøtte, midlertidig
      ekstensivering, stivelseskartofler, miljø- og klimavenligt græs. Betingelser, appen ikke kan tjekke (aktiv landbruger,
      kortlag, sorter), står som noter.
- [x] Satser og regler er versioneret pr. år med link til bekendtgørelse eller faktaark; et forældet år advarer
      (`tilskud.RATES`, SGAV's endelige satser 2026).
- [x] Både konventionel og økologisk drift kan vælges pr. plan (til scenarier): markplanen eller et scenarie og drift vælges
      på siden. *(valget gemmes ikke på scenariet)*

### V9 Kvælstofregler og normer (M) – færdig 2026-12-05 (krav til husdyrgødningens udnyttelse mangler)
**AC:**
- [x] Afgrødenormer (afgrøde × jordtype × vanding) og forfrugtsværdier fra gødskningsbekendtgørelsen 2026/27 (BEK nr. 654,
      bilag 1, tabel 1), udtrukket af den officielle PDF til `data/kvaelstofnormer_2026_27.csv`, versioneret pr. planperiode.
- [ ] Krav til udnyttelse af husdyrgødning fra bekendtgørelsen. *(i dag bruges gødningstypens egen udnyttelse %)*
- [x] Test med kendte eksempler fra bekendtgørelsens tabel (vårbyg, vinterhvede, vinterraps, kartofler, ærter; forfrugt).

### V10 Udledningsgrænser og kvote (M) – færdig 2026-12-05
**AC:**
- [x] SGAV's udledningsgrænser 2027 (1 ha-felter) lægges på markerne (arealvægtet kg N/ha, kvote i kg, kystvandopland),
      og bedriftens samlede estimat vises.
- [x] Tydeligt forbehold og henvisning til SGAV's planlægningsværktøj (Tast Selv).

### Fase 3 – vidensbase og modelkerne

### V11 Vidensbase: forsøg, statistik og kilder (L) – første del færdig 2026-12-05 (økologiske sortsforsøg)
**Løsning:** Fælles tabeller (F2) for kilder (forsøg, rapport, statistik, år, link) og datapunkter (afgrøde, sort, dyrkningsform,
JB, region, forfrugt, N-mængde, såtid, år, udbytte, kvalitet). Import fra Landsforsøgene/SortInfo (PDF-tabeller eller
manuelt), de økologiske sortsforsøg (Zenodo) og Danmarks Statistiks høststatistik.
**AC:**
- [x] Hvert tal har en kilde med licens (`videns_kilde`); siden "Viden" viser pr. afgrøde antal forsøg, år, middel, spredning
      og de bedste sorter.
- [x] Import er gentagelig (`markregister importer-forsoeg`, opdaterer i stedet for dubletter) og testet.
- [ ] Konventionelle forsøg (Landsforsøgene/SortInfo) og Danmarks Statistik som kilde i samme base. *(senere)*

### V12 Modelkerne: faktormodel med forklaring (L) – første del færdig 2026-12-05
**Bygget:** `udbyttemodel.py`. Grundtal = Danmarks Statistik for afgrøden i bedriftens område (ellers hele landet), seneste
5 år før sæsonen; faktorer for jordtype (bekendtgørelsens normudbytte for markens JB-kolonne / middel af kolonnerne),
forfrugt (parentes-udbyttet ved ikke-korn, tabel 1 note 2) og markens egne år (V6-indeks trukket mod 100 med n/(n+2)).
Vist på Marker → "Udbytte" som "Forventet udbytte <år>" med hver faktor, forklaring og kilde.
**Løsning:** `udbytte = grundtal(afgrøde, JB, region) × faktor(forfrugt) × faktor(N) × faktor(sort) × faktor(såtid) × faktor(vejr) × faktor(egen mark)`.
Hver faktor er en koefficienttabel med kilde, gyldighed og usikkerhed; manglende faktorer er 1 med bred usikkerhed.
**AC:**
- [x] Resultatet viser bidraget fra hver faktor og et interval (lav/forventet/høj). *(interval = DST's udsving ±1 sd)*
- [x] En ny faktor tilføjes med en tabel og en test, uden at ændre de andre. *(en funktion der returnerer `Factor`)*
- [ ] N, sort, såtid og vejr som faktorer. *(V13, V11, V5)*
- [ ] Interpolation mellem forsøgspunkter er testet (lineært og kurvetilpasning); uden for forsøgenes område advares der.

### V13 N-respons og økonomisk optimal N-mængde (M) – første del færdig 2026-12-05
**Bygget:** `noptimum.py`: normen er ankeret (normerne er det økonomiske optimum ved Normudvalgets priser);
optimum flyttes ca. 5 kg N/ha pr. enhed prisforhold (SEGES, 58 vårbygforsøg). Kun korn. Vist på "Næringsstoffer".
**AC:**
- [ ] N-responskurver pr. afgrøde og jordtype tilpasset forsøgsdata fra V11 (fx kvadratisk med plateau).
- [x] Optimal N-mængde ud fra prisforholdet kg N / kg afgrøde; vist sammen med normen og kvoten.
      *(normforankret model, kun korn; prisforholdet bag normen (6,0) er et skøn, kan rettes under Antagelser)*

### V14 Udvaskning og udledning pr. mark (M) – første del færdig 2026-12-05
**Bygget:** `udvaskning.py` (åben faktormodel), `antagelser.py` (alle antagelser ét sted, siden Viden → "Antagelser"),
migration 0028 (`mark_fakta.retention_pct` fra SGAV's retentionskort UMR 2027, vanding og efterafgrøde pr. mark).
Udledning til kysten = rodzoneudvaskning × (1 − retention), sammenholdt med markens udledningsgrænse (Markdata).
**AC:**
- [x] Estimat pr. mark ud fra afgrøde, efterafgrøde, jordtype, N-tilførsel og vinternedbør; metoden og kilderne dokumenteret.
      *(tallene er antagelser, ikke målte; vinternedbør bruges endnu ikke i markplanen)*
- [ ] Sammenlignet med SGAV's værktøj for mindst én mark; forskellen forklaret.

### Fase 4 – næringsstoffer i planen

### V15 N-, P- og K-budget pr. mark og kalkbehov (M) – N-delen påbegyndt 2026-12-05
**AC:**
- [x] Norm (V9), forfrugtsværdi, planlagt tilført (handels- og husdyrgødning med udnyttelse) og balance pr. mark; over normen
      markeres (side "Næringsstoffer", `/bedrift/kvaelstof`).
- [x] Fosfornorm (tabel 1, kolonne 19) og tilført P og K pr. mark, med seneste jordprøve (Rt, Pt, Kt, Mgt) ved siden af.
- [ ] ~~Økonomisk optimum (V13)~~ *(færdig, kolonne på siden)*, anbefalet P/K ud fra jordprøvetal og kalkbehov ud fra Rt og jordtype med kalkafgift.
      *(kræver vejledende tal med kilde; se spørgsmål i status-nat.md)*

### V16 Bedriftens kvælstofoverblik (M) – første del færdig 2026-12-05
**Bygget:** Siden Marker → "Markplan" (`/bedrift/markplan`, `markplan.py`): pr. mark afgrøde, vanding, efterafgrøde,
udbytte, DB med standardomkostninger, N-kvote og udledning mod grænsen; bedriftens sum mod udledningskvoten.
**AC:**
- [x] Beregnet udledning mod kvote (V10, V14), de marker der bidrager mest, og effekten af virkemidler (efterafgrøder, mindre N).

### V24 Vandingsbehov pr. mark gennem sæsonen (M) *(ønske fra PO 2026-12-05)* – færdig 2026-12-05 undtagen sammenligning
Side "Vanding" under Marker: en vandbalance pr. mark, dag for dag gennem sæsonen, der viser hvornår og hvor der skal vandes.
**Bygget:** Migration 0029 (`vanding`, adskilt pr. bedrift), `vanding.py`, `web/vanding_routes.py`, siden `/bedrift/vanding`.
Nedbør og Makkink-fordampning fra DMI's 10 km-gitter (markens celle, ingen nøgle), gemt i `vejr_doegn` som `g10_<N>_<E>`.
Forenklinger: ingen interception, fast roddybde, ingen kapillær opstigning. Tests: `tests/test_vanding.py`.
**AC:**
- [x] Daglig vandbalance pr. mark: nedbør (DMI, V5) − fordampning (potentiel fordampning fra DMI eller beregnet, fx
      Makkink, gange en afgrødekoefficient efter afgrøde og vækststadie) + udført vanding; metoden og kilderne dokumenteret.
      *(metoden i `vanding.py`'s docstring og på siden; tallene på /viden/antagelser)*
- [x] Rodzonens vandkapacitet ud fra jordtype (JB) og afgrødens roddybde, så underskuddet kan vises mod det, afgrøden
      tåler, før den lider (vandingsgrænse, fx halvdelen af den plantetilgængelige vand).
- [x] Oversigt over alle marker, der kan vandes: dagens underskud, dage til vandingsgrænsen med prognosen (V5), og
      forslag til rækkefølge ("vand mark 3 først, derefter 7").
- [x] Udført vanding kan registreres (dato, mm, mark) og tælles med i balancen og i markplanens vandingsomkostning.
- [x] Graf pr. mark over sæsonen: nedbør, fordampning, vanding og underskud.
- [ ] Sammenlignet med en kendt kilde (fx SEGES' Vandregnskab Online eller Markvand) for mindst én mark og sæson.
      *(mangler: kræver adgang til Markvand/Vandregnskab; PO bedes sammenligne én mark i sæson 2027)*

### V25 Antagelser bedriften selv kan rette (S) *(ønske fra PO 2026-12-05)* – færdig 2026-12-05
Tallene bag modellerne (udvaskning, økonomi, vanding) som en tabel, bedriften kan justere på `/viden/antagelser`.
**Bygget:** Migration 0030 (`antagelse`, adskilt pr. bedrift: kun afvigelser fra standarden gemmes), `antagelser.py`
(57 justérbare tal med enhed, grænser og standard; `antagelser.of(db)` giver bedriftens værdier), brugt i markplan,
udvaskning og vanding. Tests: `tests/test_antagelser.py`.
**AC:**
- [x] Hvert justérbart tal vises med standard, enhed, note og bedriftens værdi; rettede tal er markeret med dato og begrundelse.
- [x] Ret flere tal på én gang (komma som decimaltegn); tal uden for grænserne afvises uden at noget gemmes.
- [x] "Nulstil" sætter et tal tilbage til standarden; alle ændringer står i revisionsloggen.
- [x] Markplan, N-udledning og vandbalance regner med bedriftens egne værdier; hver bedrift har sine egne.
- [x] Faste tabeller (efterafgrødegrupper, afgrødekoefficienter, vandingssæson) vises, men kan ikke rettes.

### Fase 5 – økonomi

### V17 Afsætning, priser og omkostninger (M) – færdig 2026-12-05
**Bygget:** Migration 0025 (`lagerpost.pris_kr`, `aftager`, `salgspris`, begge adskilt pr. bedrift), `priser.py`, siden
"Salg og priser" (`/priser`, knap på Lager). Pris at planlægge med = nyeste kontrakt, ellers snit af det seneste års priser.
**AC:**
- [x] Afsætningskanaler: aftager, afgrøde, pris, kvalitetskrav, kontrakt/frit salg/tilbud; prishistorik.
      *(prisformel, fx "Matif minus 150 kr.", mangler)*
- [x] Lagerposter får pris (købets samlede pris; vægtet enhedspris `goedning.unit_price`).
- [x] Maskinomkostning pr. time og pr. ha (egne maskiner, spor og timer); indkøbsliste ud fra planen.
      *(migration 0031 `maskine.pris_kr_time`; ha/time = bredde × hastighed / 10 × markeffektivitet (antagelse 0,75);
      timer fra sporets køretid, ellers areal / kapacitet; indkøbsliste øverst på Lager. Kørsler uden redskab koster 0)*

### V18 Dækningsbidrag pr. mark og plan (M) – første del færdig 2026-12-05
**Bygget:** `daekningsbidrag.py`, siden Marker → "Dækningsbidrag". Forventet udbytte (V12) × pris at planlægge med (V17)
− planlagte og udførte kørslers input × lagerets vægtede købspris; interval fra udbyttets interval.
**AC:**
- [x] DB = udbytte × pris − udsæd, gødning, kalk og midler; med interval og forklaring (omkostninger pr. vare).
- [x] Tilskud (V8) og maskiner (V17) i DB. *(tilskud: bedriftens opfyldte ordninger lægges til DB i alt, ikke pr. mark;
      maskiner pr. kørsel med redskab)*
- [x] Mangler en pris, markeres det ("mangler: pris for afgrøden", "købspris for X"), og DB vises kun med alle tal.
- [x] Offentligt gennemsnit som reservepris, med kilde: Danmarks Statistik LPRIS11 (konventionel og økologisk, snit af de
      seneste 12 måneder; migration 0026 `statistik_pris`, fælles), markeret "offentlig". Hentes på "Salg og priser" eller
      med `markregister hent-priser`. *(DB bruger konventionel; valg af økologisk pr. bedrift mangler)*

### Fase 6 – scenarier og optimering

### V19 Scenarier (L) – første del færdig 2026-12-05
**Bygget:** Migration 0027 (`scenarie`, `scenarie_mark`: afgrøde pr. mark, adskilt pr. bedrift), `scenarier.py`, siden
Marker → "Scenarier". Et scenarie starter som kopi af planens hovedafgrøder og ændres frit; planen røres aldrig.
**AC:**
- [x] En plan kan kopieres til et scenarie; scenarier sammenlignes side om side med planen: forventet indtægt (V12 × V17/V18),
      N-kvote efter normerne (V9), sædskiftepoint og alvorlige fund (V20), areal pr. afgrøde.
- [ ] DB med omkostninger, tilskud, udledning mod kvote (V14), arbejdstimer, kalk og CO₂, konventionel mod økologisk.
      *(DB med standardomkostninger, vanding, efterafgrøde og udledning mod kvote er med fra 2026-12-05;
      et scenarie kan overføres til planen. Opfyldte arealtilskud (konventionel) og DB med tilskud fra 2026-12-05.
      Arbejdstimer, kalk og CO₂ mangler)*

### V20 Sædskifteregler (M) – første del færdig 2026-12-05
**Bygget:** `saedskifte.py` (regeltabel med pause, årsag og alvor), siden Marker → "Sædskifte". Følgen = Markdata-historikken
med planens afgrøder ovenpå; point 100 − 30 pr. alvorlig − 10 pr. advarsel + 5 for godt forfrugtsskifte til korn.
**AC:**
- [x] Tjek og score: pauser (korsblomstrede 4, ærter 5, bælgsæd 4, kartofler 4, roer 4, havre 4 år), hvede efter korn,
      4+ år korn og 3+ vinterafgrøder i træk (ukrudt uden sprøjtning).
- [ ] Vist i planen og scenarier. *(egen side nu; i planen ved lejlighed, scenarier med V19)*
- [ ] Pauserne efterset mod en skriftlig kilde (SEGES/Landbrugsinfo). *(spørgsmål i status-nat.md)*
- [ ] GLM7 (sædskiftekravet i konditionaliteten) tjekkes. *(kræver reglerne for 2027)*

### V21 Optimering (L) – første del færdig 2026-12-05
**Bygget:** `optimering.py`, siden Scenarier → "Foreslå afgrøder" (`/bedrift/optimering`). Eksakt "multiple-choice knapsack"
(dynamisk programmering over hele kg N med Pareto-beskæring, ingen ekstern solver); kandidater: korn, raps, ærter,
hestebønner og brak med udbytte og pris; alvorlige sædskiftebrud udelukkes.
**AC:**
- [x] Forslag til afgrøde pr. mark, der maksimerer DB under et loft for N-udledning til kysten (standard: bedriftens
      UMR-kvote, ellers planens egen udledning) og sædskiftereglerne; kandidaterne er også med/uden vanding (marker der
      kan vandes) og efterafgrøde. *(DB med omkostninger, tilskudskrav og arbejdstid mangler: V8, maskiner)*
- [x] Afvejningen vises ("+X kr. for +Y kg N" mod planen); forslaget gemmes som scenarie, aldrig i planen.

### Fase 7 – konsulent-laget

### V22 Forklaringer, årshjul og frister (M) – årshjulet færdigt 2026-12-05
**Bygget:** `aarshjul.py`, siden Marker → "Årshjul": planåret august–juli, måned for måned med frister (kilde-link, "ikke
bekræftet" når datoen er sidste års) og planlagte/udførte kørsler pr. slags.
**AC:**
- [x] Årshjul med frister: GKEA (nedskrivning 31.1., rettelser 31.3., indberetning 10.9.) og fællesskema (22.4. i 2026).
- [ ] Frister for UMR-kvote og udledning fra 2027 og kalkafgift. *(reglerne/datoerne er ikke offentliggjort; status-nat.md)*
- [ ] Hvert nøgletal har en "hvorfor"-forklaring med kilde. *(udbytte, DB, sædskifte og kvælstof har det; resten mangler)*

### V23 Assistent (L, senere)
**AC:**
- [ ] Svarer på spørgsmål ud fra bedriftens egne data, planen og vidensbasen, med kilder; foreslår scenarier, men ændrer intet selv.

---

## M11 – GUI-oprydning *(ønsker fra PO 2026-12-04, tages ved lejlighed)*

### U1 Én lagerside med popup-formularer; maskiner i samme stil (M) – færdig 2026-12-05
**Løsning:** Gødning, Såsæd og Andre midler samles på én side "Lager" (menuen får ét punkt i stedet for tre), med en sektion
eller fane pr. slags. Hver række har knappen "Tilføj til lager", der åbner registreringen som en popup-formular med varen
valgt. "Registrér på lager" er ikke længere en fast formular på siden. Øverst er der knapper til nye typer ("Ny gødningstype",
"Ny såsæd", "Nyt middel"), som også åbner popup-formularer. Maskiner får samme opbygning: liste med "Ret" som popup og
"Ny maskine" som knap øverst. Popups laves uden inline-scripts (CSP) og virker på mobil.
**AC:**
- [x] `/lager` viser gødning, såsæd og andre midler med beholdning; de gamle adresser (`/goedning`, `/saasaed`, `/midler`)
      sender videre til den rigtige sektion; planens links peger på `/lager`.
- [x] "Tilføj til lager" på en række åbner formularen med varen valgt; en fejl vises i popup'en (siden kommer tilbage med
      samme popup åben og fejlen i den).
- [x] "Ny …"-knapperne åbner formularen for typen (standardtyper for gødning virker som før).
- [x] Maskiner: "Ny maskine" og "Ret" som popup; listen ser ud som lagerlisten.
- [ ] Screenshots på mobil og pc.

### U2 Forsiden går direkte til Marker (S) – færdig 2026-12-05
**AC:**
- [x] `/` sender en indlogget bruger videre til `/bedrift` (Marker); `index.html` med menufliserne fjernes.
- [x] Login lander på Marker; "Markregister" i topbjælken går til Marker.

### U3 Kort-fanen fjernes (S) – færdig 2026-12-05
**Løsning:** Kort overlapper med Marker. Det, kun Kort kan – tegne en ny mark, rette en grænse, dele og flette – er nu
undersiden "Tegn og ret marker" (`/bedrift/tegn`) under Marker, med en knap på Marker-siden.
**AC:**
- [x] "Ny mark" (tegn) og "Ret grænse" findes under Marker og er testet som før (kortets tests kører mod den nye adresse).
- [x] Menuen har ikke "Kort"; `/kort` sender videre til Marker; links fra markliste og markside er opdateret.

### U4 Log-fanen fjernes; Drift får en driftslog (M) – færdig 2026-12-05
**Løsning:** Log overlapper med Drift. Drift får en sektion "Driftslog": udført arbejde i sæsonen, nyeste først (dato, arbejde,
hvor, areal, maskine, GPS-spor), med filter på mark og arbejde og et link til at rette/annullere (som i Plan).
Den gamle registreringsformular (`/log/ny`) erstattes af Plan (registrér som udført) og Drift.
**AC:**
- [x] Drift viser driftsloggen for sæsonen med filtre (mark, arbejde); "Vis spor"/"Vis / ret" åbner kørslen i Plan (`?vis=`).
- [x] Menuen har ikke "Log"; `/log` sender videre til Drift; `/log/ny` sender videre til Plan.
- [x] Data registreret med den gamle formular vises stadig i driftsloggen (samme kørselstabel).

### U5 Markår-vælgeren i menuen (S) – færdig 2026-12-05
**Løsning:** Markåret vælges ét sted, i topbjælken (og i mobilmenuen), og huskes for brugeren (cookie). Siderne bruger det
valgte år, når adressen ikke angiver et (`?aar=` / `?saeson=` virker stadig til links og bogmærker); vælgerne på de enkelte
sider fjernes.
**AC:**
- [x] Et skift i menuen gælder Marker, Plan, Drift, Lager og Tegn og ret, også efter genindlæsning (cookie, ét år).
- [x] Ingen side har sin egen markår-vælger (9 fjernet); et år i adressen vinder over det valgte.

### U6 Søgbare lister (M) – færdig
*Aftalt med PO 2026-12-06.*
**Løsning:** Lange valglister bliver til et felt, man kan skrive i. Ét fælles script (`soegeliste.js`), ingen nye biblioteker
og ingen ændring af databasen. Det gælder alle valg af afgrøde (Plan, Sæsonplan, Marker, Lager, Priser, Udbytte, Scenarier)
og alle valg af såsæd, gødning og midler.
**Ikke med:** gæt på stavefejl, en færdig liste over alle sorter på markedet, korte lister som enhed og status.
**AC:**
- [x] En del af navnet, sorten eller koden finder varen ("byg" viser al byg, et kodenummer finder den ene afgrøde);
      store/små bogstaver og ordenes rækkefølge er ligegyldig ("byg vinter").
- [x] Dem, der allerede er i brug på bedriften, står øverst.
- [x] Man kan vælge med finger, mus eller piletaster og Enter.
- [x] Kun værdier fra listen kan vælges; anden tekst beholder det gamle valg.
- [x] Intet fund viser "Ingen fundet"; ved såning også knappen "Ny såsæd" (lavet med U7).
- [x] Uden scriptet virker den almindelige valgliste som før.
- [x] Browsertest på mobil og pc, med screenshots.

### U7 Såning ud fra såsæd (L) – færdig
*Aftalt med PO 2026-12-06.*
**Løsning:** Ved såning vælges såsæden; afgrøde, sort og fælleslistekode følger med. Hele fælleslisten forsvinder fra såningen.
**AC:**
- [x] Såsæd er påkrævet ved såning; afgrøde, sort og kode kommer fra den. (Siden S2 afviser
      serveren også en ny planlagt såning uden såsæd.)
- [x] Koden er påkrævet, når en såsæd oprettes.
- [x] En såsæd, der mangler, kan oprettes fra såformularen og behøver ikke være på lager.
- [x] En såsæd kan have flere koder, hvoraf én er standard; de andre kan vælges ved såning.
- [x] En såsæd kan markeres som efterafgrøde/udlæg; så overskriver såningen ikke hovedafgrøden.
- [x] I Plan og Sæsonplan står egen såsæd øverst og hele listen nedenunder.

### S1–S3 Sæsonens arbejde: maskiner, skabeloner og svømmebaner – færdig
*Aftalt med PO 2026-12-07. Bygges færdig uden stop for plan og tests. Tal mærket "antaget" er skøn, som kan rettes i appen.*
**Mål:** Arbejdet på en mark vælges fra en skabelon i stedet for at blive tastet kørsel for kørsel, og hele årets arbejde ses
på én side, både pr. mark og pr. maskine.
**Ikke med:** udbytte og økonomi ud fra metode ("leg med en mark"), maskinstation, automatisk flytning af arbejde efter vejr
eller ledig tid, AI.

#### S1 Standardmaskiner (S)
**Løsning:** Siden Maskiner får "Tilføj standardmaskiner". Man sætter hak ved dem, man har; de bliver bedriftens egne og kan rettes.
Listen: såmaskine 3 m, strigle 12 m, 4-furet vendeplov (antaget 1,4 m), tallerkengødningsspreder (blå med tragt; PO finder
modellen, 15 m er antaget), vandingsmaskine, mejetærsker Dronningborg 1250 med 3 m skærebord. Desuden såbedsharve og sprøjte,
som skabelonerne bruger, uden hak på forhånd. Hastigheder er antagelser; timeprisen står tom.
**AC:**
- [x] Givet ingen maskiner, når to vælges fra listen, så oprettes netop de to med bredde og hastighed, og de kan rettes.
- [x] En standardmaskine, bedriften allerede har, kan ikke tilføjes to gange.
- [x] "Vandingsmaskine" er en ny slags maskine.

#### S2 Skabeloner for en afgrøde (L)
**Løsning:** En skabelon har navn, afgrøde, dyrkningsform (økologisk/konventionel) og en række trin. Et trin har arbejde, periode
(fra/til dag og måned, evt. efteråret før), maskine, og evt. vare og dosis. Samme arbejde kan stå flere gange (sprøjtet 3 gange).
Standardskabeloner følger med for vårbyg, vinterhvede, hestebønner og majs, hver som økologisk og konventionel (antaget).
Perioderne er skøn uden kilde og mærkes sådan.
**AC:**
- [x] En skabelon kan oprettes, rettes, kopieres og slettes; en standardskabelon rettes ved at kopiere den.
- [x] Givet marker med majs, når en skabelon vælges for dem, så vises trinene med dato, maskine, vare og dosis, før noget gemmes.
      Trin kan rettes og slås fra.
- [x] Når der gemmes, bliver hvert valgt trin en planlagt kørsel pr. mark, som kan rettes og slettes som andre.
- [x] Såning, gødning og sprøjtning kræver vare og dosis; mangler de, kan trinnet ikke gemmes, før de er udfyldt eller trinnet er slået fra.
- [x] Har marken allerede samme arbejde i perioden, eller er perioden overstået, advares der, og trinnet er slået fra.
- [x] Opstår der en fejl, gemmes intet. Udført arbejde røres aldrig.
- [x] At rette eller slette en skabelon ændrer ikke kørsler, der allerede er planlagt.
- [x] Økologiske standardskabeloner har ingen sprøjtning.
- [x] Vanding i en skabelon bliver en ny slags planlagt arbejde. Vandregnskabet tæller fortsat kun de vandinger, der er
      registreret på vandingssiden.

#### S3 Svømmebaner på årshjulet (M)
**Løsning:** Årshjulet får sæsonens tid ud ad x-aksen (august til og med oktober året efter, så majshøsten er med) og baner nedad.
Man skifter mellem Marker og Maskiner. Fristerne, der står på siden i dag, bliver stående.
**AC:**
- [x] Marker: én bane pr. mark med afgrøde og efterafgrøde som bånd og hver kørsel som et mærke med sin periode.
- [x] Maskiner: én bane pr. maskine med de marker, den skal på, og timer i alt, når bredde og hastighed er kendt.
      Arbejde uden maskine står i sin egen bane.
- [x] En kørsel uden periode vises på sin dato. Planlagt og udført kan skelnes uden farver.
- [x] Et mærke viser mark, arbejde, dato og maskine ved tryk, fokus og mus, og åbner kørslen i Plan.
- [x] På mobil ruller banerne vandret inde i kortet; navnene bliver stående.
- [x] Uden marker eller planlagt arbejde står der, hvad man skal gøre.

**Data:** nye tabeller for skabeloner og trin, adskilt pr. bedrift som resten; en kørsel får en valgfri slutdato for sin periode.
Alt er med i den almindelige backup. **Opsætning:** ingen nye nøgler, porte eller biblioteker. **Offline:** kræver net, som Plan.
**Kontrol:** automatiske tests for hvert punkt, browsertjek og screenshots på mobil og pc.

### U8 Enklere menu (M) – færdig
*Aftalt med PO 2026-12-06.*
**Løsning:** Siderne samles i grupper, og siderne i en gruppe bliver faner. Ingen side fjernes.
**AC:**
- [x] I dag (som nu).
- [x] Marker: kort og markliste, markdata, jordprøver, terræn, tegn og ret, markår.
- [x] Plan: kort, sæsonplan, skabeloner, sædskifte, kvælstof, behov, årshjul, markplan og udskrift.
- [x] Drift: kør, notater, vejr, vanding.
- [x] Lager: såsæd, gødning, midler, maskiner.
- [x] Økonomi: sæsonopgørelse, udbytte, dækningsbidrag, scenarier, priser, tilskud, fællesskema.
- [x] Brugerens navn: brugere, viden og antagelser, log ud.

### D9 Kamera til notater (M) – færdig 2026-12-08
*Aftalt med PO 2026-12-08: "Primært Android, ja lav kamera delen." Uden AI og uden udgifter.*
**Mål:** I marken skal et billede være taget og gemt med ét tryk, også uden net. Appen kan kun nås på gårdens wifi, så det er det normale.
**Løsning:** Et kameraikon i toppen på mobilen (og "Tag billede" på I dag og Notater) åbner telefonens eget kamera. Billedet gemmes
med det samme på telefonen. Bagefter kan man vælge et mærke, skrive tekst og tage flere billeder, eller bare lade være.
Notatet sendes selv, når der er net og appen er åben.
**Ikke med:** genkendelse af planter og sygdomme (næste skridt), video, at tegne på billeder, at sende mens appen er lukket.
**AC:**
- [x] Givet en side på mobilen, når kameraikonet trykkes og billedet er taget, så er det gemt på telefonen, og man kan skrive til det.
- [x] Givet et gemt billede, når man ikke skriver noget, så sendes det alligevel (senest 10 minutter efter, næste gang appen er åben).
- [x] Et notat kan have op til fem billeder. Det sjette afvises med en besked.
- [x] Mark og område findes ud fra positionen, og datoen er dagen, billedet blev taget, også når det sendes senere.
- [x] Et mærke (ukrudt, sygdom, skadedyr, vand, andet) kan vælges og vises i listen.
- [x] Uden net: kamerasiden åbner, billedet venter på telefonen og sendes, når nettet er tilbage.
- [x] Sendes det samme notat to gange (nettet faldt ud undervejs), bliver det til ét notat.
- [x] Teksten og mærket kan rettes bagefter på siden Notater, også fra pc'en.
- [x] Gamle notater beholder deres foto.
**Fejl:** ingen eller upræcis position (over 100 m): notatet gemmes uden mark. Logget ud: billederne bliver på telefonen og sendes efter
login af samme bruger på samme bedrift. Telefonen er fuld, eller filen er ikke et billede: en tydelig besked.
**Data:** billeder skaleres på telefonen til højst 2000 px og gemmes i databasen i en ny tabel, `notat_foto` (adskilt pr. bedrift), uden
GPS i filen. De er med i den almindelige backup. På telefonen slettes de, når serveren har dem. **Opsætning:** ingen nye nøgler, porte eller biblioteker.
**Kontrol:** automatiske tests, også i en rigtig browser uden net, og screenshots på mobil og pc.

## D10: Hvilken plante er det? (Pl@ntNet)

**Brief – godkendt af PO 2026-12-09 ("kør på med plante genkendelse"); standardvalg foreslået af Claude:**

- **Mål:** Kend ukrudt og andre planter fra et notats fotos, gratis, uden at skulle slå op selv.
- **Adfærd:**
  - Givet et notat med fotos og nøglen sat, når man trykker "Hvilken plante?", så sendes op til 5 af notatets fotos
    til Pl@ntNet (nedskaleret JPEG uden EXIF: ingen GPS, intet navn, ingen tekst), og de 3 bedste bud vises under
    notatet med dansk navn (hvis Pl@ntNet har et), latinsk navn og sikkerhed i procent.
  - Givet et notat, der allerede har bud, så vises de uden nyt opslag; "Spørg igen" henter nye og erstatter dem.
  - Givet ingen nøgle, så vises knappen ikke.
  - Givet at Pl@ntNet ikke kender nogen art på billederne, så står der det, og intet gemmes.
  - Givet at dagens 500 opslag er brugt, eller at Pl@ntNet ikke svarer (fejl eller 30 s), så står der det, og intet gemmes.
- **Uden for:** sygdomme, automatisk opslag på hvert foto, Claude/betalt AI, opslag uden net (knappen kræver net).
- **Data:** tabellen `notat_artsbud` (notat, nr, latinsk navn, dansk navn, sikkerhed, hentet). Slettes med notatet.
  Med i den almindelige backup.
- **Opsætning:** `MARKREGISTER_PLANTNET_API_KEY` i `.env` (lagt af PO). Nøglen når aldrig browseren eller loggen.
- **Grænseflade:** knap pr. notat på Notater; `POST /notater/{id}/plante`. Pl@ntNet `v2/identify/all`, `lang=da`,
  organ "auto".
- **Verifikation:** tests med en falsk Pl@ntNet (svar, intet fundet, kvote brugt, nede, ingen nøgle, EXIF-frit),
  skærmbillede mobil og desktop, ét rigtigt opslag efter deploy.
- [x] Bygget 2026-12-09 (migration 0041): `adapters/plantnet.py`, `notater.ask_plant`, knap på Notater.

## P10: Planlægningen som én proces

**Brief – PO's svar 2026-12-09 på udkastet (`docs/udkast-planlaegning.md`), opdateret efter anden runde; godkendt af PO 2026-12-09:**

- **Mål:** Én samlet planlægning i fem trin (marker, markfakta, afgrøder og kvælstof, markplan pr. mark, behov og
  udskrift), hvor man ser konsekvensen af hvert valg med det samme og kan gå tilbage og rette. Bedriften er økologisk.
- **Adfærd:**
  - Givet Plan, så vises én side med de fem trin og for hvert trin "klar" eller hvad der mangler.
  - Givet en rettelse i et tidligere trin, så markeres senere trin "skal tjekkes igen"; intet slettes.
  - Givet planlægningsbordet, når man skifter afgrøde, efterafgrøde, vanding eller kg N på en mark, så regnes udbytte,
    DB, kvælstof mod kvoten, timer pr. måned og sædskiftepoint om med det samme, som + og − mod den gemte plan.
  - Givet to marker, når man vælger "Byt med …", så bytter de afgrøde, og konsekvensen vises før man gemmer.
  - Givet "Foreslå plan", så vises beregnerens forslag som enkelte ændringer, man kan tage eller lade være.
  - Givet en mark med en flerårig afgrøde (afgrødens felt "flerårig": pil, kløvergræs, kommen …), så er marken
    låst for optimering som standard; låsen kan slås fra og til pr. mark. En låst mark foreslår beregneren aldrig
    at ændre; man kan stadig selv rette den.
  - Givet et klik på en mark, så vises afgrødens kvælstofkurve (ikke lineær) med norm, økonomisk optimum og valgt
    mængde; en skyder ændrer kg N/ha.
  - Kvælstofkurven er som standard en **kvadratisk kurve med plateau** (stiger som en parabel og er flad efter toppen,
    så den ikke giver for høje optimum, som en ren parabel kendes for). Pr. afgrøde kan man i Indstillinger →
    Kvælstofkurver taste målepunkter (kg N, udbytte), vælge model (kvadratisk med plateau, Mitscherlich eller
    parabel), se den tilpassede kurve med punkterne, R² og det økonomiske optimum, og gemme den som afgrødens kurve.
    Uden punkter bruges de antagne kurver.
  - Givet planlægningsbordet, så vises timer og udgifter hver for sig: timer i alt (og pr. måned), diesel (liter og
    kr), maskinstation (kr) og egne maskiners øvrige omkostning (kr).
  - Givet en gemt afgrødeplan, når man laver markplanen, så får hver mark kørsler fra afgrødens skabelon med den
    valgte kvælstofmængde; vanding kun på marker, der kan vandes.
  - Hver skabelon har en afgrøde og en eller flere dyrkningsformer (økologisk, konventionel, regenerativ). Bedriften
    har sine dyrkningsformer som indstilling (her: økologisk), og kun passende skabeloner vises. Har en afgrøde flere
    passende skabeloner, vælger man én pr. mark; den første er standard.
  - Givet jordbearbejdning i planen, så står den som sit eget arbejde: pløjning, harvning, stubbearbejdning, fræsning
    osv., ikke som "jordbearbejdning".
  - Intet låses: planen kan altid ændres. En kørsel, der er udført, kan som i dag kun rettes med en ny version.
- **Afgrøder (økologisk, almindelige og lidt skæve):** vinterhvede, vårhvede, vinterrug, vårrug, vinterbyg, vårbyg,
  havre, triticale, vinterspelt, vårspelt, hestebønner, ærter, lupin, linser, vinterraps, oliehør, solsikke, hamp,
  boghvede, quinoa, kommen, majs (helsæd), kløvergræs (slæt), brak (slåning, én gang om året, august eller forår)
  og pil (flerårig, låst som standard).
  Hver får en antaget kvælstofkurve, en antaget salgspris og en skabelon for økologisk og en for konventionel, og
  et par får en regenerativ (fx vinterhvede med kløverudlæg og direkte såning). Antagne tal er markeret og kan rettes.
- **Maskiner:** effektiv kapacitet i ha/time, diesel i liter pr. time og evt. "maskinstation" med pris pr. ha, pr.
  maskine; Claude foreslår tal for de nuværende maskiner, PO retter. Dieselprisen er en antagelse.
- **Uden for:** kartofler, roer, grønsager; rigtige forsøgsdata; planer over flere år; låsning af planen.
- **Fejl og kanter:** afgrøde uden pris eller kurve vises som "mangler" i trin 3 og tæller ikke med i DB; en mark uden
  jordtype bruger middelmarken; beregneren uden løsning (fx kvoten for lav) siger det og ændrer intet.
- **Data:** nye felter: maskinens ha/time, liter diesel pr. time og maskinstationspris, afgrødens "flerårig", markens
  lås for optimering, skabelonens dyrkningsformer, bedriftens dyrkningsformer, jordbearbejdningens art, og
  kvælstofkurver med deres målepunkter. Antagelser i den
  eksisterende antagelsestabel. Alt i den almindelige backup.
- **Opsætning:** ingen nye nøgler, porte eller biblioteker.
- **Verifikation:** tests pr. adfærd ovenfor, browsertest af bordet (byt, skyder), skærmbilleder mobil og desktop.

Opgaver (i fem dele; hver del med tests først, backup før migration, så deploy):

- [x] Del 1, data (migration 0042):
  - 25 afgrødeprofiler med antagne kurver og priser;
  - bedriftens dyrkningsformer;
  - markens lås for optimering (flerårige låst som standard);
  - maskinens ha/time, diesel og maskinstation;
  - dieselprisen som antagelse;
  - "antaget" vist på Markplan.
- [x] Del 2, kvælstofkurver (migration 0043): tilpas kvadratisk-plateau, Mitscherlich eller parabel til punkter, R², optimum, gem som afgrødens kurve, planen bruger den.
- [x] Del 3, skabeloner (migration 0044):
  - en økologisk og en konventionel for alle 25 afgrøder, og to regenerative;
  - jordbearbejdningens art;
  - brak med ét slæt;
  - skabeloner valgt efter bedriftens former;
  - vanding kun på marker, der kan vandes (`kun_vandbare`).
- [x] Del 4, planlægningsbordet (migration 0045, `/plan/bord`): + og − mod den gemte plan, byt afgrøder, "Foreslå plan" som enkelte ændringer, kvælstofpanel med skyder, timer og udgifter hver for sig.
- [x] Del 5 (migration 0046, `/plan/trin`): Plan-siden "Plan {år}" med de fem trin (klar, mangler, godkendt, skal tjekkes igen); markplan pr. mark fra skabelonerne med valgt kg N.
- [x] Færre faner i Plan (PO 2026-12-10): Oversigt, Kort, Planlægningsbord, Sæsonplan, Skabeloner, Behov; resten nås fra trinene.
- [x] Menuen ryddet (PO 2026-12-11): Plan med fem faner, Scenarier ud af Økonomi, vanding og lås på bordet.
- [x] Beregneren højst 34 % af arealet pr. afgrøde (antagelse `MAX_CROP_SHARE_PCT`, PO 2026-12-10).
- [ ] Skærmbilleder mobil og desktop, deploy. **(you)** gennemse antagne tal og skabelonernes perioder.

### P11: kort i siden og tabeller, der gemmes på stedet (PO 2026-12-12)

Brief fra PO, 12/12: "sørg for at alle tabeller kan opdateres uden at siden scroller op", "kort siden skal ikke være en
separat side", "på pc split left right … på mobile i toppen", nøgletal "ud til siden og være låst", "behov skal over i
drift, lager skal også over under drift", "den menu man er i, være tydeligt markeret".

- [x] Formularer i sidens indhold sendes i baggrunden (`opdater.js`); rulning, åbne felter og kortvalg bliver.
- [x] Kortet er et panel, der kan foldes, på sider med en række pr. mark (`menu.KORTPANEL`, `kortpanel.js`); valg på kort og i tabel er det samme valg.
- [x] Planlægningsbordet hedder Sæsonplan; nøgletallene står i siden og bliver stående; marktabellen ruller i sin egen boks.
- [x] Kort og den gamle Sæsonplan er samlet i Markplan (`/plan`); `/plan/saeson` sender videre.
- [x] Behov, Lager og Maskiner ligger under Drift; aktiv gruppe og fane er tydeligt markeret, og mobilen viser gruppens navn.
- [x] Prøvet af PO i UI-sessionerne; videreført i P12.

### P12: markgrænser og dyrkningsområder, ny menu, Afgrødeplan pr. område, hydranter (PO 2026-12-13)

UI-session (ændringer direkte i den rigtige UI, godkendt af PO 13/12: "ui er godkendt for nu").

- [x] Menuen har fem grupper: Kør, Sæsonplan, Data, Ressourcer, Rapporter. Sæsonplans faner står i den rækkefølge,
  planen laves: Markår, Markgrænser, Dyrkningsområder, Afgrødeplan, Driftsplan, Skabeloner. Oversigt-siden er væk.
- [x] Markgrænse (fysisk mark) over dyrkningsområde (sæsonens stykke med indberetningsnr.), migrationerne 0047–0049;
  en markgrænse er ét stykke; `rens-markgraenser` rydder sømme.
- [x] Fælles tegneværktøj (`tegn.js`): ret, del og saml markgrænser og områder; beskeder som toasts (`mrBesked`); signatur på kortene (`mrSignatur`).
- [x] Afgrødeplan regner pr. dyrkningsområde (migration 0051): afgrøde (egen såsæd udfylder afgrøde og sort), sort,
  vanding, efterafgrøde, kg N i rækken og lås pr. område; "kan vandes" og mm pr. markgrænse. Scenarier, beregneren og
  skabelonerne følger med. Ingen "Byt afgrøder" og ingen "Regn igen": siden regner ved hver ændring; "Gem i planen" gemmer.
  "Areal pr. afgrøde" står foldet ind under nøgletallene.
- [x] Driftsplan viser afgrøden som tekst; opdeling sker på Dyrkningsområder; kørsler laves fra skabelonerne pr. område.
- [x] Hydranter under Data (migration 0050): navn, note og placering (tryk på kortet eller "Her"); lag på Kort og liste.

## P13: blandinger, afgrødeliste og efterafgrøder efter høst (PO 2026-12-13)

**Mål:** at kunne planlægge samdyrkning og efterafgrødeblandinger af såsæden på lageret, og at se, om en efterafgrøde
kan nå at blive sået efter høst og stå, til den må destrueres. Svar fra PO 13/12: "Det lyder fint alt sammen … Kør".

**Adfærd**
- Givet såsæd på lageret, når jeg laver en blanding under Ressourcer → Blandinger med navn, type (efterafgrøde eller
  samdyrkning), frø pr. m² og hver komponents andel i % af frøene, så regner appen kg/ha pr. komponent (ud fra TKV og
  spireevne), vægtprocent, i alt kg/ha og pris pr. ha (lagerets købspriser).
- Givet en komponent uden TKV, så vises en advarsel, og blandingens vægt regnes ikke ud.
- Givet andele, der ikke giver 100 %, færre end to komponenter, en komponent der ikke er såsæd, intet navn eller frø pr.
  m² uden for 1–5000, så afvises blandingen med en besked, og det indtastede bliver stående.
- Givet komponenternes afgrøder, så foreslås fællesskemakoden til en samdyrkning (fx korn og bælgsæd under/over 50 %
  bælgsæd i vægt: 7/18; vårsåede kornarter: 4; bælgsæd: 54; oliearter: 182); den kan ændres. En efterafgrødeblanding
  har ingen afgrødekode.
- En blanding er en såsæd (type "froe") med komponenter, så den kan sås, har lager og står i Behov som én vare. Dens
  TKV er det, der giver kg/ha ud fra frø pr. m²: summen af andel × TKV / spireevne.
- Afgrødeplan: afgrødelisten har grupperne "Egen såsæd", "Blandinger" og "Afgrøder"; en blanding udfylder afgrøde
  (koden) og sort (navnet). Efterafgrødelisten har efterafgrødeblandingerne øverst.
- Afgrødeplan advarer pr. område, når hovedafgrødens høst (skabelonens høstvindue, sidste dag) ligger efter
  efterafgrødens sidste sådato, og når næste års afgrøde på markgrænsen sås før efterafgrøden må destrueres.

**Ændret i forhold til PO's svar (til godkendelse):** De pligtige efterafgrødekrav og GKEA ophører med UMR fra 2027
(Landbrugsstyrelsens vejledning for 2026/27, kapitel 1 og afsnit 4.1). Efterafgrøder bliver et virkemiddel mod
udledningskvoten, ikke et lovkrav, og de endelige 2027-regler for dem er ikke fundet. Derfor **advarer** tjekket i stedet
for at afvise, og antal ha pligtige efterafgrøder regnes ikke ud. Datoerne er 2026/27-reglerne (1/8, 20/8, 20/10) som
reference, med kilde, indtil 2027-reglerne er endelige.

**Uden for opgaven:** bestilling og indkøb; lageradvarsel ved for lidt såsæd; kvælstofeffekt af efterafgrøden ud over
den nuværende faktor; indberetning til Landbrugsstyrelsen; Behov opdelt pr. komponent.

**Data:** en blanding er en `input` (type froe, `froe_pr_m2`) med rækker i `blanding_del` (komponent, andel %); i den
samme database og backup som resten. Migration 0052.

**Bekræftelse:** tests for beregning, validering, kodeforslag, siden og Afgrødeplans liste og advarsler; skærmbilleder.

- [x] Blandinger: model, beregning, side under Ressourcer.
- [x] Afgrødeplan: blandinger i listerne.
- [x] Efterafgrøder: sidste sådato og destruktion mod høst og næste afgrøde, advarsel pr. område.
- [ ] Godkend beslutningerne i `docs/status-p13.md` (advarsel frem for afvisning, datoer). **(you)**

## P14: blandinger som proxy på lageret, efterafgrødekoefficienter og automatisk plan (PO 2026-12-13)

PO: "blandingerne skal være proxier på lageret, der er ikke noget der er blandet før det skal bruges. Er der styr på
koefficienterne for efterafgrøder, så vi kan køre automatisk planlægning af afgrøder og efterafgrøder? Prøv at byg det."
Bygget efter "kør videre"; standardvalg nedenfor står til godkendelse i `docs/status-p14.md`.

**Mål.** En blanding har intet lager: den blandes, når den skal bruges. Beregneren på Afgrødeplan vælger både afgrøde
og efterafgrøde pr. dyrkningsområde ud fra forskningsbaserede effekter, sådato mod høst og næste års afgrøde.

**Adfærd.**
- Givet en blanding, når en såning bruger den, så trækkes komponenterne fra lageret efter vægtandel; blandingen selv
  har ingen beholdning, og et køb eller en optælling på den afvises.
- Givet komponenternes lager, når man ser Blandinger, så står hvor mange kg der kan blandes af lageret.
- Givet købspriser på komponenterne, så er blandingens kg-pris den vægtede pris.
- Givet en blanding hvor en komponent mangler TKV, så afvises den (vægtandelen kan ikke regnes).
- Givet en efterafgrøde, så trækker den en effekt i kg N/ha fra udvaskningen efter jordtype (virkemiddelkataloget
  2020: sand 32, ler 12 kg N/ha ved under 80 kg N/ha i husdyrgødning), i stedet for faktoren 0,65.
- Givet at høsten kan slutte efter sidste sådato, så regnes effekten × 0,45; kan den ikke nås, er der ingen effekt.
- Givet at næste års afgrøde på markgrænsen er en vinterafgrøde sået før 20/10, så regnes effekten × 0,5
  (mellemafgrøde).
- Givet bedriftens egne efterafgrøder og blandinger (ellers standardlisten), når beregneren foreslår en plan, så
  vælger den for hvert område afgrøde og efterafgrøde (navn), og forslaget sættes ind i kladden med navnet.
- Givet en efterafgrøde af egen såsæd med pris og frø pr. m², så er dens pris frø + såning (300 kr/ha), ellers 600 kr/ha.

**Uden for.** Bælgplanters N-eftervirkning, husdyrgødning pr. mark, sen såning til 7/9 med kvotereduktion,
2027-reglernes foreløbige procenter, bestilling af frø.

**Data.** Migration 0053: `blanding_del.vaegt_pct` (sat når blandingen gemmes). Nye antagelser:
`CATCH_CROP_EFFECT.sand/ler`, `CATCH_CROP_LATE_FACTOR`, `CATCH_CROP_EARLY_DESTROY_FACTOR`, `CATCH_CROP_SOW_KR_HA`;
`CATCH_CROP_FACTOR` udgår (en gemt ændring af den ignoreres).

**Verifikation.** Tests for lager, pris, effekt, timing, optimering og forslag; hele pakken; skærmbilleder.

- [x] Blandinger som proxy: lager, pris, køb afvist, kan blandes.
- [x] Efterafgrødeeffekt i kg N/ha med timing og mellemafgrøde.
- [x] Beregneren vælger efterafgrøde pr. område.
- [ ] Godkend tallene og beslutningerne i `docs/status-p14.md`. **(you)**

## P15: husdyrgødningens art, udnyttelseskrav pr. art og husdyrgødning målt på bedriften (PO 2026-12-14)

**Mål.** P14 antog, at bedriften har under 80 kg N/ha i husdyrgødning. Det kan måles på bedriftsniveau ud fra planen.
Husdyrgødning skal have en art, og hver art sit tal i Antagelser.

**Adfærd.**
- Givet en ny husdyrgødningstype, så vælges en art (svinegylle, kvæggylle, dybstrøelse, fjerkræ, afsat direkte på
  mark, hest, ajle, fiber, afgasset, biokul, anden). Uden valg gættes arten ud fra navnet, ellers "anden".
  En ukendt art afvises.
- Givet en art, så er N-udnyttelsen lovkravet for arten (vejledningen 2026/27, Oversigt 5.6) fra Antagelser, med
  mindre typen har sin egen udnyttelse. Kvælstofbalancen bruger den.
- Givet planens kørsler med husdyrgødning, så måles bedriftens total-N i husdyrgødning pr. ha af sæsonens marker.
- Givet over 80 kg N/ha (en antagelse, kan rettes), så regnes efterafgrøden med 45 kg N/ha på sand og 24 på ler,
  ellers 32 og 12. Forklaringen viser den målte mængde.
- Antagelser viser en gruppe "Husdyrgødning" og den målte mængde for den nyeste sæson.

**Uden for.** Husdyrgødningens eftervirkning (N i jorden året efter), harmoniregler og husdyrefterafgrøder,
egen produktion ud fra besætning, udnyttelse af P og K.

**Data.** Migration 0054: `input.husdyr_art` (kun på husdyrgødning). Nye antagelser `MANURE_UTILISATION.<art>`,
`CATCH_CROP_EFFECT_HIGH.sand/ler`, `MANURE_HIGH_KG_N_HA`.

**Verifikation.** `tests/test_husdyrgoedning.py`; hele pakken; skærmbilleder af formularen og Antagelser.

- [x] Art på husdyrgødning, gæt ud fra navn, udnyttelse pr. art i Antagelser.
- [x] Husdyrgødning målt på bedriften styrer efterafgrødens effekt.
- [ ] Godkend tallene og beslutningerne i `docs/status-p15.md`. **(you)**

## P16: Afgrødeplan enklere, vandingsnorm fra DMI, vandingens pris og kvælstofregnskab (PO 2026-12-14)

**Mål.** Afgrødeplan kræver for meget scroll, og vandmængden skal ikke tastes, for den afhænger af vejret.
Vanding skal koste det, maskinerne og strømmen koster. Efterafgrødeblandinger skal kunne vælges, og det skal være
tydeligt, hvad der tildeles i gødning, og hvad der udvaskes, pr. område og i alt, med formlen for kvoterne.

**Adfærd.**
- Givet Afgrødeplan, så står "Gem i planen", "Kassér ændringerne" og "Foreslå plan" én gang øverst, og forslagene
  vises over listen.
- Givet en markgrænse, så sættes "Kan vandes" på Markgrænser (afkrydsning i markgrænsens panel, gemmes med det
  samme). Den kan ikke fjernes, mens et af dens områder vandes i planen. Afgrødeplan har hverken "Kan vandes" eller mm.
- Givet en afgrøde på en jord i et DMI 10 km-felt, så er vandingsnormen gennemsnittet af de seneste 10 afsluttede
  sæsoner (1/4–30/9): markens vandbalance (som Vanding-siden) med 30 mm hver gang tærsklen nås. Uden hentet
  vejrhistorik bruges 100 mm, markeret som antaget, og siden tilbyder "Hent vejret fra DMI".
- Givet et vandet område, så koster vandingen strøm (mm × 10 m³ × ha × kWh/m³ × kr/kWh; kWh/m³ fra
  vandingsmaskinens kW og m³/t, ellers en antagelse) plus vandingsmaskinens timer × timepris (eller maskinstationens
  pris pr. ha; uden pris en antagelse pr. mm). Nøgletal og "Timer og udgifter" viser m³, kWh, timer og kr.
- Givet efterafgrøde på et område, så vælges den i en dropdown: blandinger først, så egen frø og de almindelige.
  Rækken viser, hvor mange kg N/ha den fanger.
- Givet planen, så viser nøgletal kvælstof tildelt (af gødningskvoten), udvasket fra rodzonen (og hvad
  efterafgrøderne fanger) og udledning til kysten (af udledningskvoten), med formlen. Hvert område viser sin
  udregning under rækken.

**Uden for.** Vandingstilladelsens mængde, vandingens effekt på udbyttet ud over lovens forhold (uændret),
dagspriser på strøm, efterafgrødernes N-eftervirkning året efter.

**Data.** Migration 0055: `maskine.effekt_kw` og `maskine.vand_m3_t`. DMI's 10 km-gridværdier for tidligere sæsoner
i `vejr_doegn` (delt data). Nye antagelser `IRRIGATION_KWH_PER_M3`, `ELECTRICITY_KR_PER_KWH`, `IRRIGATION_DOSE_MM`,
`IRRIGATION_YEARS`; `IRRIGATION_KR_PER_MM_HA` er nu arbejde og slid uden strøm (8). `mark_version.vanding_mm` bruges
ikke længere.

**Verifikation.** `tests/test_afgroedeplan_p16.py`; opdaterede tests (se `docs/status-p16.md`); hele pakken;
skærmbilleder af Afgrødeplan og Markgrænser.

- [x] Knapper og forslag øverst; "Kan vandes" på Markgrænser.
- [x] Vandingsnorm fra DMI's tidligere sæsoner og vandingens pris (strøm og maskine).
- [x] Efterafgrøder i dropdown med blandingerne; kvælstofregnskab pr. område og i alt med formel.
- [ ] Godkend tallene og beslutningerne i `docs/status-p16.md`. **(you)**

## P17: vandingsplan med datoer i Driftsplan, antal på Afgrødeplan, genberegnet hver morgen (PO 2026-12-14)

**Mål.** Normen siger, hvor meget der skal vandes, men ikke hvornår. Driftsplan skal have en planlagt vanding med dato
for hver vanding på hvert vandet område, så de kan køres; Afgrødeplan viser antallet. Planen følger vejret: den
regnes igen hver morgen i sæsonen ud fra DMI's målinger og prognose.

**Adfærd.**
- Givet et område, der vandes på Afgrødeplan, når kørslerne laves fra skabelonerne (Driftsplan), så får området én
  planlagt vanding pr. forventet vanding (antal = normens antal, afrundet) med 30 mm og vandingsmaskinen.
  Skabelonens vandingstrin bruges ikke længere direkte.
- Datoerne: med DMI's historik er den k'te vanding medianen af de år, hvor marken nåede en k'te vanding (samme
  vandbalance som normen); uden historik fordeles de jævnt i skabelonens vandingsvindue.
- Givet sæsonen er i gang og vejret er hentet, så bruges markens vandbalance med DMI's prognose: næste vanding er
  dagen, hvor tærsklen nås, og de efterfølgende flyttes lige så meget. Udførte vandinger tæller med. Viser balancen
  en vanding, som planen ikke har, tilføjes den.
- Givet to vandinger, der overlapper på den ene vandingsmaskine, så stilles de i kø: en vanding tager
  mm × 10 × ha / m³ pr. time (maskinens, ellers antaget 40) timer, højst 20 timer i døgnet.
- Genberegningen flytter, tilføjer og fjerner kun vandinger, som vandingsplanen selv har lagt. Udførte vandinger og
  vandinger, du selv har flyttet eller lagt, røres ikke, men tæller med og optager maskinen.
- Hver morgen kl. 6 fra 1/4 til 30/9 henter appen DMI's vejr og regner planen igen for hver bedrift. Knappen på
  Vanding-siden og kommandoen `markregister vandingsplan` gør det samme.
- Givet en vanding, der er flyttet af genberegningen inden for de sidste 7 dage, så står det på "I dag", f.eks.
  "Mosen, område 1: vanding flyttet fra 20/5 til 14/5".
- Afgrødeplan viser antallet pr. vandet område, f.eks. "4 vandinger · 132 mm".

**Uden for.** Jordsensorer (senere: en måling kan nulstille underskuddet), styring af pumpe og vandingsmaskine,
flere vandingsmaskiner, hydrantplacering, mail og push.

**Fejl.** DMI nede: planen regnes med det vejr, der er, og fejlen logges; næste morgen prøves igen. Ingen
vandingsmaskine: kø med antaget kapacitet. Område, der ikke længere vandes: planens vandinger fjernes.

**Data.** Migration 0056: `aktivitet.vandingsplan_dato` (datoen planen sidst gav, tom = ikke lagt af planen),
`aktivitet.vandingsplan_fra` og `aktivitet.vandingsplan_flyttet` (sidste flytning). Nye antagelser
`IRRIGATION_M3_PER_HOUR` (40) og `IRRIGATION_HOURS_PER_DAY` (20). Indstilling `MARKREGISTER_VANDINGSPLAN_AUTO`.

**Verifikation.** `tests/test_vandingsplan_p17.py`; hele pakken; skærmbilleder af Driftsplan, I dag og Afgrødeplan.

- [x] Datoer fra historik eller skabelon, kø på vandingsmaskinen, planlagte vandinger i Driftsplan.
- [x] Genberegning fra DMI's vejr og prognose; morgenjob, knap og kommando; besked på I dag.
- [x] Antal på Afgrødeplan.
- [ ] Godkend beslutningerne i `docs/status-p17.md`. **(you)**
