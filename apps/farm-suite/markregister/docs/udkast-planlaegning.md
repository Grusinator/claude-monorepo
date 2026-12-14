# Udkast: planlægningen som én proces (P10)

**Status: udkast fra Claude 2026-12-09, ikke godkendt. Intet er bygget.**

## Problemet i dag

Plan har 11 faner: Kort, Sæsonplan, Skabeloner, Årshjul, Sædskifte, Kvælstof, Behov, Markplan, Udskrift,
Tegn og ret og Markår. Scenarier og Optimering ligger desuden uden for menuen. Beslutninger om afgrøde,
kvælstof, økonomi og sædskifte træffes på fem forskellige sider, og ingen af dem viser alle konsekvenserne
på én gang. Der er ingen rækkefølge og intet sted, hvor man kan se, hvor langt man er nået.

## Forslaget: fem trin, i den rækkefølge beslutningerne afhænger af hinanden

Plan får én side, **Plan 2027**, med de fem trin som en trinlinje øverst. Hvert trin viser enten
"klar" eller hvad der mangler. Man kan altid gå tilbage. Retter man noget i et tidligere trin, markeres de
senere trin "skal tjekkes igen", og de bliver ikke slettet.

| Trin | Beslutning | Bygger på | Sider i dag, der samles her |
|---|---|---|---|
| 1. Marker | Hvilke marker er med i året, og deres grænser (opdel, saml, ret) | SGAV, Tegn og ret | Markår, Tegn og ret |
| 2. Markfakta | Pr. mark: kan vandes ja/nej, jordtype, forfrugt (de fleste er hentet automatisk) | Markdata | (nyt: en kort tjekliste) |
| 3. Afgrøder og kvælstof | Afgrøde, efterafgrøde, vanding og kg N pr. mark. Regnskabet skal gå op | priser, kurver, kvote | Markplan, Kvælstof, Sædskifte, Scenarier, Optimering |
| 4. Markplan pr. mark | Kørslerne pr. mark, lavet ud fra skabeloner og derefter tilpasset | skabeloner, maskiner | Sæsonplan, Årshjul, Skabeloner |
| 5. Behov og udskrift | Indkøb (udsæd, gødning, midler), timer og udskrift | trin 4 | Behov, Udskrift |

**Trin 3 er hjertet.** Når det er godkendt, laver trin 4 automatisk alle kørsler ud fra skabelonerne.
Man retter derefter kun undtagelserne.

### Trin 3: planlægningsbordet

Én tabel med en række pr. mark og et kort ved siden af. Alt, man ændrer, regnes om med det samme, og
ingenting gemmes i planen, før man trykker "Gem som plan". Bordet er altså et scenarie, og Scenarier og
Optimering forsvinder som egne sider.

- **Kolonner:** mark, ha, afgrøde, efterafgrøde, vanding (kun hvis marken kan vandes), kg N/ha,
  forventet udbytte, dækningsbidrag (DB) pr. ha, timer og point i sædskiftet.
- **Bunden af tabellen** viser hele bedriften: DB i alt, kvælstof brugt mod kvoten, timer i alt pr. måned
  (mest arbejde i april og august) og antallet af sædskifteadvarsler.
- **Byt:** træk en afgrøde fra én mark over på en anden, eller vælg "Byt med …". Ændringen i DB, kvælstof og
  timer vises som + og − ud for hver række, til man gemmer eller fortryder.
- **Forslag:** knappen "Foreslå plan" kører den beregner, der allerede findes (optimeringen). Forslaget vises
  som ændringer, man kan tage enkeltvis, ikke som en ny plan.
- **Klik på en mark** for at åbne et panel med kvælstofkurven for afgrøden på marken. En skyder flytter
  kg N/ha. Kurven viser tre punkter: normen, det økonomiske optimum og det valgte, med udbytte og DB ved hver.
  Kvoten for hele bedriften opdateres med det samme.
- **Godkend afgrøder og kvælstof** låser trin 3 som "klar" og åbner trin 4.

### Trin 4: markplan ud fra skabeloner

- Hver afgrøde har en skabelon (se listen nedenfor). Ved godkendelse laves kørslerne for alle marker på én
  gang: gødning med det valgte antal kg N, udsæd, datoer og maskine.
- **Vanding:** udbyttet regnes med optimal vanding på alle marker med flaget "kan vandes". Skabelonens
  vandingstrin kommer kun med på de marker.
- Timer og maskinomkostning regnes ud fra **ha/time pr. maskine** (se Data). Derfor kan man allerede i
  trin 3 se, hvor mange timer planen kræver.

