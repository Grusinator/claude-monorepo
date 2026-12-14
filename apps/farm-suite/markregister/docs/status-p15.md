# P15: husdyrgødningens art og bedriftens husdyrgødning (14. december 2026)

## Hvad er bygget

- Husdyrgødning har en art (migration 0054, `input.husdyr_art`). Formularen "Ny gødningstype" viser arten med
  dens krav i %. Standardtyperne har en art, og uden valg gættes den ud fra navnet.
- N-udnyttelsen er lovkravet for arten fra Antagelser → Husdyrgødning. En type med sin egen udnyttelse bruger den.
- Bedriftens husdyrgødning måles: total-N i sæsonens planlagte og udførte kørsler med husdyrgødning delt med
  sæsonens markareal. Over 80 kg N/ha regnes efterafgrøden med 45/24 kg N/ha (sand/ler), ellers 32/12.

## Tal og kilder

| Art | Krav, % af N | Kilde |
|---|---|---|
| Svinegylle | 80 | Vejledning om gødsknings- og harmoniregler 2026/27, Oversigt 5.6 |
| Kvæggylle | 75 | do. |
| Fjerkrægylle | 80 | do. |
| Gylle fra kødædende pelsdyr | 75 | do. |
| Dybstrøelse (kvæg og svin) | 50 | do. |
| Dybstrøelse og anden gødning fra fjerkræ | 70 | do. |
| Kvæg-/svinegødning afsat direkte på mark | 50 | do. |
| Fjerkrægødning afsat direkte på mark | 70 | do. |
| Anden husdyrgødning afsat direkte på mark | 55 | do. |
| Hestegødning | 55 | do. |
| Ajle og væskefraktion | 85 | do. |
| Fiberfraktion | 55 | do. |
| Biokul af husdyrgødning | 0 | do. |
| Anden husdyrgødning (fx fast møg, får, geder) | 55 | do. |
| Afgasset biomasse | 75 (antaget) | Kravet beregnes af biogasanlægget og står på gødningskvitteringen (vejledningen afsnit 9.1) |
| Efterafgrøde over 80 kg N/ha i husdyrgødning | sand 45, ler 24 kg N/ha | DCA rapport 174 (2020) |

## Beslutninger til godkendelse

1. Afgasset biomasse har intet fast krav. Jeg har sat 75 % som antagelse. Skriv kravet fra kvitteringen som
   typens egen udnyttelse.
2. "Fast møg" har intet eget punkt i Oversigt 5.6. Den falder under "husdyrgødning der ikke er omfattet af de øvrige
   gødningstyper", altså 55 %. Før var standardtypen sat til 65 %.
3. Standardtyperne bruger nu lovkravet for deres art (kvæggylle 75 i stedet for 70, svinegylle 80 i stedet for 75,
   dybstrøelse 50 i stedet for 45, hønsegødning 70 i stedet for 65). Allerede oprettede typer beholder deres tal.
4. Grænsen på 80 kg N/ha måles som total-N (ikke udnyttet N) i planens husdyrgødning pr. ha af alle sæsonens marker.
   Det er min læsning af DCA 174. Bedriften er én enhed: samme effekt på alle marker.
5. Rettelse af en fejl: husdyrgødning uden egen udnyttelse talte før med 100 % i kvælstofbalancen. Nu tæller den med
   kravet for sin art.

## Produktion

Der er ingen husdyrgødningstyper i produktionsdatabasen, så bedriften måles til 0 kg N/ha, og planen regner som i P14.
