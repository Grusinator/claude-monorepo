# Status P14: blandinger som proxy og efterafgrøder i beregneren (13. december 2026)

PO: "Jeg tænker blandingerne skal være proxier på lageret, der er ikke noget der er blandet før det skal bruges. Er
der styr på koefficienterne for efterafgrøder, så vi kan køre automatisk planlægning af afgrøder og efterafgrøder?
Prøv at byg det." Bygget efter "kør videre"; tests skrevet først og set fejle.

## Svar: var der styr på koefficienterne?

Nej. Før P14 var en efterafgrøde én fast faktor (udvaskning × 0,65) og 600 kr/ha, uanset art, jordtype, høsttidspunkt
og næste afgrøde. Beregneren kunne kun sige "efterafgrøde ja/nej".

## Hvad tallene nu bygger på (til godkendelse)

Kilde: Aarhus Universitet, DCA rapport 174 (2020), "Virkemidler til reduktion af kvælstofbelastningen af
vandmiljøet" (kvælstofvirkemiddelkataloget). Alle tal kan rettes under Viden → Antagelser.

| Antagelse | Værdi | Grundlag |
|---|---|---|
| Effekt, sandjord | 32 kg N/ha | efterafgrøder uden bælgplanter, under 80 kg N/ha i husdyrgødning (over: 45) |
| Effekt, lerjord | 12 kg N/ha | samme (over 80 kg N/ha: 24). Nyere forsøg i kataloget viser op til 45 på ler efter korn |
| Sen høst (høsten kan slutte efter sidste sådato) | × 0,45 | N-optag 17–23 mod 37–51 kg N/ha ved høst efter 10/8 i stedet for før |
| Næste års vintersæd sås før 20/10 (mellemafgrøde) | × 0,5 | mellemafgrøder regnes til ca. halv effekt |
| Kan ikke sås efter høst | ingen effekt | sidste sådato fra P13 (2026/27-reglerne) |
| Såning, når frøets pris kendes | 300 kr/ha + frø | maskiner 125–325 kr/ha; frø = frø/m² × TKV × vægtet købspris |
| Ellers | 600 kr/ha | som før |

Humusjord regnes som sand; ukendt jord som gennemsnittet. Effekten trækkes fra udvaskningen før vinternedbøren.

## Beslutninger

1. **Bedriften antages under 80 kg N/ha i husdyrgødning** (lave værdier). Er det forkert, sæt 45/24.
2. **Beregneren vælger mellem bedriftens egne efterafgrøder og blandinger**; har bedriften ingen (som nu i
   produktionen), standardlisten. Udlæg kun i korn og majs. For hvert område holdes kun de valg, ingen andre slår på
   både dækningsbidrag og udledning.
3. **Blandinger har intet lager.** Brug trækker komponenterne efter vægtandel (gemt med blandingen); et køb eller
   en optælling på en blanding afvises; Blandinger viser, hvor mange kg der kan blandes af lageret, og kg-prisen.
   En komponent uden TKV afvises nu, fordi vægtandelen ikke kan regnes.
4. Et forslag, der kun giver efterafgrøden et navn og intet ændrer i tallene, vises ikke.

## Ikke med (uden for)

Bælgplanters N-eftervirkning, husdyrgødning pr. mark, sen såning til 7/9 med kvotereduktion, 2027-reglernes
foreløbige procenter, effekt pr. art (kataloget skelner ikke ud over bælgplanter).

## Tests ændret fordi kravet ændrede sig

- `test_markplan`: eksemplet på udvaskning er 28,0 (40 × 0,85 − 12 + 6) i stedet for 28,1 (× 0,65), og forklaringen
  viser kg N/ha i stedet for "× 0.65".
- `test_optimering`: byg med efterafgrøde giver 77 kg til kysten (80 − 32 kg N/ha på sand) i stedet for 83.
- `test_blanding_lager` (ny i P14): mine forventede mængder brugte den afrundede vægtandel 24,2 %; rettet til den
  nøjagtige 24,242 % (120/495), som koden gemmer.
