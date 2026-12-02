# Markregister – produktplan v0.2 (forslag)

*Skrevet 2026-12-02 efter PO-feedback: "træd et skridt tilbage". Afventer PO's godkendelse. Når den er godkendt,
skrives `tasks.md` om efter planen her, og README's datamodel opdateres.*

## 1. Hvad ændrer sig

Hidtil har vi bygget **mark → delarealer (striber) → afgrøde**. Det virker, men blander tre ting sammen:

1. **Hvem der ejer jorden** (matrikler).
2. **Hvad der søges støtte på** (marker i fællesskemaet).
3. **Hvad der dyrkes hvor i år** (striber med en afgrødesammensætning).

De tre ting ændrer sig i forskelligt tempo. Matrikler ændrer sig næsten aldrig, marker sjældent, og dyrkningen ændrer sig hver sæson.
Forslaget er derfor at adskille dem i lag. Det, vi har kaldt en "stribe" eller et "delareal", bliver et **dyrkningsområde**: et område,
der i én sæson dyrkes med én afgrødesammensætning.

Samtidig bygges appen op om **sæsonens arbejdsgang**: plan om vinteren → opgaver → registreringer → høst → opgørelse.
Planlagt og udført er den samme ting i to tilstande. Det gælder også, når en opgave kræver flere kørsler.

## 2. Begreberne

| Lag | Hvad det er | Ændrer sig | Kilde |
|---|---|---|---|
| **Matrikel** | Ejendommens juridiske skel (ejet eller forpagtet) | Næsten aldrig | Matrikelkortet (Dataforsyningen), kun til visning og kontrol |
| **Markblok** | SGAV's faste blokke, som støttemarker skal ligge inden for | Sjældent | SGAV's offentlige data, kun til visning og kontrol |
| **Mark** | Den mark, I kender ("Mosen") og søger hektarstøtte på. Har marknr. og grænse | Af og til (versioneret) | Tegnet, importeret eller fra fællesskemaet |
| **Dyrkningsområde** | Et område i en mark, der i én sæson har én afgrødesammensætning. En mark uden opdeling har ét område | Hver sæson | Tegnet med linje og snap, senere ud fra GPS-såspor |
| **Afgrødesammensætning** | Hvad der dyrkes på området: hovedafgrøde, evt. blandingspartnere (andel %), udlæg og efterafgrøde. Hver komponent med afgrødekode og sort | Hver sæson | Vælges i planen, bekræftes ved såning |
| **Sæson (høstår)** | Alt, der hører til de afgrøder, der høstes i et år. Vinterhvede sået i sep. 2026 hører til sæson 2027. Efterafgrøden efter høst 2027 hører til 2027 (som i fællesskemaet) | – | – |
| **Opgave** | En planlagt kørsel eller handling på et eller flere dyrkningsområder | – | Planen eller oprettet løbende |
| **Registrering** | Det, der faktisk blev gjort: dato, område, areal, mængder, maskine, hvem. Kan opfylde en opgave helt eller delvist | – | Manuelt eller ud fra GPS-spor |
| **Spor** | Rådata fra GPS (AgOpenGPS). Gemmes uændret og kobles til en registrering | – | Upload |

**Regler, der følger med:**
- Et dyrkningsområde ligger i én mark. En sæsons dyrkningsområder dækker hele marken uden huller og overlap. Areal, der ikke dyrkes
  (randzone, vej, brak), er et område af typen "ikke dyrket". Det er den regel, vi har i dag, og den sikrer, at intet areal bliver glemt.
- Arbejde og høst hører til dyrkningsområder, ikke marker. Én registrering kan dække mange områder i flere marker.
- Arbejde efter høst, der forbereder næste afgrøde (stubbearbejdning, pløjning), hører som standard til næste sæson. Appen foreslår det,
  og man kan ændre det.
- Matrikel og markblok er referencelag. Appen advarer, hvis en mark ligger uden for egne matrikler eller sin markblok, men blokerer ikke.

## 3. En hel sæson i kronologisk rækkefølge (eksempel: sæson 2027)

