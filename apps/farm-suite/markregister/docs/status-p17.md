# P17: vandingsplan med datoer (14. december 2026)

## Bygget

- **Vandingsplan** (`vandingsplan.py`): hvert område, der vandes på Afgrødeplan, får én planlagt vanding pr.
  forventet vanding i Driftsplan med 30 mm og vandingsmaskinen. Noten er "30 mm (vandingsplan)".
- **Antal:** normens antal vandinger, afrundet. Udførte vandinger tæller med: både kørsler og registreringer på
  Vanding-siden.
- **Datoer før sæsonen:** den k'te vanding lægges på mediandagen for den k'te vanding i de 10 tidligere sæsoner
  (samme vandbalance som normen). Uden DMI's historik fordeles de jævnt i skabelonens vandingsvindue.
- **Datoer i sæsonen:** markens vandbalance med DMI's prognose giver næste vanding (dagen hvor tærsklen nås); de
  øvrige flyttes lige så meget. Viser prognosen intet behov de næste 10 dage, venter de. Er det tørrere end
  normen, lægges en ekstra.
- **Kø på vandingsmaskinen:** en vanding tager mm × 10 × ha / m³ pr. time (maskinens eller antaget 40) timer, højst
  20 timer i døgnet. Overlap stilles i kø efter ønsket dato.
- **Dine egne rettelser holdes:** planen flytter, tilføjer og fjerner kun sine egne vandinger. En vanding, du har
  flyttet eller selv lagt, bliver hvor den er, tæller med og optager maskinen.
- **Genberegning:** hver morgen kl. 6 fra 1/4 til 30/9 (en tråd i appen), knappen "Hent" på Vanding-siden og
  `markregister vandingsplan [--saeson N]`. DMI nede: planen regnes med det vejr, der er.
- **I dag** viser flytninger fra de sidste 7 dage, f.eks. "Mosen, område 1: vanding flyttet fra 20/5 til 14/5".
- **Afgrødeplan** viser "4 vandinger · 132 mm" under fluebenet "Vandes".
- "Lav kørsler fra skabelonerne" bruger ikke længere skabelonens vandingstrin, men vandingsplanen.

## Beslutninger at godkende

1. Vandingsmaskinens vand er antaget til 40 m³/time og 20 timer i døgnet (ret under Antagelser eller på maskinen).
2. Vanding lægges kun på områder, der vandes på Afgrødeplan; at markgrænsen *kan* vandes er ikke nok (før gav
   skabelonen en vanding til alle marker, der kunne vandes).
3. Balancen regnes pr. markgrænse (som Vanding-siden); alle områder i en markgrænse flyttes ens.
4. Morgenjobbet kører i appen. Er PC'en slukket kl. 6, venter det til næste morgen; knappen virker altid.
5. Jordsensorer er udskudt: en måling skal senere kunne nulstille underskuddet.

## Tests

- Nye: `tests/test_vandingsplan_p17.py` (12 tests).
- Ændret, fordi kravet er ændret: `test_proces.test_irrigation_only_where_the_field_can_be_irrigated`: en markgrænse,
  der kan vandes, får ingen vanding, før området vandes på Afgrødeplan; så får den.
- `tests/conftest.py`: testdatabasen tømmes, før migrationerne køres ned og op, så data fra en afbrudt kørsel ikke
  stopper næste kørsel. Morgenjobbet er slået fra i tests (`MARKREGISTER_VANDINGSPLAN_AUTO=false`).

## Produktion

- Ingen områder vandes i planen for 2027, så der er ingen vandinger i Driftsplan endnu. Sæt "Vandes" på Afgrødeplan og
  tryk "Lav kørsler fra skabelonerne" på Driftsplan (eller vent til morgenjobbet).
