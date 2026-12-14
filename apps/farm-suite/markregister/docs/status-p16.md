# P16: Afgrødeplan enklere, vandingsnorm, vandingens pris og kvælstofregnskab (14. december 2026)

## Hvad er bygget

- **Afgrødeplan**:
  - "Gem i planen", "Kassér ændringerne" og "Foreslå plan" står én gang øverst og bliver synlige, når man scroller.
  - Forslagene vises over listen.
  - Markgrænsens række viser kun "kan vandes" / "kan ikke vandes"; der er intet at taste.
- **Markgrænser**: et flueben "Kan vandes" i markgrænsens panel, gemt med det samme. Det kan ikke fjernes, mens et
  af markgrænsens områder vandes i planen.
- **Vandingsnorm** (`vandingsbehov.py`): mængden tastes ikke, den følger vejret.
  - Vanding-sidens daglige vandbalance køres på hver af de seneste 10 afsluttede sæsoner (1/4–30/9, i dag 2017–2026).
    Vejret er DMI's 10 km-felt, som marken ligger i.
  - Der vandes 30 mm, hver gang underskuddet når tærsklen (halvdelen af det plantetilgængelige vand).
  - Normen er gennemsnittet af mm og antal vandinger over sæsonerne. Rækken viser normens mm; området viser
    spændet fra tørt til vådt år.
  - Uden hentet vejrhistorik bruges 100 mm, markeret med *. Siden har knappen "Hent vejret fra DMI": cirka 20
    opslag pr. 10 km-felt, gemt én gang og delt af alle bedrifter.
- **Vandingens pris**:
  - Strøm: mm × 10 m³ × ha × kWh/m³ × elpris. kWh/m³ er vandingsmaskinens kW delt med dens m³/time (nye felter
    under Maskiner), ellers en antagelse.
  - Arbejde: antal vandinger × ha / maskinens ha pr. time × timepris, eller maskinstationens pris pr. ha. Uden pris
    bruges 8 kr pr. mm pr. ha.
  - Nøgletal har en linje "Vanding". "Timer og udgifter" viser m³, kWh, timer og kr.
- **Efterafgrøde**:
  - En dropdown med blandinger først, så egen frø, de almindelige og navne, der allerede står i planen.
  - Rækken viser, hvor mange kg N/ha efterafgrøden fanger.
- **Kvælstofregnskab**:
  - Nøgletal: kvælstof tildelt i gødning (af gødningskvoten), udvasket fra rodzonen (og hvad efterafgrøderne
    fanger) og udledning til kysten (af udledningskvoten).
  - "Sådan regnes kvælstof og kvoter" viser formlerne med bedriftens tal.
  - Hvert område viser sin egen udregning under rækken: tildelt, udvasket trin for trin, til kysten og vanding.

## Svar på spørgsmålet: hvad afhænger vandbehovet af?

Det afhænger af tre ting, som modellen alle bruger:

- **Afgrøden**: hvornår den tager vand (Kc gennem sæsonen) og hvor dybt den har rødder.
- **Jorden**: hvor mange mm vand pr. dm den holder, fra JB-nummeret.
- **Vejret på stedet**: DMI's fordampning og nedbør i markens 10 km-felt.

Et middel for hele sæsonen uden afgrøde ville give samme tal for vårbyg og græs. Det passer ikke: på samme jord og
i samme vejr bruger græs vand hele sæsonen og vårbyg mest i juni–juli.

## Tal og kilder

| Tal | Værdi | Kilde |
|---|---|---|
| Strøm pr. m³ | 0,43 kWh | Udledt af Landbrugsavisen (2022): 25 mm på 1 ha kostede 251 kr ved 0,50 kr/kWh og 326 kr ved 1,20 kr/kWh, altså ca. 107 kWh pr. 25 mm/ha |
| Arbejde og slid uden strøm | 8 kr/mm/ha | Samme artikel: ca. 7,9 kr/mm/ha ud over strømmen |
| Elpris | 1,50 kr/kWh | **Antaget** (2026, med nettarif, uden moms). Ret den under Antagelser |
| Vand pr. vanding | 30 mm | Antaget; almindelig dosis med spreder |
| År i normen | 10 | Antaget |
| Vandingsmaskinens ha pr. time (flytning) | 4 | Foreslået tal, til I skriver jeres eget under Maskiner |
| Uden vejrhistorik | 100 mm | Som før |

