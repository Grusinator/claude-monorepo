# Markregister – produktplan v0.3 (godkendt)

*2026-12-02. Erstatter v0.2 efter PO-feedback. **Godkendt af PO 2026-12-02.** Opgaver med testbare kriterier: `tasks.md`.

## 1. Afklaret med PO (v0.2 → v0.3)

- Et dyrkningsområde ligger altid inden for én mark.
- Fællesskemaet: uvist, hvordan striber indberettes i dag. Appen laver en liste pr. område med kode og areal. Konsulenten afgør resten.
- Afgrødesammensætninger og arbejdstyper: de gængse ligger klar i tabeller, som kan vælges og tilpasses.
- Høst registreres som skøn til at begynde med.
- Ingen forpagtet jord.
- **Ingen faner pr. kategori.** Et stykke arbejde i marken er en **kørsel** med ét eller flere stykker arbejde, valgt i en dropdown
  (fx såning + gødning i samme kørsel). Ukrudt, jordprøver o.l. registreres ikke som egne faner, men som et enkelt **notat**.
- Appen deles i sider efter fase: **Bedrift** (opsætning), **Plan** og **Drift**, plus **Overblik**.
- Matrikler hentes udefra, så man kan sætte sin ejendom op og oprette marker inden for den.

## 2. Arbejdsgangen

```
BEDRIFT (én gang, sjældent)     PLAN (vinter, ved pc)            DRIFT (sæson, på mobil)          OVERBLIK (altid)
1. Find og vælg matrikler   →   4. Sæson: del marker i       →   7. I dag: planlagte kørsler  →   10. Markside og historik
2. Opret marker inden for       dyrkningsområder                8. Registrér kørsel                11. Sæsonopgørelse, høst
   matriklerne                  5. Vælg sammensætning pr.          (fra plan eller ny)              12. Fællesskema-liste,
3. Tabeller: sammensætninger,      område                       9. Notat med foto/position            markplan til traktoren
   arbejdstyper, redskaber,     6. Planlæg kørsler (kopiér
   inputs                          fra andet område eller år)
```

**Sæson = høstår.** Vinterhvede sået i september 2026 hører til sæson 2027. Det samme gør efterafgrøden efter høst 2027.
Når man registrerer, vælger man områder. Sæsonen følger med området. Om efteråret findes to sæsoner samtidig (efterafgrøde og halm i den gamle,
stub og vintersæd i den nye). Det er normalt.

### Sæsonen kort (sæson 2027)
| Hvornår | Side | Hvad |
|---|---|---|
| Aug.–sep. 2026 | Plan → Drift | Opret sæson 2027 (kopi af opdelingen). Stubbearbejdning, kalk, pløjning, såning af vintersæd |
| Okt.–nov. | Drift | Efterårspløjning, notater fra markvandring |
| Dec.–feb. | **Plan** | Dyrkningsområder og sammensætninger for vårsæden. Planlagte kørsler. Behov for frø og gødning |
| Feb.–apr. | Overblik | Fællesskema-liste til konsulenten |
| Mar.–jun. | **Drift** | Gødning, harvning, såning (+ gødning), ukrudtsharvning i flere kørsler, notater |
| Jul.–sep. | **Drift** | Høst (skøn), halm, efterafgrøder |
| Sep.–dec. | Overblik | Sæsonopgørelse, udbytte pr. område, sammenligning med tidligere år |

## 3. Datamodel (tredje udkast)

