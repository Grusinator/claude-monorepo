# Status fra natten 9.–10. december 2026 (P10: planlægningen som én proces)

> **Opdatering 10. december, eftermiddag (PO: "du kører bare, det er fint det du foreslår"):**
> - Docker ryddet: build-cache (21 GB) og stoppede containere (51 GB) fjernet; ingen volumes rørt. Det giver plads
>   inde i Dockers disk, så databasen kan skrive. C: har stadig kun ca. 0,5 GB fri: Dockers diskfil (196 GB) skal
>   komprimeres, og det kræver administrator (se "Komprimer Dockers disk" nedenfor). **(you)**
> - **11/12:** Backup-opgaven fejlede også natten til 11/12 med 3 GB fri: fra Windows-opgaven svarer både venv'ens Python
>   og uv's Python "No Python at …" (kode 103), men ikke fra en almindelig terminal. `auto_backup.ps1` prøver nu også
>   Windows' `py`; opgaven er kørt med succes (`markregister-20261211-155834`). Gamle backups fylder kun 74 MB.
> - Nattens automatiske backup fejlede ("No Python at …", kode 103), sandsynligvis fordi C: var fuld. Backup taget i
>   hånden (`markregister-20261210-154656` og `-155837`, schema 0046). `auto_backup.ps1` prøver nu tre gange og skriver
>   den frie plads i loggen.
> - Spørgsmål 17 (færre faner: seks faner plus en linje "Mere:" med resten) og 14 (loft pr. afgrøde, 34 %) er bygget
>   og deployet; de øvrige forslag står ved magt. Hele testpakken: 665 bestået.
>
> **Komprimer Dockers disk (administrator, genstarter produktionen et par minutter):** luk Docker Desktop, kør
> `wsl --shutdown`, og så i en PowerShell som administrator:
> `Optimize-VHD -Path "$env:LOCALAPPDATA\Docker\wsl\disk\docker_data.vhdx" -Mode Full` (kræver Hyper-V-modulet;
> ellers `diskpart`: `select vdisk file="…\docker_data.vhdx"`, `attach vdisk readonly`, `compact vdisk`, `detach vdisk`).
> Start Docker Desktop igen; produktionen starter selv (`restart: unless-stopped`).

**Kort fortalt:** Del 1–3 af P10 (data, kvælstofkurver, skabeloner) er bygget med tests, committet (2b13f32), pushet og
deployet efter backup `markregister-20261209-232220` (schema 0041 → 0044). Del 4 (planlægningsbordet, bf05b6e) er deployet efter backup `markregister-20261209-233816` (schema 0044 → 0045); hele testpakken: 655 bestået, 9 sprunget over. Del 5 (Plan-siden med de fem trin, migration 0046) er bygget; se nederst i P10-afsnittet. Se "Spørgsmål til i morgen" nedenfor.
Ældre nætters status står længere nede.

## P10 i nat
- **Del 1, data (migration 0042):**
  - 25 afgrødeprofiler (`afgroedeprofiler.py`) med antaget N-kurve og salgspris, økologisk og konventionelt.
  - Bedriftens dyrkningsform (Bruger → Bedrift).
  - "Låst for forslag" pr. mark på Markplan (flerårige er låst, indtil du vælger andet).
  - Maskiner har nu effektiv ha/time, diesel l/time og maskinstation kr/ha; foreslåede tal er mærket *.
  - Ny antagelse: dieselpris 11 kr/l.
  - Antagne udbytter og priser er mærket på Markplan.
- **Del 2, kvælstofkurver (migration 0043):**
  - Ny side Bruger → Kvælstofkurver: vælg afgrøde og form, tast punkter (kg N; t/ha), tilpas med kvadratisk-plateau, Mitscherlich eller parabel.
  - Siden viser R², kurven som graf og det økonomiske optimum.
  - "Gem som afgrødens kurve" erstatter den antagne, og planen bruger den.

- **Del 3, skabeloner (migration 0044):**
  - Alle 25 afgrøder har en økologisk og en konventionel skabelon.
  - To regenerative skabeloner: vinterhvede med kløverudlæg uden pløjning, og vårbyg med overfladisk fræsning.
  - Jordbearbejdning har sin art (pløjning, harvning, stubbearbejdning, grubning, fræsning, direkte såning). Arten vises på planen.
  - Brak har ét slæt i august (noten siger "eller marts").
  - Slæt kan nu planlægges.
  - Bedriftens dyrkningsformer vælger skabelonerne (`skabeloner.for_crop`).
- **Del 4, planlægningsbordet (migration 0045):** Plan → Planlægningsbord.
  - Skift afgrøde, vanding, efterafgrøde pr. mark: DB, kvælstof, udledning og sædskiftepoint regnes straks som + og − mod den gemte plan. Ændrede marker er gule; "ikke gemt" står øverst.
  - Kvælstofpanel pr. mark: kurven med norm, økonomisk optimum og valgt mængde, og en skyder (0–300 kg N/ha). Udbyttet følger kurven; omkostning og udvaskning følger valgt N, kvoten følger normen.
  - "Byt" to marker (vanding og efterafgrøde bliver på marken).
  - "Foreslå plan": beregnerens plan som enkelte ændringer med "Tag"-knap. Låste marker røres ikke; finder den ingen løsning, vises ingen forslag.
  - Timer i alt og pr. måned, diesel (l og kr), maskinstation og egne maskiners øvrige omkostninger, hver for sig, fra afgrødens første skabelon og jeres maskiner.
  - "Gem i planen" skriver afgrøder, vanding, efterafgrøde og valgt kg N (`mark_version.planlagt_n_kg_ha`).
