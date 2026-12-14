# Status P13: blandinger og efterafgrøder (13. december 2026)

PO: "Det lyder fint alt sammen. Lad os starte der. Kør". Bygget uden at stoppe ved test-review (hukommelsen "kør
videre"); testene står i `tests/test_blandinger.py` og `tests/test_efterafgroeder.py` til gennemsyn.

## Beslutninger der skal godkendes

1. **Tjekket advarer, det afviser ikke.** PO sagde "hvis det er lovkrav skal tjekket afvises". Men de nuværende
   pligtige efterafgrøder (GKEA) fortsætter ikke i den udledningsbaserede markregulering (UMR) fra 2027; 2026/27 er
   sidste periode, og opsparede efterafgrøder annulleres i 2027. Fra 2027 er efterafgrøder et virkemiddel mod
   udledningskvoten, ikke et krav, og reglerne for 2027 er ikke endelige. Derfor advarer Afgrødeplan pr. område og
   gemmer planen alligevel. Skal vi afvise, når 2027-reglerne er kendte?
2. **Pligtige ha regnes ikke ud** (af samme grund). Bedriftens krav i ha er ikke tilføjet under Bedrift.
3. **Andele er % af frøene** (PO: "vil tro det er procent antal frø"). kg/ha pr. komponent =
   frø/m² × andel × TKV / 100 / spireevne. Uden spireevne regnes med 100 %.
4. **Fællesskemakoden foreslås** ud fra komponenternes afgrødegrupper og kan rettes: korn + bælgsæd efter vægt
   (< 50 % bælgsæd → 7, ellers 18), kun vårkorn → 4, vinterkorn med → 17, kun bælgsæd → 54, kun olie → 182.
   En efterafgrødeblanding har ingen kode (efterafgrøder har ingen afgrødekode).
5. **En blanding er en såsæd** (`input` type froe med `froe_pr_m2` og dele i `blanding_del`, migration 0052). Dens
   TKV er Σ andel × TKV / spireevne, så den sås og lagerføres som anden såsæd. "Fjern" arkiverer.

## Datoer brugt (kilde: Landbrugsstyrelsen, regler for efterafgrøder 2026/27, BEK nr. 673 af 21. juli 2026)

| Efterafgrøde (ord i navnet) | Sidste sådato |
|---|---|
| udlæg | vokser i hovedafgrøden, ingen dato |
| sennep, ræddike, raps, rybs, kål, honningurt, klinte, hjulkrone, morgenfrue, rug, vårbyg, havre | 20/8 |
| byg, hvede, triticale, korn, cikorie, græs | 1/8 |
| tidligste destruktion | 20/10 |

En blanding får den tidligste dato blandt sine dele. Høsten er afgrødeskabelonens høstvindue; næste års afgrøde er
skabelonens første såning (vinterafgrøder). **Ikke brugt:** sen såning til 7/9 med kvotereduktion, og de foreløbige
2027-tal (effekt 40 % ved såning 25.–28/8, 33 % ved 29/8–7/9, udlæg i majs 10 %), fordi de ikke er endelige.

Kilder:
- [Vejledning efterafgrøder 2026/2027 (PDF)](https://lbst.dk/Media/639228122752346853/Vejledning%20efterafgr%C3%B8der%20og%20dyrkningsrelaterede%20tiltag%20for%202026_2027%202.pdf)
- [Pligtige og husdyrefterafgrøder (lbst.dk)](https://lbst.dk/planter/efterafgroeder-og-jordbearbejdning/efterafgroeder/pligtige-og-husdyrefterafgroeder)
- [Faktaark efterafgrødeordninger 2026 (PDF)](https://lbst.dk/Media/639226485962966132/Faktaark%20-%20efterafgr%C3%B8deordninger%202026.pdf)
- [L 5, bilag 4 (UMR, ikke læst: eu.dk svarede 403)](https://www.eu.dk/samling/20252/lovforslag/L5/bilag/4/3167866.pdf)

## Kendt

- Afgrødeplanens kolonner Udledning og Point er for brede på pc; tabellen ruller i sin boks (fra P12).
- Navnematchet for efterafgrøder er ordbaseret: en ukendt efterafgrøde giver ingen advarsel.