```
── Bedrift og ejendom ─────────────────────────────────────────────────────────────
Bedrift(id, navn, cvr)
Jordstykke(id, bedrift_id, ejerlavskode, ejerlavsnavn, matrikelnr, bfe_nr,
           geometri, registreret_areal_ha, kilde, hentet_dato, aktiv)
           -- en matrikel, valgt ind i ejendommen. Gemmes som kopi; kan opdateres fra kilden
Markblok(nr, aar, geometri)                      -- senere, kun reference

── Marker og dyrkningsområder ──────────────────────────────────────────────────────
Mark(id, bedrift_id, marknr, navn, aktiv)        -- stabil identitet (findes)
MarkVersion(id, mark_id, saeson, geometri, areal_ha)
                                                 -- grænsen den sæson (findes, "aar" → "saeson")
Dyrkningsomraade(id, mark_version_id, navn, geometri, areal_ha, dyrket,
                 sammensaetning_id?, indberetningskode?, sortering)
                                                 -- (i dag: Delareal) dækker marken uden huller/overlap.
                                                 -- dyrket=false: randzone, vej, brak
                                                 -- indberetningskode: fællesskema-kode; standard = hovedafgrødens

── Tabeller (kan tilpasses, gængse værdier medfølger) ───────────────────────────────
Afgroede(kode, navn, gruppe, ...)                -- SGAV's koder (findes)
Sammensaetning(id, navn, aktiv)                  -- "Vårbyg", "Havre/ært 70/30", "Vårbyg m. udlæg af kløvergræs"
Komponent(id, sammensaetning_id, rolle[hoved|blanding|udlaeg|efterafgroede],
          afgroede_kode, andel_pct?, udsaed_kg_ha?)
Arbejdstype(id, navn, slags[jord|goedning|saaning|pleje|hoest|halm|andet],
            vender_jord_standard?, aktiv, sortering)
                                                 -- dropdown-listen. "slags" styrer hvilke felter der vises
Redskab(id, navn, slags, arbejdsbredde_m?, vender_jord?, aktiv)
                                                 -- plov, harve, såmaskine, strigle ... (bredden bruges senere til GPS)
Input(id, type, navn, enhed, n/p/k_pct, ...)     -- frø, gødning, kalk (findes)

── Drift ──────────────────────────────────────────────────────────────────────────
Koersel(id, saeson, status[planlagt|udfoert], dato?, planlagt_uge?, note,
        udfoert_af, klient_uuid, slettet, oprettet, aendret)
                                                 -- (i dag: Aktivitet) én tur i marken
KoerselOmraade(koersel_id, dyrkningsomraade_id, areal_ha)
                                                 -- én kørsel kan dække mange områder i flere marker
Arbejde(id, koersel_id, arbejdstype_id, redskab_id?, dybde_cm?, vender_jord?,
        sammensaetning_id?, sort?, parti?, raekkeafstand_cm?)
                                                 -- ét eller flere pr. kørsel: såning + gødning
ArbejdeInput(arbejde_id, input_id, dosis_pr_ha, maengde)
                                                 -- (findes som AktivitetInput)
Udbytte(id, arbejde_id, afgroede_kode, maengde, enhed[t|baller|stk],
        vand_pct?, metode[skoen|laes|vejet], hvorhen?)
                                                 -- høst og halm. "skoen" nu, vejning senere
Notat(id, dato, punkt?, mark_id?, dyrkningsomraade_id?, emne?, tekst, foto?, udfoert_af)
                                                 -- ukrudt, skadedyr, fremspiring, jordprøve-note ... ét felt "emne"
Spor(...)                                        -- senere: GPS (AgOpenGPS), kobles til en kørsel
AuditLog(...)                                    -- findes
```

**Regler i domænet:**
- **Planlagt → udført** er den samme række, som skifter status. Bliver kun en del udført, deles kørslen: den udførte del får de
  faktiske områder og arealer, og resten bliver stående som planlagt.
- **Kørselsnummer** udregnes (ikke gemt): "2. ukrudtsharvning" = nr. 2 af den arbejdstype på området i sæsonen.
- **Såning sætter sammensætningen** på områderne (findes i dag for én afgrøde).
- **Vender jorden** foreslås fra redskabet og ellers fra arbejdstypen. Kan altid rettes.
- Et område med registreret arbejde kan ikke slettes ved en ny opdeling (findes i dag).
- En mark, der ligger uden for ejendommens jordstykker, giver en advarsel, men blokeres ikke.

**Gængse værdier, der følger med** (kan rettes og udvides; koderne slås op i SGAV-listen):
- *Sammensætninger:* vårbyg, vinterhvede, vinterbyg, vinterrug, triticale, havre, vårhvede, vinterraps, ærter, hestebønner,
  havre/ært, byg/ært, vårbyg m. udlæg af kløvergræs, kløvergræs, majs til ensilage, efterafgrøde (olieræddike, rug, blanding), brak.
- *Arbejdstyper:* pløjning, stubbearbejdning, harvning, fræsning, tromling, såning, udlæg, såning af efterafgrøde, handelsgødning,
  husdyrgødning, kalkning, ukrudtsharvning, strigling, radrensning, mejetærskning, slæt, presning, snitning af halm, andet.
- *Redskaber:* plov, stubharve, rotorharve, tallerkenharve, tromle, såmaskine, kombisåmaskine, gødningsspreder, gyllevogn,
  strigle, radrenser, mejetærsker, presser.

## 4. GUI

### Navigation
- **Mobil:** bundbjælke med *I dag · Kort · [+ Kørsel] · Log · Menu*. Menuen åbner *Plan*, *Overblik* og *Bedrift*.
- **Pc:** topmenu med *Drift · Plan · Overblik · Bedrift*. Samme sider, men kort og liste side om side.
- Sæsonen står altid øverst og kan skiftes.

### Bedrift (opsætning)
1. **Ejendom:** kort med matrikelkortet som lag. Find med adresse, ejerlav + matrikelnr. eller BFE-nummer, eller zoom ind og tryk på
   jordstykkerne → *Tilføj til ejendom*. Liste over valgte jordstykker med areal. Alternativ: upload en fil med jordstykker.