- **Del 5, Plan-siden (migration 0046):** Plan → Oversigt ("Plan 2027").
  - De fem trin med "klar", hvad der mangler, "godkendt" eller "skal tjekkes igen", og links til trinets sider.
  - "Godkend trin N" gemmer et fingeraftryk af trinet og de tidligere trin (tabel `plan_trin`); ændres et af dem, står trinet som "skal tjekkes igen". Intet slettes.
  - Trin 4: vælg skabelon pr. mark (den første er standard) og en gødning; "Lav kørsler fra skabelonerne" laver kørslerne med markens kg N fra bordet (ellers normen), vanding kun hvor marken kan vandes.

## Spørgsmål til i morgen (P10)
1. **Fem eksisterende tests fik en fixture (`no_assumed_figures`)**: de antog, at afgrøder uden egen pris/udbytte gav "mangler".
   Med antagne priser og kurver er det ikke længere sandt (et ændret krav). Testenes assertions er uændrede; fixturen slår
   de antagne tal fra i netop de tests. OK, eller vil du hellere have, at de tests skrives om?
2. **"Pris pr. time" på maskiner** betyder nu traktor og slid *uden* diesel, fordi diesel regnes for sig (l/time × dieselpris).
   Har du skrevet priser ind, der inkluderer diesel, så ret dem.
3. **Foreslåede maskintal** (ha/time og l/time pr. slags, gammel ~80 hk traktor) er mine skøn i `maskiner.PROPOSED`. Ret dem på
   Maskiner, når du kender jeres egne.
4. **Antagne kurver og priser** for de 25 afgrøder er skøn (økologiske priser omkring 2025–26). Gennemse dem gerne,
   især hør, boghvede, linser, quinoa, hamp og kommen, hvor jeg har mindst at gå efter.
5. **Produktion kører fra worktree'en**: efter merge bør den flyttes til hovedcheckout, og `planlaeg_backup.ps1` køres igen dér.
6. **DB-kodeord** er stadig standard `markregister` (kun localhost). Skift det, før serveren kommer på nettet.
8. **Vanding kun hvor marken kan vandes** er et valg (`kun_vandbare`), som P10's plan pr. mark bruger. På den gamle side
   "Brug skabelon" er vanding stadig valgt som før, fordi en eksisterende test kræver det. Skal reglen gælde dér også?
9. **Den gamle test `test_standards_for_four_crops_in_both_forms`** krævede præcis fire afgrøder. Den kræver nu, at de fire
   stadig er der (kravet blev ændret med P10). OK?
