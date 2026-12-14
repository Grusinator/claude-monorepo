# 04 – Udbyttemodeller og frie datakilder

## Kan man forudsige udbytte ud fra tiltag?
Ja, men kun groft. Mekanistiske modeller simulerer jord, vand, N og kulstof dag for dag og
kan sammenligne scenarier som "pløjet mod reduceret jordbearbejdning" eller "kløvergræs mod ej".
De skal kalibreres med egne data for at være mere end retningsgivende.

| Model | Hvad | Relevans |
|---|---|---|
| **Daisy** (Københavns Universitet, open source) | Vand, N, C og pesticider i rodzonen. Kalibreret til nordeuropæiske forhold og sandjord. | Bedste bud for DK. Bruges til N-udvaskning og SOC-scenarier. Kræver jordtekstur, daglig vejrdata og driftslog. |
| **APSIM** | Bred afgrødemodel med sædskifte og intercropping | Testet sammen med Daisy på vårhvede/hestebønne og byg/ært-blandinger |
| **NDICEA** (NL) | Simpel N-balance til økologiske sædskifter | Godt til at planlægge N fra kløvergræs og efterafgrøder |
| **ML på egne data** | Udbytte ~ satellit-NDVI + vejr + jord + tiltag | Kræver flere års høstdata pr. mark. Start med at indsamle data nu. |

**Anbefaling:** Start med at *logge alt* (tiltag, datoer, sorter, høstvejninger pr. mark, gerne udbyttekort
fra mejetærsker eller vognvægt). Brug Daisy eller NDICEA til scenarier om sædskifte og jordbearbejdning.
Efter 3–5 år kan man bygge en simpel statistisk model på egne marker.

## Frie datakilder til en egen suite
- **Markkort og markblokke:** Dataforsyningen / SGAV, gratis (WFS).
- **Jordbundskort og jordtekstur:** Aarhus Universitet / Dataforsyningen.
- **Vejr:** DMI's åbne API (station og gridded klimadata), gratis.
- **Satellit:** Sentinel-2 (optisk, 10 m, hver 2.–5. dag) og Sentinel-1 (radar, virker gennem skyer) via Copernicus Data Space, gratis.
- **Højdemodel (DHM):** dræn, vandlidende pletter og kandidater til lavbundsjord.
- **Egne data:** AgOpenGPS-spor (hvor og hvornår der er kørt), jordprøver, høstvejninger.

## Kilder
- [Daisy, KU](https://daisy.ku.dk/about-daisy/)
- [Daisy: N-udvaskning (PMC)](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC4865635/)
- [Ghaley et al. 2018: Daisy, SOC og udbytte](https://www.frontiersin.org/journals/plant-science/articles/10.3389/fpls.2018.01158/pdf)
- [Danmarks Statistik: præcisionsteknologi på 81 % af arealet (2025)](https://www.dst.dk/da/Statistik/udgivelser/NytHtml?cid=52564)