2. **Marker:** opret ved at tegne, ved at *starte fra et jordstykke* (polygonen kopieres og rettes til) eller ved import af markfil (findes).
   Marker uden for ejendommen er markeret med en advarsel.
3. **Tabeller:** sammensætninger, arbejdstyper, redskaber, inputs (findes). Hver er en liste med *Tilføj*, *Ret* og *Skjul*.
4. Brugere, sessioner og backup (findes).

### Plan (mest pc)
**Sæsonplan** er den centrale side. Én blok pr. mark, én række pr. dyrkningsområde:

```
Mosen (14,2 ha)                                   [Del i områder]  [Kopiér plan fra …]
 Område  Areal   Sammensætning      Kode  Planlagte kørsler
 3a      4,8 ha  Vårbyg        ▾    1     Pløjning apr · Såning+gødning apr · Ukrudtsharvning maj ×2
 3b      6,1 ha  Havre/ært 70/30 ▾  ...   Harvning apr · Såning apr
 3c      3,3 ha  Kløvergræs    ▾    ...   Slæt jun
```
- *Del i områder* åbner kortet med linjeværktøjet og snap (findes).
- Planlagte kørsler oprettes med den samme kørselsformular som i Drift (status "planlagt", med uge i stedet for dato), for ét eller mange
  områder ad gangen.
- *Kopiér plan fra …*: kopier kørslerne fra et andet område eller fra sidste år for samme sammensætning. Det erstatter separate skabeloner.
- **Sædskifte:** matrix med områder × år, farvet efter afgrødegruppe.
- **Behov:** frø, gødning og kalk i alt for de planlagte kørsler.

### Drift (mobil)
**I dag:** planlagte kørsler for de næste 14 dage, delvist udførte (med "x ha tilbage") og seneste registreringer med *Gentag*.

**Kørsel** (ændret 2026-12-02 efter PO: én formular med frie arbejder virkede rodet). Først vælger man, *hvad* man har lavet,
og får så en enkel formular for netop det:
```
┌──────────────────────────────┐      ┌──────────────────────────────┐
│ Hvad har du lavet?           │      │ Såning              ○ Planlæg │
│ [Jordbearbejdning] [Gødning] │  →   │ Dato   i dag 14. apr.        │
│ [Såning] [Pleje] [Høst]      │      │ Hvor   [Mosen 3a 4,8 ha ×]   │
│ [Halm] [Andet]               │      │ Sammensætning [Vårbyg   ▾]   │
└──────────────────────────────┘      │ Sort Laureate  Udsæd 180 kg/ha│
                                      │ Såmaskine [Kombisåmaskine ▾] │
                                      │ ☐ Gødning i samme kørsel     │
                                      │   NS 27-4 · 300 kg/ha        │
                                      │   = 1.440 kg · 81 kg N/ha    │
                                      │ Note · foto                  │
                                      │ [ Gem ]                      │
                                      └──────────────────────────────┘
```
- Syv formularer: jordbearbejdning, gødning og kalk, såning, pleje, høst, halm og andet. Hver har kun sine egne felter.
  Arbejdstypen (fx pløjning, harvning) er en dropdown i formularen, ikke et valg man skal lede efter.
- Kombinerede kørsler er afkrydsning i formularen: "gødning i samme kørsel" ved såning, "tromling i samme kørsel" ved jordbearbejdning.
  I datamodellen er det stadig én kørsel med to arbejder.
- Åbnes kørslen fra en planlagt kørsel, er alt udfyldt. Man retter og gemmer. Nåede man ikke det hele, retter man arealet, og resten bliver stående.
- Flere kørsler af samme slags: *Gentag* på en tidligere kørsel, eller registrér igen. Nummereringen sker automatisk.

**Notat:** tekst, emne (valgfrit: ukrudt, skadedyr, sygdom, fremspiring, jord, andet), foto og telefonens position. Knyttes til området
ud fra positionen.

**Log:** alle kørsler og notater med filtre (sæson, mark, arbejdstype, planlagt/udført, vender jorden, person). Ret (med audit) og slet (blødt).

**Kort:** lag for matrikler, marker, områder (farvet efter afgrøde) og notater. Tryk på et område → *Ny kørsel her*, *Notat her*, *Åbn mark*.

### Overblik
- **Markside:** områder og sammensætning, kørsler i sæsonen, historik (afgrøder, udbytte, hvor ofte jorden er vendt), grænseversioner.
- **Sæsonopgørelse:** høst pr. område og sammensætning, antal kørsler pr. arbejdstype.
- **Rapporter:** fællesskema-liste (mark, område, areal, kode), markplan til traktoren (PDF pr. mark), eksport (CSV/GeoJSON).

## 5. Features