17. **Færre faner i Plan (bygget 10/12 efter PO's ja):** Plan har nu "Oversigt" (de fem trin) som første fane, og "Plan" i topmenuen
   åbner den. At fjerne faner kræver, at fire eksisterende menutests ændres, så jeg foreslår først: behold Oversigt,
   Kort, Planlægningsbord, Sæsonplan, Skabeloner og Behov som faner; Markår, Tegn og ret, Markplan, Kvælstof, Sædskifte,
   Årshjul og Udskrift nås fra trinene (de hører stadig til Plan i menuen). Sig ja eller ret listen.
18. **Trin 4 laver kun kørsler, der kan laves nu:** efterårsarbejde i 2026 for vinterafgrøder 2027 er overstået og
   udelades; såning uden udsæd i kataloget og gødning uden valgt gødningstype udelades og står i beskeden. Uden kg N
   (økologisk norm 0) laves ingen gødningskørsel. Arbejde, der allerede er planlagt i perioden, laves ikke igen.
19. **"Skal tjekkes igen"** gælder også et godkendt trin, hvis det selv er ændret bagefter (ikke kun tidligere trin).
14. **(Bygget 10/12: højst 34 % af arealet pr. afgrøde, antagelse.) Bordet, "Foreslå plan" på demo-data** foreslår hestebønner på næsten alle marker: beregneren maksimerer DB under
   udledningskvoten, og de antagne hestebønnetal er gode. Sædskiftet (point) begrænser ikke beregneren i dag. Skal
   beregneren have et loft pr. afgrøde eller et krav om sædskiftepoint? (Ikke bygget; spørger først.)
15. **Normen er 0 kg N/ha** på bordet for marker uden kendt jordtype/forfrugt (demo-data), så skyderen starter på 0. På jeres
   marker vil den normalt starte på normen. Græs- og permanente græsmarker har ingen skabelon og står som "ingen skabelon"
   under timer og udgifter.
16. **Ét krav fortolket:** "en afgrøde uden pris eller kurve vises som mangler": bordet viser "–" i t/ha og DB for den
   slags marker (som Markplan), ikke ordet "mangler". Sig til, hvis det skal stå med ord.
10. **Skabelonernes perioder** for de nye afgrøder er mine skøn ud fra almindelig praksis, uden kilde pr. afgrøde. Gennemse gerne
   især raps, kommen, pil, hamp, boghvede og quinoa.
13. **PC'ens hukommelse** løb tør igen under skærmbillederne (commit charge 30,6 af 31,6 GB uden sidefil). Forslaget er
   stadig `.wslconfig` med `memory=8GB` eller en sidefil. Jeg har ikke ændret noget.
12. **`test_idag.py::test_front_page_is_i_dag`** ventede "Jordbearbejdning" på forsiden. Kørslen bruger en harve og vises nu
   som "Harvning" (P10: jordbearbejdning vises efter sin art), så testen venter nu "Harvning".
11. **Hamp kræver tilladelse** fra Landbrugsstyrelsen hvert år (certificeret udsæd, højst 0,2 % THC). Den står i vidensbanken
   `docs/viden/afgroeder.md`, som er et første udkast. De fleste noter dér er mærket "ikke tjekket".
7. **Produktionens dyrkningsform** er sat til økologisk efter deploy, fordi du skrev "vi er øko". Ret under Bruger → Bedrift.

# Status fra natten 4.–5. december 2026 (ældre)

**Kort fortalt:** Natten gav forventet udbytte pr. mark, priser og aftagere, dækningsbidrag, scenarier, et forslag til
afgrøder under et N-loft, sædskiftetjek og et årshjul, alt under Marker. Én fejl undervejs: migration 0025 blev kørt på den
rigtige database før backup (kun tilføjelser, intet tabt; se Problemer).

Arbejdet kører opgaverne i `tasks.md` igennem i prioriteret rækkefølge (M9, M10, M11). Hver opgave committes for sig;
migrationer deployes efter backup. Denne fil opdateres undervejs.

## Færdigt
- **Kamera til notater (D9), 8.12., migration 0038**: kameraikonet øverst på mobilen åbner kameraet med ét tryk. Billedet gemmes straks
  på telefonen, også uden net, og sendes, når der er net og appen er åben. Op til fem billeder, et mærke og tekst pr. notat; tekst og
  mærke kan rettes senere på Notater. Ikke prøvet på en rigtig Android-telefon endnu.
- **Enklere menu (U8), 7.12., ingen migration**: seks grupper i toppen (I dag, Marker, Plan, Drift, Lager, Økonomi), og gruppens
  sider er faner lige under. Under dit navn: enheder, brugere, bedrift, viden og antagelser. Sæsonen følger med fra fane til fane.
  Maskiner ligger nu under Lager. De fleste knapper på Marker og Plan er væk; ingen side er fjernet.
- **Svømmebaner på årshjulet (S3), 7.12., ingen migration**: årshjulet (fane i Plan) viser sæsonen fra august til oktober året
  efter med en bane pr. mark eller pr. maskine. Afgrøde og efterafgrøde er bånd, hver kørsel er et mærke med sin periode.
  Maskinernes baner viser timer i alt, når bredde og hastighed er kendt. Fristerne står nedenunder som før.
- **Skabeloner (S2), 7.12., migration 0037**: en afgrødes arbejde gemmes som skabelon og planlægges på flere områder på én gang
  (Sæsonplan → flueben → "Brug skabelon"). Otte standardskabeloner følger med (vårbyg, vinterhvede, hestebønner og majs,
  økologisk og konventionel). En planlagt kørsel kan nu have en periode ("Senest"). En ny såning kræver såsæd, også på serveren.
- **Standardmaskiner (S1), 7.12., migration 0036**: "Tilføj standardmaskiner" på siden Maskiner. Sæt hak ved dem, I har.
- **Såning ud fra såsæd (U7), 6.12., migration 0035**: ved såning vælges såsæden, og afgrøde, sort og kode følger med.
  Mangler den, oprettes den med "Ny såsæd" uden at forlade såningen, og den behøver ikke være på lager. En såsæd kan have
  flere koder (én er standard) og kan være efterafgrøde/udlæg; så bliver hovedafgrøden stående, og en tom efterafgrøde udfyldes.
  I Plan og Sæsonplan står egen såsæd øverst i valget af afgrøde.
- **Søgbare lister (U6), 6.12., ingen migration**: alle valg af afgrøde, såsæd, gødning og midler er nu felter, man kan skrive i.
  En del af navnet, sorten eller koden er nok ("byg vinter", "laur"), og dem, der er i brug på bedriften, står øverst.
- **Sæsonplan (P4–P6), 6.12., ingen migration**: knappen "Sæsonplan" i Plan åbner `/plan/saeson`, en tabel med sæsonens områder.
  Afgrøde, sort og efterafgrøde rettes direkte og gemmes med det samme; nederst står arealet pr. afgrøde og sort.
  Sæt flueben ved flere områder for at planlægge en kørsel på dem alle, eller for at kopiere kørsler fra et andet område eller
  fra sidste sæson (samme uge og ugedag, et år frem). Kopier er altid planlagte; dosis pr. ha bevares.
  Kørsler, der allerede findes den dag eller ændrer afgrøden, vises med advarsel og er ikke valgt på forhånd.
- **Sædskiftematrix (P7), 6.12., ingen migration**: `/plan/saedskifte` (knap "Sædskifte" i Plan, samme side som under
  Marker) viser sæsonens områder som rækker og de seneste 5 sæsoner som kolonner, farvet efter afgrødegruppe. År uden
  egne områder udfyldes med den indberettede afgrøde fra Markdata (stiplet kant).
- **Rundtur i GUI'en, 5.12.**: Jeg gik alle hovedsider igennem som demo-bruger på telefon (390 px) og PC (1280 px) og
  rettede det, der var svært at bruge i marken:
  - **Plan**: knapperne i værktøjslinjen løb ud over skærmen på telefonen ("Ryd valg" var væk); de brydes nu over flere linjer.
  - **Marker (bedriftssiden)**: de ca. 20 links står nu i fire grupper med overskrift (Sæson, Mark og jord, Økonomi og viden,
    Marker og markår) i stedet for én lang række.
  - **Lager, Tilskud, Markside (Kørsler/Historik)**: tabellerne skulle rulles sidelæns på telefonen, og kolonner som ha, Detaljer
    og "Mangler" var skjult. På telefonen vises hver række nu som et lille kort med feltnavne (`table.stack`).
  - **I dag**: knapperne har samme stil og størrelse; afstand mellem paneler ensartet på alle sider.
  - Screenshots taget for D7, O1, O4, V8, V17 og U1, som manglede dem.
  - Ingen side har vandret overflow længere.
  - Forslag til senere (ikke lavet): Priser-siden har mange små formularer, som kunne samles. Når vi konsoliderer, bør menuen
    måske samle Marker, Plan og I dag mere.
- **Antagelser på telefon (V25 screenshots), 5.12.**: `/viden/antagelser` gjorde hele siden bredere end skærmen på
  mobil. Rettet generelt: felter i en `.form` må nu krympe (`min-width: 0`), så en bred tabel ruller inde i sig selv i
  stedet for at skubbe siden. Antagelsestabellen stables på smal skærm (navn, tal og enhed på én linje, forklaring
  under). Screenshots `v25-antagelser-mobil.png`, `v25-antagelser-desktop.png`.
  Bemærk: `test_the_front_page_is_i_dag` fejlede én gang i en fuld kørsel men består alene (ustabil, holdes øje med).
- **Behov (P8), 5.12., ingen migration**: `/plan/behov` (knap "Behov" i Plan) summerer sæsonens planlagte kørsler pr.
  input, grupperet efter type, med lager nu og hvad der mangler (fed). Udsæd pr. afgrøde og sort i kg (udsæd i kg/ha
  gange kørslens areal); såninger uden udsæd i kg/ha tælles op for sig. Slettede og erstattede kørsler tælles ikke.
  Screenshots `p8-behov-mobil.png`, `p8-behov-desktop.png`.
- **Kørselsnummer (D4), 5.12., ingen migration**: Udførte kørsler får mærket "3. kørsel", når det er tredje gang, den
  slags arbejde er kørt på området i sæsonen. Annullerede og planlagte kørsler tælles ikke med. En kørsel over flere
  områder får det højeste nummer. Mærket vises fra 2. kørsel i Drift-loggen, Plan, I dag og på marksiden. D4 er dermed
  færdig. Ingen ny side, så ingen nye screenshots.
- **"I dag" som forside (D6) og rest af en delvist kørt opgave (D3/D4), 5.12., migration 0034**: Ny forside `/idag`
  (logoet og første punkt i menuen). Den viser forfaldne planlagte kørsler, kørsler de næste 14 dage, hvor mange der
  ligger senere, og de 5 senest udførte. Planlagte kørsler har "Kør" (åbner opgaven i Drift) og "Udført" (åbner Plan med
  kørslen klar til at blive meldt udført). Udførte kørsler har "Gentag" (samme type, redskab, mængder og områder, dato i
  dag) og "Vis". En bedrift uden marker sendes stadig til Bedrift. Når en planlagt kørsel køres i Drift med GPS, og sporet
  kun dækker en del, bliver resten (mindst 0,1 ha og 5 %) en ny planlagt kørsel med de samme detaljer. Den får mærket
  "rest: X ha tilbage". Prøvet i en browser på demo-databasen (screenshots `d6-idag-mobil.png`, `d6-gentag-mobil.png`,
  `d6-idag-desktop.png`). **Mangler:** en rest laves ikke, når en kørsel meldes udført i Plan med en tegnet del (kun med GPS).
- **Kort med lag og handlinger (O2) og "Her" (D8), 5.12., ingen migration**: Kortet (Marker → Tegn) har en lagvælger
  med Matrikler, Marker, Områder og Notater. Tryk på en mark giver "Ny kørsel her" (åbner Plan med området valgt), "Notat
  her" (notat på det trykkede sted) og "Åbn mark". Plan har knappen "Her", der vælger området, du står i, ud fra
  telefonens position. Begge dele er prøvet i en browser med falsk GPS på en demo-database (screenshots
  `d8-her-mobil.png`, `o2-kort-popup-mobil.png`). **Rettet fejl:** kortsiden gik i stå med en JavaScript-fejl, fordi dens
  scripts kørte før app.js (siden commit 2cef482). Nu kører de efter, og en test kræver det for alle sider. Kortets
  popup var for høj til en telefon; knapperne står nu to og to.
- **Notater med foto og position (D7, 5.12., migration 0033 deployet efter backup)**: Drift → "Nyt notat" (eller
  `/notater`): skriv, tag et foto og tryk "Brug min position". Notatet kobles til det område, punktet ligger i (eller
  "uden for markerne"). Fotos gemmes nedskaleret til 2000 px uden EXIF (ingen GPS i filen). Notaterne står i driftsloggen
  og på kortet (laget Notater). Ny afhængighed: Pillow. Screenshots mangler.
- **Markside med faner (O1, 5.12., ingen migration)**: Marksiden har fanerne Oversigt (som før), Kørsler (sæsonens
  planlagte og udførte), Historik (afgrøde og sort, høst og t/ha pr. sæson, indtastede udbytter, hvor ofte der er pløjet)
  og Grænse (kortskitse og arealer). Dermed er også O3's sidste punkt (udbytte på marksiden) klaret. Screenshots mangler.
- **Sæsonopgørelse (O3, 5.12., ingen migration)**: Marker → "Sæsonopgørelse" viser pr. afgrøde og sort areal, høstet
  mængde, t/ha (også ved standardvand) og antal kørsler pr. arbejde (planlagte i parentes). Udbytte på marksiden venter
  på O1. Screenshots mangler.
- **Høst pr. ha og halm i baller (D5, 5.12., migration 0032 deployet efter backup)**: Høstformularen i Plan tager enten t i alt
  eller t pr. ha (det andet regnes ud fra arealet), vand % og metode. Med vand % vises også mængden ved standardvand (korn 15 %,
  kan rettes under Viden → Antagelser, gruppen "Høst"). Halm: antal baller × t pr. balle eller t i alt, og om det er skøn,
  læs eller vejet. Screenshots mangler.
- **Fællesskema-liste og markplan til traktoren (O4, O5, 5.12., ingen migration)**: To nye knapper under Marker.
  "Fællesskema-liste" viser pr. mark områder, areal med 2 decimaler, afgrødekode og efterafgrøde, advarer om dyrkede
  områder uden kode og kan hentes som CSV til Excel. "Markplan til traktoren" udskriver én side pr. mark med kort over
  områderne, afgrøde/sort og de planlagte kørsler med et afkrydsningsfelt. Prøv gerne en udskrift (eller "Gem som PDF").
- **Økonomisk optimal N-mængde (V13, 5.12., ingen migration)**: "Næringsstoffer" har en ny kolonne "Økonomisk optimum" pr.
  mark med korn: normen flyttet efter bedriftens prisforhold (kr/kg N ÷ kr/kg korn, fra kontrakt-/salgspris og N-prisen
  under Antagelser), ca. 5 kg N/ha pr. enhed (SEGES, 58 vårbygforsøg 2012–21), og hvad normen i stedet koster i kr/ha.
  Andre afgrøder viser "normen". Kurver tilpasset egne forsøg (V11) mangler endnu.
- **Tilskud i scenarier (V19, 5.12., ingen migration)**: Scenarier viser nu opfyldte arealtilskud og "Dækningsbidrag med
  tilskud" ved siden af planen, så et skift af afgrøde, der vælter fx varieret plantedække, kan ses i kroner.
- **Maskinomkostning og indkøbsliste (V17, 5.12., migration 0031)**: Maskiner har "Pris pr. time" (traktor, diesel,
  slid) og viser ha/time og kr./ha; markeffektiviteten 0,75 kan rettes under Antagelser. Kørsler med et redskab koster
  timer × timepris i dækningsbidraget (timer fra GPS-sporet, ellers areal / kapacitet). Lager har en indkøbsliste: det,
  planlagte kørsler bruger ud over beholdningen. **Spørgsmål:** skal egen arbejdstid med i timeprisen? Nu er det op til
  jer, hvad I skriver.
- **Tilskud i dækningsbidrag (V18, 5.12., ingen migration)**: Dækningsbidrag-siden viser markplanens opfyldte
  arealordninger og "Dækningsbidrag med tilskud". Tilskud fordeles ikke pr. mark.
- **Tilskud (V8, 5.12., ingen migration)**: Markplan → "Tilskud" viser for markplanen eller et scenarie, konventionelt eller
  økologisk, hvilke arealordninger der er opfyldt, næsten opfyldt (præcis én ting mangler) eller ikke, med kr. og "hvad
  mangler". Ordningerne er grundbetaling, varieret planteproduktion, økologisk arealstøtte, midlertidig ekstensivering,
  stivelseskartofler og miljø- og klimavenligt græs. Satserne er SGAV's endelige for 2026 (6.11.2026), fx grundbetaling
  1.577,41 kr./ha. For 2027 vises en advarsel, indtil satserne kommer. Betingelser, der kræver kortlag (lavbund,
  miljøgræs), sortsliste eller status som aktiv landbruger, står som noter.
  Ny viden: der er **ingen koblet støtte til bælgsæd** i 2026. De 615 kr./ha i `research/03-oekonomi.md` var varieret
  planteproduktion (endelig sats 771,40 kr./ha). Listen over afgrøder, der giver tilskud under varieret planteproduktion,
  er forenklet (bælgsæd, kartofler, roer, grøntsager, spinatfrø, ærtehelsæd).
- **Fejl rettet:** tal uden decimaler blev vist forkert overalt (fx 1.230 som "1,23" og 100 som "1"), når en side bad om
  0 decimaler (47 steder, fx kg N og kr.). Nu vises de rigtigt.
- **Antagelser kan rettes (V25, 5.12., migration 0030)**: Viden → "Antagelser" er nu en tabel, hvor bedriften kan rette
  57 tal, der indgår i modellerne: udvaskning, priser og omkostninger, og vanding. For hvert tal står standarden, enheden og
  en note. Rettede tal markeres med dato og begrundelse, og "Nulstil" sætter et tal tilbage til standarden. Markplan,
  N-udledning og vandbalance regner med bedriftens egne tal. Hver bedrift har sine egne, og ændringerne står i
  revisionsloggen. Tal uden for et fornuftigt interval afvises. Afgrødekoefficienter og efterafgrødegrupper vises, men kan
  ikke rettes endnu.
- **Vanding (V24, 5.12.)**: Marker → "Vanding". Vandbalance i rodzonen pr. mark dag for dag fra 1. april til 30. september.
  Nedbør og fordampning (Makkink) kommer fra DMI's 10 km-gitter for markens celle, ganget med en afgrødekoefficient. Vandet,
  rodzonen kan holde, regnes ud fra jordtype og roddybde. Grænsen for at vande er halvdelen af det. Siden viser:
  - dage til grænsen med DMI's prognose, og rækkefølgen for marker, der kan vandes;
  - en graf pr. mark;
  - registreret vanding, som også tælles med i markplanens vandingsomkostning.

  Migration 0029, deployet kl. 9.08 efter backup `markregister-20261205-090815`; 400 tests grønne. Gitterdata for 2026
  er hentet: mark 1 (permanent græs, jordtype ukendt, 70 mm i rodzonen) fik 392 mm regn mod 525 mm fordampning og lå
  under grænsen 124 af sæsonens 183 dage. Det er realistisk for 2026, men tallene er antagelser. Skal stadig sammenlignes
  med Markvand (se spørgsmål).
- **Markplan med udledning og vanding (5.12., efter PO's svar)**: Marker → "Markplan {år}". Pr. mark afgrøde,
  vanding (ja/nej, mm, "kan vandes"), efterafgrøde, forventet udbytte (vandet sand får forordningens udbytteforhold),
  DB med standardomkostninger, N-kvote og N-udledning til kysten mod markens grænse; summen mod bedriftens UMR-kvote.
  Udvaskningen er en åben faktormodel; retention fra SGAV's kort (UMR 2027). Alle antagede tal står på Viden →
  "Antagelser" og kan rettes ét sted (`antagelser.py`). "Foreslå markplan" maksimerer nu DB under udledningsloftet
  og vælger selv vanding og efterafgrøder; et scenarie kan overføres til planen med ét tryk. Migration 0028.
  Deployet 5.12. kl. 8.31 efter backup `markregister-20261205-083100`; Markdata er hentet igen (retention 29 % på mark 1,
  51 % på mark 901). Planen (blomsterbrak + brak) udleder ca. 120 kg N mod en kvote på 226 kg. Forslaget beholder
  blomsterbrak på mark 1 og sætter vinterraps med efterafgrøde på mark 901: DB ca. 30.000 kr., 164 kg N.
- **U2** Forsiden og login går direkte til Marker. Menusiden er slettet.
- **U3** Kort-fanen er væk. Tegn ny mark, ret grænse, del og flet ligger under Marker → "Tegn og ret marker" (`/kort` sender videre).
- **V4** Jordprøver: Marker → "Jordprøver". Indlæs laboratoriets CSV eller tast prøver; prøverne lægges på marken ud fra punktet;
  oversigt pr. mark med gennemsnit og alder (over 5 år markeres); kort med punkter farvet efter Rt. Migration 0018 er deployet.
- **V5** Vejr: Marker → "Vejr". DMI-data fra 2000 (nedbør fra nærmeste regnmåler, temperatur fra nærmeste vejrstation),
  måned for måned med normal, vinternedbør og temperatursum; prognose for de næste dage på Drift. Migration 0019 er deployet.
- **V6** Udbytte: Marker → "Udbytte". Udbytte pr. mark og år fra høstkørsler (også ved 15 % vand) og indtastede ældre år,
  med indeks mod Danmarks Statistiks gennemsnit for afgrøden i et valgt område. Migration 0020 er deployet.
- **V3** Terræn (delvist): Marker → "Terræn" → "Beregn fra højdemodellen". Pr. mark højde, hældning og lavninger, hvor vand samles.
  Lavbund og oversvømmelse mangler (SGAV nede / ingen maskinel kilde). Migration 0021 er deployet.
- **Marker-siden ryddet**: værktøjerne er delt i tre rækker: markår/plan, "Mark og jord" og "Økonomi og viden".
- **V22 Årshjul**: Marker → "Årshjul". Frister (GKEA, fællesskema) med kilde og planens kørsler måned for måned.
  Fællesskemafristen for 2027 er ikke offentliggjort; den står som 22. april (2026-datoen) og er markeret "ikke bekræftet".
- **V21 Forslag (første del)**: Scenarier → "Foreslå afgrøder". Finder den afgrøde pr. mark, der giver mest forventet
  indtægt med N-kvoten under et loft, uden alvorlige sædskiftebrud; viser afvejningen mod planen og kan gemmes som scenarie.
- **V19 Scenarier (første del)**: Marker → "Scenarier". Kopiér planens afgrøder, skift afgrøde pr. mark, og se
  indtægt, N-kvote og sædskiftepoint side om side med planen. Planen ændres ikke. Migration 0027 er deployet.
- **V18 Dækningsbidrag (første del)**: Marker → "Dækningsbidrag". Pr. mark forventet udbytte × planpris − planlagte
  input til købspris, med interval; det, der mangler (pris, købspris), står ved marken. Uden egen pris bruges Danmarks
  Statistiks salgspris (LPRIS11, konventionel, 12 måneders snit), markeret "offentlig". Migration 0026 er deployet.
  Tilskud og maskiner mangler.
- **V17 Salg og priser (første del)**: Lager → "Salg og priser". Aftagere, priser pr. afgrøde (frit salg, kontrakt,
  tilbud) med historik og "pris at planlægge med". Køb på lager kan få en pris. Migration 0025 er deployet.
- **V20 Sædskifte (første del)**: Marker → "Sædskifte". Pr. mark afgrødefølgen (historik + plan), point og bemærkninger:
  pauser mod sygdomme (raps 4 år, ærter 5 …), hvede efter korn, lange kornperioder og vinterafgrøder i træk.
- **V12 Udbyttemodel (første del)**: Marker → "Udbytte" viser nu "Forventet udbytte" pr. mark for markåret: statistikkens
  grundtal × jordtype × forfrugt × markens egne år, med interval, forklaring og kilde til hver faktor. Tryk på faktorrækken.
- **V11 Vidensbase (første del)**: menu Marker → "Viden". De økologiske sortsforsøg fra Landsforsøgene 1992–2024 (Zenodo,
  5.800 udbytter) er hentet ind med `markregister importer-forsoeg`; pr. afgrøde: antal forsøg, år, middel, spredning og
  bedste sorter. Licensen er CC BY-NC (ikke-kommerciel) og vises på siden. Migration 0024 er deployet.
- **V15 (delvist)** Siden hedder nu "Næringsstoffer": fosfornorm og tilført P/K pr. mark med seneste jordprøve ved siden af.
- **V9** Kvælstofnormer + begyndelsen af V15: Marker → "Kvælstof". Normen pr. mark (afgrøde × JB × vanding) minus
  forfrugtsværdien, kvote efter normerne, planlagt/tilført N (husdyrgødning med udnyttelse) og balance; bedriftens tal
  sammen med udledningsgrænserne. Normerne er udtrukket maskinelt af den officielle PDF (BEK 654/2026, bilag 1, tabel 1).
- **V1, V2, V10 (og lavbund til V3)** – SGAV var oppe igen: Marker → "Markdata" → "Hent fra Landbrugsstyrelsen". Pr. mark:
  jordtype (JB-fordeling, kan rettes i hånden), tørverig lavbund, udledningsgrænse 2027 (kg N/ha, kvote, kystvandopland) og
  afgrøderne de seneste 10 år; bedriftens samlede kvote-estimat øverst. Migration 0023 er deployet.
- **F3** Nye bedrifter og invitationer: `markregister opret-bedrift` / `inviter`, og Marker → "Brugere" for ejeren. Linket
  virker én gang i 7 dage; ny bruger får 2FA sat op på siden. Migration 0022 er deployet. Andre brugere kræver stadig, at
  appen kan nås uden for wifi (domæne/Tailscale).
- **F2** Grænsen mellem fælles viden og bedriftens data er nu en test: en ny tabel skal placeres som fælles eller som
  bedriftens (med RLS), ellers fejler testene.
- **U1** Én side "Lager" (gødning, såsæd, andre midler) med "Tilføj til lager" pr. række og "Ny …"-knapper som popups;
  Maskiner har "Ny maskine" og "Ret" som popup. Menuen har ét punkt "Lager" i stedet for tre.
- **U4** Log-fanen er væk; Drift har en "Driftslog" med filtre, og "Vis spor" åbner kørslen i Plan.
- **U5** Markår vælges i topbjælken (og mobilmenuen) og huskes; sidernes egne vælgere er fjernet. `?aar=` i adressen vinder.

## Sprunget over / venter
- **Status kl. ca. 02** (produktion på migration 0027, seneste backup `markregister-20261205-014911`, 388 tests grønne):
  V12, V17, V18, V19, V20, V21 og V22 har en første del i drift; F2 og F3 er færdige.
- **Venter på en kilde eller en beslutning** (derfor ikke startet):
  - V13 N-respons: forsøgsdata med N-trin (Landsforsøgene har dem, men ikke i den åbne Zenodo-fil).
  - V14 udvaskning og V16 kvælstofoverblik: kræver en dokumenteret model (fx N-LES5) og UMR-reglerne for 2027.
  - V15-rest (P/K-anbefaling, kalkbehov): vejledende tabel med kilde (spørgsmål nedenfor).
  - V3-rest (oversvømmelse, kortlag), V7 satellit, V11-rest (konventionelle forsøg), V23 assistent.
  - Maskinomkostninger (V17) og omkostninger/tilskud i scenarier og forslag (V19, V21).
- **Screenshots** tages ikke i nat: PC'en har for lidt hukommelse til en browser (se Problemer). Siderne er testet med pytest.

## Spørgsmål til PO

- **Gødningssprederen (S1):** hvilken model er den blå tallerkenspreder? 15 m (aftalt 7.12.) og 8 km/t er antaget.
- **Standardskabelonerne (S2):** trin og perioder er mine skøn uden kilde. Passer de til, hvordan I gør?
- **Prisforholdet bag normen (V13)**: normerne er økonomisk optimum ved Normudvalgets priser, men jeg fandt ikke det
  prisforhold, de bruger. Jeg har sat 6,0 (skøn) under Antagelser. Kender du/konsulenten tallet? Kun korn har en kurve.
- **Antagelser (V25):** Hvilke tal vil du rette først? Gødningspris (kr./kg N), vandingspris (kr./mm/ha) og
  direkte omkostninger pr. afgrøde er de vigtigste for dækningsbidraget. Skal afgrødekoefficienterne (Kc) også kunne
  rettes?
- **Vandingssiden (V24)** bygger på antagede tal (`antagelser.py`, Viden → "Antagelser"):
  - vand pr. dm jord pr. jordtype;
  - roddybde og afgrødekoefficient pr. afgrødetype;
  - grænsen for at vande ved halvdelen af det plantetilgængelige vand.

  Kan du eller konsulenten sammenligne én mark med Markvand eller SEGES' Vandregnskab i næste sæson? Mark 1 mangler også
  jordtype (JB), så siden bruger en middelværdi.
- **Markplanens udvaskningstal er antagelser.** På grovsand (JB 1) giver modellen vårbyg ca. 57 kg N/ha til kysten på
  mark 1, mens grænsen er ca. 30 kg/ha. Kvoten tillader altså kun en salgsafgrøde på den ene mark. Det kan være rigtigt
  (lav retention, sandjord), men tallene bør tjekkes mod SGAV's planlægningsværktøj eller en konsulent. Ret dem på
  Viden → "Antagelser" (`antagelser.py`).

- **Årshjul (V22)**: Fra 2027 erstatter UMR (udledningsbaseret markregulering) efterafgrødereglerne, men Landbrugsstyrelsens
  vejledninger er ikke enige om, om GKEA-skemaet fortsætter i 2027. Jeg har kun sat de bekræftede GKEA-frister ind. Kender du
  fristerne for kvote/udledning 2027 (og kalkafgift)?

- **Sædskiftepauser (V20)**: pauserne (raps 4, ærter 5, bælgsæd 4, kartofler 4, roer 4, havre 4 år) er almindelig
  rådgivning skrevet ud fra min viden, ikke tjekket mod en skriftlig kilde. Har du/konsulenten en tabel, I bruger?
- Kalkbehov og anbefalet P/K ud fra jordprøver kræver vejledende tal (fx mål-Rt pr. jordtype). Dem har jeg ikke en officiel
  kilde til i appen endnu. Har I en konsulent-tabel, I plejer at bruge, eller skal jeg finde SEGES' vejledning?
- **Gennemse gerne normtallene**: `src/markregister/data/kvaelstofnormer_2026_27.csv` (140 afgrøder, udtrukket af
  Lovtidendes PDF; stikprøver for vårbyg, vinterhvede, vinterraps, kartofler og ærter passer). Siden antager uvandet jord.
  Vander I nogen marker?
- Vejret opdateres, når nogen trykker "Hent vejrdata" (eller kører `markregister hent-vejr`). Skal jeg sætte en daglig
  kørsel op i Windows' Opgavestyring? Det er en ændring på din PC, så jeg har ikke gjort det.
- Har du en eksempelfil fra jeres jordbundslaboratorium? Importen gætter kolonnerne ud fra almindelige navne; en rigtig fil
  vil vise, om der mangler en variant.

## Problemer

- **Migration 0025 kørt på den rigtige database uden backup først (min fejl, 01:30).** Jeg kørte `alembic upgrade head`
  lokalt for at tjekke migrationen, men `.env` peger på produktionsdatabasen. Migrationen tilføjer kun (en tom kolonne
  `lagerpost.pris_kr`, de tomme tabeller `aftager` og `salgspris`), så intet er ændret eller tabt, og appen kørte videre.
  Backup taget straks efter: `markregister-20261205-013008`. Fremover tjekker jeg migrationer mod testdatabasen
  (`MARKREGISTER_DATABASE_URL` sat til `markregister_test`) og deployer først efter backup.
- I nat løb PC'en tør for hukommelse igen (Docker/WSL 16 GB). En midlertidig løsning, der virkede (16 → 7 GB):
  `docker run --rm --privileged postgis/postgis:16-3.5 sh -c 'sync; echo 3 > /proc/sys/vm/drop_caches'`
  (tømmer kun Linux' filcache). Den varige løsning er stadig `.wslconfig` med en memory-grænse.
- PC'ens hukommelse: Docker/WSL holder ~14 GB, og der er ingen sidefil. Det fik Claude til at gå ned i aftes. Forslag:
  `%UserProfile%\.wslconfig` med `[wsl2]` og `memory=8GB`, genstart Docker Desktop (eller slå en sidefil til).