Kilde: [Vanding er stadig rentabelt trods høje elpriser, Landbrugsavisen](https://landbrugsavisen.dk/mark/vanding-er-stadig-rentabelt-trods-hoeje-elpriser-191403).

## Beslutninger til godkendelse

1. **Betydningen af "Vanding kr/mm/ha" er ændret** fra 10 kr i alt til 8 kr for arbejde og slid uden strøm. Strømmen
   regnes nu for sig. Ingen bedrift har en egen værdi gemt, så intet tal går tabt.
2. **Vanding i skabelonerne tæller ikke længere under "Udgifter, maskiner"**: vandingen regnes af normen og står
   på linjen "Vanding". Ellers ville den tælle to gange.
3. **Registreret vanding tæller, når den er mere end normen** (som før).
4. **Udbyttet ved vanding er uændret**: lovens forhold mellem vandet og uvandet sand.
5. **Den tastede vandmængde pr. markgrænse (`vanding_mm`) bruges ikke længere.** Kolonnen bliver stående, men er tom
   i produktionen.
6. **En efterafgrødeblanding med bælgplanter regnes som enhver anden efterafgrøde** (DCA 174's kg N/ha pr. jordtype).
   Siden Kvælstofbalance er uændret.
7. **"Kan vandes" kan ikke fjernes, mens et område vandes i planen** for sæsonen eller senere.
8. **Vejrhistorikken hentes med en knap**, ikke automatisk, fordi det tager cirka 20 opslag hos DMI pr. felt.

## Ændrede tests (kravet er ændret)

- `test_bord.test_irrigation_and_the_lock_are_set_on_the_board` er nu `test_the_lock_is_set_on_the_board`: den
  tjekker, at "Kan vandes" og mm ikke er på siden, og at låsen stadig gemmes.
- `test_bord.test_a_lock_set_on_the_board_holds_for_its_suggestions` og `test_markplan.test_a_field_worked_out`:
  vandingens pris regnes nu som strøm + arbejde (100 mm × 4 ha: 2.580 + 3.200 kr i stedet for 4.000 kr).
  `bord.apply_facts` hedder nu `bord.apply_locks`.
- `test_markplan.test_irrigation_and_catch_crop_in_the_plan_and_a_scenario_carried_over`: kontrollen af mm over 500
  er fjernet, da mm ikke længere tastes.
- `test_markplan.test_markplan_page`: markgrænsen sættes til "kan vandes" via det nye API, og siden viser normens
  "100 mm*" i stedet for den tastede værdi "60".
- `test_vanding.test_registered_mm_counts_in_the_field_plan_when_more`: 50 mm mere koster nu
  50 × 4 × (8 + 10 × 0,43 × 1,5) kr.
- `test_antagelser.test_the_models_use_the_farms_values`: standarden er 8, så en ændring til 15 giver 7 kr mere pr. mm.
- `test_blandinger.test_mixtures_on_afgroedeplan`: efterafgrøden er en dropdown, ikke en datalist. Blandingerne står
  stadig først.
- `test_sidelayout.test_an_error_is_shown_and_the_typed_values_stay`: fejlen kom før fra mm-feltet, som er væk. Nu
  kommer den fra "Hent vejret fra DMI", mens DMI er nede; tjekket er det samme (fejlbesked, det tastede bliver).
- `test_efterafgroede_effekt.test_the_suggestion_brings_the_name_to_the_board`: det foreslåede navn er nu den
  valgte mulighed i dropdown'en (før: værdien i tekstfeltet).
- `test_saaning_saasaed.test_own_seed_comes_first_in_the_plan_crop_picker`: den første efterafgrøde læses fra
  dropdown'en i stedet for datalisten; det er stadig bedriftens egen (Olieræddike).
- `test_markplan`: importen af `plan` er fjernet, da kontrollen af mm over 500 er væk.
- I min egen nye test pegede rækkefølgen af knapper på den forkerte tabel (nøgletallenes); rettet til
  områdetabellen.
- Nøgletallene hedder "Kvælstof tildelt i gødning" og "Kvælstof udvasket fra rodzonen". Den eksisterende test, der
  leder efter "Kvælstof", er uændret.

## Produktion efter deploy (14. december 2026)

- DMI's vejr for 2017–2025 er hentet (3.294 dagsværdier; 2026 fandtes). Normen bygger nu på 10 sæsoner.
- Normer i planen for 2027 (kun læst):
  - vinterraps: 111–132 mm (3,7–4,4 vandinger);
  - vinterhvede: 147 mm (4,9 vandinger);
  - brak og blomsterfrø: 159 mm.
  - Fra tørt til vådt år: 30–300 mm. 2018 var det tørre år.
- Ingen områder vandes i den gemte plan, så vanding koster 0 kr.
- Kvælstof i den gemte plan:
  - tildelt 10.721 kg mod en gødningskvote på 9.591 kg, altså **1.130 kg over kvoten**: nogle områder har en
    planlagt mængde over normen;
  - udvasket 3.889 kg, heraf fanger efterafgrøderne 1.969 kg;
  - til kysten 1.774 kg mod en udledningskvote på 1.347 kg, altså **427 kg over**.
- Se tallene pr. område på Afgrødeplan.