Status: **[findes]** · **[ombyg]** · **[ny]** · **[senere]**

**Bedrift**
- B1 Hent matrikler: søg (adresse, ejerlav+matr.nr., BFE) og vælg jordstykker på kort; gem som kopi **[ny]**
  *Kilde afklares i en spike: INSPIRE-jordstykker som OGC API Features på api.dataforsyningen.dk (`cp_inspire`) eller Matrikel-WFS
  på Datafordeleren (GeoServer siden april 2026). Begge kræver formentlig den token, du er ved at skaffe. Bygges som en adapter
  med filupload som reserve, så vi ikke er låst til én kilde.*
- B2 Ejendomsside: liste og kort over valgte jordstykker, samlet areal **[ny]**
- B3 Opret mark fra jordstykke; advarsel for marker uden for ejendommen **[ny]**
- B4 Marker: tegn, ret grænse, import fra fil **[findes]**
- B5 Tabeller med gængse værdier: sammensætninger, arbejdstyper, redskaber **[ny]**
- B6 Inputs **[findes]**
- B7 Login, brugere, backup **[findes]**

**Plan**
- P1 Sæson (høstår) i stedet for år, kopiér sæson **[ombyg]**
- P2 Dyrkningsområder: del, flet, navngiv, ikke-dyrket areal **[ombyg]** (fra delarealer)
- P3 Sammensætning pr. område + indberetningskode **[ombyg]** (fra én afgrøde pr. stribe)
- P4 Sæsonplan-siden **[ny]**
- P5 Planlagte kørsler for ét eller flere områder **[ny]**
- P6 Kopiér plan fra område eller sidste år **[ny]**
- P7 Sædskiftematrix **[ny]**
- P8 Behov for frø, gødning og kalk **[ny]**

**Drift**
- D1 Kørselsformular med flere arbejder pr. kørsel og felter efter arbejdstype **[ombyg]** (fra `/log/ny`)
- D2 Flere områder i flere marker i én kørsel **[ny]**
- D3 Planlagt → udført, delvist udført **[ny]**
- D4 Gentag og automatisk kørselsnummer **[ny]**
- D5 Høst og halm som skøn **[ny]**
- D6 I dag-siden **[ny]**
- D7 Notat med foto og position **[ny]**
- D8 "Her": vælg område ud fra telefonens position **[ny]**
- D9 Log med filtre, ret med audit, blød sletning **[ny]**
- D10 Registrering uden net **[senere]**, sammen med domænet

**Overblik**
- O1 Markside med historik **[ombyg]**
- O2 Kort med lag og handlinger fra et område **[ombyg]**
- O3 Sæsonopgørelse og udbyttehistorik **[ny]**
- O4 Fællesskema-liste **[ny]**
- O5 Markplan til traktoren (PDF) **[ny]**
- O6 Eksport **[senere]**

**Senere:** markblokke (kontrol), GPS-spor fra AgOpenGPS (import, kørsel ud fra spor, snap til spor), jordprøver som import,
næringsstoffer pr. mark og N-register, lager, domæne og offline, passkeys.

## 6. Fra det bestående

| I dag | Bliver til |
|---|---|
| `MarkVersion.aar` | `saeson` (samme tal) |
| `Delareal` | `Dyrkningsomraade` (+ `dyrket`, `sammensaetning_id`, `indberetningskode`) |
| `Afgroedevalg` | Sammensætning + komponenter; eksisterende valg flyttes over, efterafgrøden bliver en komponent |
| `Aktivitet` / `AktivitetDelareal` / `AktivitetInput` | `Koersel` / `KoerselOmraade` / `Arbejde` + `ArbejdeInput`; hver aktivitet bliver én kørsel med ét arbejde |
| `Aktivitet.redskab` (tekst) | `Redskab`-tabel; eksisterende tekster bliver redskaber |
| `/log/ny` med to trin | Kørselsformularen |

Domænelogikken i `aktiviteter.py` (dosis/total, arealfordeling, dubletsikring, såning sætter afgrøde) flyttes med.
Der tages backup før hver migration.

## 7. Rækkefølge

1. **Model:** P1, P2, P3, B5. Omdøbning og migration af data. Alle eksisterende tests skal stadig være grønne.
2. **Drift:** D1, D2, D3, D4, D9, D6. Kørselsformularen, planlagt/udført og loggen.
3. **Plan:** P4, P5, P6, P7, P8.
4. **Ejendom:** B1 (spike på kilde først), B2, B3. Kan rykkes frem, når du har en token.
5. **Høst og notater:** D5, D7, D8, O3.
6. **Overblik:** O1, O2, O4, O5.
7. **Senere:** GPS, markblokke, domæne og offline.

Hver feature bygges som hidtil: domænelogik og tests først, så siden, screenshots på mobil og pc, verifikation og commit.