| Hvornår | Hvad sker der på gården | Hvad appen gør |
|---|---|---|
| **Aug.–sep. 2026** | Stubbearbejdning efter høst 2026. Kalk. Pløjning eller reduceret jordbearbejdning til vintersæd. Såning af vinterhvede og vinterraps | Sæson 2027 oprettes (kopi af 2026's marker og opdeling, som i dag). Registreringer: Jord, Gødning/kalk, Såning. Såningen sætter afgrøden på området |
| **Okt.–nov.** | Efterårspløjning til vårsæd. Markvandring i vintersæden | Registrering af Jord. Tjek (observation med foto) |
| **Dec.–feb.: planlægning** | Hvad skal sås hvor? Hvor mange striber? Hvad skal købes? | **Plan**: sædskiftematrix (mark × år), dyrkningsområder og sammensætninger for alle marker. For hver sammensætning vælges en **dyrkningsplan** (skabelon), der laver opgaverne: "Vårbyg: pløjning, harvning, såning, gødning, ukrudtsharvning ×2, høst, presning". **Behov**: frø, gødning og kalk i kg mod lager → indkøbsliste |
| **Feb.–apr.** | Fællesskema (selv eller via konsulent) | **Fællesskema-liste**: mark, areal, afgrødekode(r), efterafgrøder. Tjek mod markblokke. Udskriv eller CSV til konsulenten |
| **Mar.–apr.** | Husdyr- og handelsgødning. Harvning. Såning af vårsæd, ærter og blandinger. Udlæg af kløvergræs. Tromling | **I dag** viser forårets opgaver. Tryk på en opgave → registreringen er udfyldt fra planen → ret og gem. Én kørsel over flere marker registreres én gang |
| **Maj–jun.** | Ukrudtsharvning og radrensning (flere kørsler). Majs sås. Anden gødningstildeling. Markvandring | Pleje-registreringer med "gentag" (2., 3. kørsel). Tjek med foto og position: fremspiring, ukrudt, skadedyr |
| **Jul.–sep.: høst** | Høst pr. stribe/område. Vejning eller læs. Vand %. Lager eller salg. Halm presses | **Høst**: mængde, vand %, omregning til standardvand, hvor kornet kom hen. **Halm**: antal og type baller. Efterafgrøder sås (før fristen) → registreres under Såning og indgår i sæson 2027 |
| **Sep.–dec.** | Opgørelse. Næste sæson er allerede i gang | **Sæsonopgørelse**: udbytte pr. område, mark og afgrøde. Hvad blev gjort hvor (antal kørsler, vendt jord eller ej). Data til gødningsregnskab og senere N-registret. Sammenligning med tidligere år |

Overlappet i august–september er bevidst: Sæson 2027 er ikke slut (efterafgrøde og halm), mens sæson 2028 begynder (stub og vintersæd).
Appen viser derfor altid "aktuel sæson" ud fra datoen. Når man registrerer, vælger man område, ikke år. Sæsonen følger med området.

## 4. Hvordan en registrering opstår: tre veje, ét resultat

```
Planen (opgave) ──┐
Manuelt (+)     ──┼──> Registrering (udført) ──> Log, kort, mark, opgørelser
GPS-spor        ──┘        ↑ kan kobles til et spor bagefter
```

1. **Fra planen:** På "I dag" eller på marken trykker man på opgaven → formularen er udfyldt (type, områder, redskab, input, dosis)
   → dato = i dag, ret evt. → **Udført**.
2. **Manuelt, uden GPS:** **+ Registrér** → fanen for arbejdet → vælg områder (liste, kort eller "hvor står jeg?") → detaljer → **Udført**.
   Areal: hele området (standard), et antal ha eller et stykke tegnet på kortet.
   Hvis en planlagt opgave passer (samme type og område i samme sæson), spørger appen "Er det opgaven 'Ukrudtsharvning 2. kørsel'?".
3. **Fra GPS-spor (senere):** Upload af spor → appen finder, hvilke områder sporet dækker, og hvor mange ha → foreslår en registrering eller
   kobler sporet til en eksisterende manuel registrering. Sporet bliver også grundlag for at dele marken (snap til spor).

**Planlagt eller udført:** Det er én tilstand på en registrering, ikke to forskellige ting. En planlagt opgave har en måned eller uge,
en udført har en dato. Gemmer man med en fremtidig dato, bliver den planlagt.

**Flere kørsler er en naturlig del af loggen:**
- Hver kørsel er én registrering. Appen nummererer automatisk ("Ukrudtsharvning, 2. kørsel") pr. område og sæson.
- **Gentag:** Enhver registrering har en knap "Ny kørsel som denne" (samme områder, redskab og dosis, dato i dag).
- I planen kan en opgave have **antal kørsler** (fx ukrudtsharvning ×3). Hver udført kørsel krydser én af.
- **Delvist udført:** Nåede man 12 af 20 ha, bliver resten stående som opgave ("8 ha tilbage").
- **Kombineret kørsel:** Kombisåning med gødning registreres som én såning med både frø og gødning som input.

## 5. Den samlede GUI

Mobil først. Fem faste punkter i bunden, samme struktur på pc (der bliver kort og liste vist side om side).

```
┌──────────────────────────────┐
│ Sæson 2027 · forår      ☰    │  ☰ = Mere: Lager og input, Rapporter, Kortlag,
├──────────────────────────────┤      Brugere, Backup, Log ud
│            (indhold)         │
├──────────────────────────────┤
│ I dag  Kort  [ + ]  Marker  Plan │
└──────────────────────────────┘
```

### 5.1 I dag (forside)
```
┌──────────────────────────────┐
│ ⚠ Efterafgrøde Mosen 3b:     │
│   sås senest om 9 dage       │
├──────────────────────────────┤
│ Denne uge                    │
│ ○ Harvning   Bakken  12,1 ha │  ← tryk = registrering udfyldt fra planen
│ ○ Såning     Mosen 3a 4,8 ha │
│   vårbyg Laureate 180 kg/ha  │
│ ◐ Gødning NS 27-4  8 af 20 ha│  ← delvist udført
├──────────────────────────────┤
│ Senest registreret           │
│ ✓ Pløjning Mosen 3a  i går   │
│   Anna · 4,8 ha  [Gentag]    │
└──────────────────────────────┘
```
Opgaver for de næste 14 dage, delvist udførte, frister, seneste registreringer. En stor **+**-knap.

### 5.2 Kort
- Lag kan slås til og fra: luftfoto/OSM, matrikler, markblokke, marker, dyrkningsområder (farvet efter afgrøde), GPS-spor og observationer.
- Sæsonvælger. "Hvor er jeg?" viser telefonens position og hvilket område, man står i.
- Tryk på et område → bundkort: sammensætning, areal, de seneste tre registreringer, knapperne **Registrér her** og **Åbn mark**.
- Redigeringstilstand (mest på pc): tegn mark, ret grænse, del i dyrkningsområder med linje og snap (findes), flet, senere snap til spor.

### 5.3 + Registrér (fanerne)
Fanerne står i sæsonens rækkefølge. Appen åbner den fane, der passer til datoen og planen (om foråret Såning, i august Høst).

```
┌──────────────────────────────┐
│ Jord Gødning [Såning] Pleje  →│  (vandret rul)
│ Tjek Høst Halm Andet          │
├──────────────────────────────┤
│ Hvor?  [Mosen 3a ×] [+ vælg] │  liste / kort / hvor står jeg
│ Areal  4,8 ha (hele området) │
│ Dato   i dag 14. apr.        │
│ Afgrøde  Vårbyg · Laureate   │  udfyldt fra planen
│ Udsæd  180 kg/ha = 864 kg    │
│ Parti  ____  Rækkeafst. 12 cm│
│ + Gødning i samme kørsel     │
│ Note / foto                  │
│ [ Gem som udført ]           │
│   Gem som planlagt           │
└──────────────────────────────┘
```

| Fane | Typer | Særlige felter |
|---|---|---|
| **Jord** | Stubbearbejdning, pløjning, harvning, fræsning, tromling, nedfældning af efterafgrøde | Redskab, dybde, vender jorden (ja/nej, forudfyldt fra redskab), maskine |
| **Gødning og kalk** | Handelsgødning, husdyrgødning, kalk, andet | Input fra katalog, dosis pr. ha eller i alt, kg N/P/K beregnes |
| **Såning** | Såning af hovedafgrøde, blanding, udlæg, efterafgrøde | Sammensætning (sætter afgrøden på området), sort, parti, udsæd, rækkeafstand, kombineret gødning |
| **Pleje** | Ukrudtsharvning, strigling, radrensning, hypning, vanding, (sprøjtning, skjult indtil det bliver relevant) | Redskab, kørselsnummer (automatisk), hastighed/vinkel som note |
| **Tjek** | Markvandring, fremspiring, ukrudt, skadedyr, sygdom, lejesæd, vildt, jordprøve | Foto, GPS-punkt, alvorlighed 1–3, opfølgning (laver evt. en opgave) |
| **Høst** | Mejetærskning, slæt, rodfrugter | Mængde (vejet, antal læs × læsstørrelse, eller skøn), vand %, omregnet mængde, lager eller køber, kvalitet |
| **Halm** | Presning, snitning/nedmuldning, bjærgning | Antal baller, balletype og vægt, til eget brug eller salg |
| **Andet** | Dræn, hegn, vedligehold, oprydning | Tekst og tid |

Fælles for alle faner: **flere områder i én registrering**, **planlagt eller udført**, hvem og hvornår (automatisk) samt dobbelttryk-sikring (findes).

### 5.4 Marker
Liste for den valgte sæson: mark, areal og dyrkningsområder med farve og sammensætning. Filter på afgrøde.
**Markside** med faner:
- **Oversigt:** kort over marken, dyrkningsområderne med sammensætning, åbne opgaver.
- **Log:** alle registreringer i sæsonen, i datoorden, med kørselsnumre.
- **Historik:** afgrøder pr. område gennem årene (sædskifte), udbytte pr. år og jordbearbejdning (hvor ofte er jorden vendt).
- **Grænse:** markens versioner, matrikler og markblok. Ret grænse.

### 5.5 Plan (mest pc, kan ses på mobil)
- **Sædskifte:** matrix med marker/områder × år, farvet efter afgrødegruppe. Kopiér sæson frem (findes som "nyt år").
- **Næste sæson:** del marker i dyrkningsområder og vælg sammensætning.
- **Dyrkningsplaner:** skabeloner pr. afgrøde ("Vårbyg, pløjet", "Havre/ært, reduceret") med kørsler, måned, redskab og dosis.
  Når de anvendes på områder, bliver de til opgaver.
- **Opgaver:** alle planlagte opgaver i sæsonen, efter uge eller mark.
- **Behov:** frø, gødning og kalk i alt mod lager → indkøbsliste.
- **Fællesskema:** mark, areal og afgrødekode(r) med advarsler (område uden kode, mark uden for markblok, efterafgrøde mangler).

### 5.6 Mere
- **Lager og input:** katalog (findes) + beholdning (købt minus brugt).
- **Rapporter:** markplan til traktoren (PDF, A4 pr. mark med kort og opgaver, fordi papir stadig er praktisk i traktoren),
  fællesskema-liste, høstopgørelse, næringsstoffer pr. mark, fuld eksport (CSV/GeoJSON).
- **Kortlag:** hent eller opdater matrikler og markblokke.
- Brugere, sessioner, backup (findes).

## 6. Opdateret featureliste

Status: **[findes]** bygget og testet · **[ombyg]** findes, men skal tilpasses den nye model · **[ny]** · **[senere]**

**A. Grundmodel og referencelag**
- A1 Sæson = høstår, aktuel sæson ud fra dato **[ombyg]** (i dag: "år")
- A2 Marker med versioneret grænse, import, kort og tegning **[findes]**
- A3 Dyrkningsområder: del med linje og snap, flet, navngiv, opdeling følger med til ny sæson **[ombyg]** (i dag: delarealer)
- A4 Afgrødesammensætning med komponenter (hoved, blanding med andel, udlæg, efterafgrøde) **[ombyg]** (i dag: én afgrøde + efterafgrøde som tekst)
- A5 Område af typen "ikke dyrket" (randzone, vej, brak) **[ny]**
- A6 Matrikler som referencelag + ejet/forpagtet **[ny]** (kræver Dataforsyningen-token)
- A7 Markblokke som referencelag + kontrol af marker **[ny]**

**B. Registrering**
- B1 Registrér-skærm med faner i sæsonrækkefølge, fanen vælges ud fra dato og plan **[ombyg]** (i dag: vælg type i to trin)
- B2 Jord og Såning (såning sætter sammensætningen) **[findes]**, flyttes ind i faner
- B3 Gødning og kalk med N/P/K-beregning **[ombyg]**
- B4 Pleje med automatisk kørselsnummer **[ny]**
- B5 Flere områder i flere marker i én registrering **[ny]** (T4.2)
- B6 Gentag ("ny kørsel som denne") **[ny]**
- B7 Planlagt/udført, delvist udført, kobling til opgave **[ny]** (T4.4)
- B8 Log med filtre (sæson, mark, type, status, vender jord, person), ret med audit, blød sletning **[ny]** (T4.3)
- B9 Høst med læs, vand %, omregning, lager/køber **[ny]** (T5.1)
- B10 Halm **[ny]**
- B11 Tjek: observation med foto og position, evt. opfølgningsopgave **[ny]** (T10.1)
- B12 "Hvor står jeg?": vælg område ud fra telefonens GPS **[ny]**
- B13 Registrering uden net (synkroniseres senere) **[senere]** (T4.5, med domænet)

**C. Plan**
- C1 I dag-forside: opgaver, frister, seneste registreringer **[ny]**
- C2 Dyrkningsplaner (skabeloner) → opgaver **[ny]**
- C3 Sædskiftematrix **[ny]** (T2.2)
- C4 Behov og indkøbsliste mod lager **[ny]**
- C5 Lagerbeholdning for input og afgrøder **[senere]**
- C6 Sædskifteadvarsler **[senere]** (T2.3)

**D. Opgørelse og eksport**
- D1 Markside med faner: oversigt, log, historik, grænse **[ombyg]**
- D2 Fællesskema-liste med kontrol **[ny]**
- D3 Markplan til traktoren (PDF) **[ny]** (T6.2)
- D4 Høst- og sæsonopgørelse, udbyttehistorik **[ny]** (T5.2)
- D5 Næringsstoffer pr. mark og data til gødningsregnskab / N-register **[senere]** (T6.3)
- D6 Fuld dataeksport **[senere]** (T6.4)

**E. GPS-spor (AgOpenGPS)** – uændret fra backloggen
- E1 Spike på filformat, E2 import, E3 registrering ud fra spor, E4 spor på kortet, E5 del område langs spor **[senere]** (T9.x)

**F. Drift og sikkerhed**
- Login med 2FA, HTTPS på wifi, backup/restore, auditlog **[findes]** · domæne + offentlig HTTPS, passkeys **[senere]** (T0.6, T0.7)

## 7. Hvad sker der med det, vi har bygget

Næsten alt genbruges. Ombygningen er mest navne og en rigere afgrødemodel:

| I dag | Bliver til | Arbejde |
|---|---|---|
| `MarkVersion.aar` | Sæson (høstår) | Samme tal, ny betydning og tekst i GUI'en |
| `Delareal` (stribe) | Dyrkningsområde | Omdøbes. Del/flet/snap og reglen om fuld dækning genbruges uændret |
| `Afgroedevalg` (én afgrøde + efterafgrøde som tekst) | Afgrødesammensætning med komponenter | Ny tabel. Migration: hovedafgrøde → komponent "hoved", efterafgrøde → komponent "efterafgrøde" |
| `Aktivitet` + `AktivitetDelareal` + `AktivitetInput` | Registrering (planlagt/udført) med opgavekobling og kørselsnr. | Nye kolonner. Data bevares |
| `/log/ny` (to trin) | Registrér med faner | Ny skærm, samme domænelogik (`aktiviteter.save`) |
| Forsiden | I dag | Ny |

Den rigtige database har kun få data. Der tages backup før hver migration, som hidtil.

## 8. Rækkefølge (forslag)

1. **Fase 1 – Ny grundmodel (før foråret):** A1, A3, A4, A5, D1. Sæson, dyrkningsområder og sammensætninger på plads.
2. **Fase 2 – Registrering v2 (klar til forårsarbejdet):** B1–B8, B11, B12. Fanerne, flere områder, gentag, planlagt/udført, log med ret/slet.
3. **Fase 3 – Plan:** C1, C2, C3, D2, D3. I dag-forside, dyrkningsplaner og opgaver, sædskifte, fællesskema-liste, markplan til traktoren.
4. **Fase 4 – Høst (klar inden juli):** B9, B10, D4.
5. **Fase 5 – Referencelag og GPS:** A6, A7, E1–E5.
6. **Fase 6 – Ud af wifi:** domæne, offentlig HTTPS, offline (B13), passkeys.

Hver feature bygges som hidtil: domænelogik og tests først, så skærmen, screenshots på mobil og pc, verifikation og commit.

## 9. Spørgsmål til PO

1. **Ligger et dyrkningsområde altid inden for én mark?** Forslaget siger ja. Det gør fællesskemaet og arealkontrollen enkel.
   Hvis en stribe løber på tværs af to marker, bliver den til to områder.
2. **Hvordan indberettes striberne i fællesskemaet i dag?** Som selvstændige marker (fx 3-0, 3-1) eller med en blandingskode?
   Jeg tror, striber med forskellige afgrøder skal stå som hver sin mark, men det bør tjekkes med konsulenten eller SGAV's vejledning.
   Svaret afgør, hvordan fællesskema-listen (D2) bygges.
3. **Hvilke afgrøder og arbejdsgange er typiske?** En liste over 3–5 afgrøder med deres kørsler gør, at de første dyrkningsplaner kan være klar.
4. **Hvordan måles høsten?** Vejning (brovægt, købers afregning), antal læs eller et skøn?
5. **Er der forpagtet jord?** I så fald skal matrikler kunne markeres som forpagtet med periode.