## Data, der skal være klar for alle afgrøder, vi arbejder med

1. **Afsætningspris** pr. afgrøde. Den findes i dag (egen pris, ellers Danmarks Statistik). Et tjek viser,
   hvilke afgrøder der mangler en pris.
2. **Kvælstofrespons** pr. afgrøde. Den er ikke lineær: hvert ekstra kg N giver mindre end det forrige.
   Udkastet bruger en Mitscherlich-kurve:
   `udbytte(N) = Y0 + (Ymax − Y0) × (1 − e^(−N/k))`.
   Det betyder, at udbyttet stiger hurtigt i starten og flader ud. k afgør, hvor hurtigt det flader ud.
   Kurverne er tilpasset, så det økonomiske optimum ved normudvalgets prisforhold ligger tæt på normen,
   ligesom i dag. Tallene er **antagede** (fiktive, men realistiske), står på Viden → Antagelser og kan rettes:

   | Afgrøde | Y0 (0 N) | Ymax | k | Udbytte ved normen (ca.) | Enhed |
   |---|---|---|---|---|---|
   | Vinterhvede | 45 | 95 | 90 | 88 ved 180 kg N | hkg/ha |
   | Vinterbyg | 40 | 80 | 70 | 76 ved 160 | hkg/ha |
   | Vinterrug | 40 | 80 | 70 | 75 ved 150 | hkg/ha |
   | Triticale | 40 | 75 | 70 | 71 ved 150 | hkg/ha |
   | Vårbyg | 35 | 70 | 60 | 66 ved 130 | hkg/ha |
   | Havre | 35 | 65 | 55 | 61 ved 110 | hkg/ha |
   | Vårhvede | 35 | 70 | 65 | 66 ved 140 | hkg/ha |
   | Vinterraps | 15 | 45 | 80 | 42 ved 190 | hkg/ha |
   | Majs (helsæd) | 80 | 140 | 70 | 133 ved 150 | hkg ts/ha |
   | Kløvergræs | 70 | 90 | 80 | 83 ved 80 | hkg ts/ha |
   | Hestebønner, ærter | 45 / 40 | samme | – | intet N | hkg/ha |
   | Brak | 0 | 0 | – | intet N | – |

   Tallene gælder for en middelmark. Udbyttemodellen, der allerede findes, ganger dem med faktorer for
   jordtype, forfrugt og markens egen historik. På marker uden vanding på sandjord ganges med lovens forhold
   mellem udbytte med og uden vanding.
3. **ha/time pr. maskine:** et felt "effektiv kapacitet (ha/time)" på hver maskine. Det er det, man faktisk
   når, inklusive vendinger og påfyldning. Er feltet tomt, regnes det som i dag ud fra bredde × fart × 0,7.
   Timer pr. kørsel bliver areal ÷ ha/time.

## Skabeloner, der skal laves (standard, konventionel og økologisk)

Der findes i dag: vinterhvede, vårbyg, hestebønner og majs. Nye: vinterbyg, vinterrug, triticale, havre,
vårhvede, vinterraps, ærter, kløvergræs (udlæg og slæt) og brak.

- **Brak:** én slåning om året, i perioden 1/8–31/8. Ingen gødning, ingen jordbearbejdning.
- **Vanding** er med i alle skabeloner for afgrøder, der vandes, og kommer kun på marker med "kan vandes".
- Hver skabelon har gødning (dosis = trin 3's kg N/ha), jordbearbejdning, såning, strigling efter behov og
  høst med periode og maskintype.

## Uden for dette udkast

Kartofler, sukkerroer og grønsager. Rigtige forsøgsdata til kurverne (de kan komme senere og erstatte de
antagede tal). Planlægning over flere år (sædskiftet ses kun som advarsler ét år ad gangen).

## Spørgsmål til PO

1. Er de fem trin den rigtige rækkefølge? Mangler der et trin, fx "indkøb og priser" før trin 3?
2. Må Scenarier og Optimering forsvinde som egne sider og kun leve i planlægningsbordet?
3. Hvilke afgrøder arbejder I med? Listen ovenfor er mit gæt på de klassiske.
4. Skal "Godkend" låse noget, eller bare vise "klar"? Mit forslag: bare vise "klar".
5. Brak: er én slåning i august rigtig for jer, eller er det en anden periode?
6. Den effektive ha/time: kender du tallene for dine egne maskiner, eller skal jeg foreslå tal for den
   gamle IH og redskaberne?
