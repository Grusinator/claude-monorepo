# Data that ships with the app

| File | What | Source |
|---|---|---|
| `afgroedekoder-2026.csv` | 320 crop codes for the single application (fællesskema) 2026, with the app's crop group | SGAV (Landbrugsstyrelsen): "Oversigt over afgrødekoder til Fællesskema 2026", 25-02-2026, lbst.dk |
| `almindelige_kodeord.txt` | Common passwords the app refuses | Compiled by hand |

Crop codes: made with `scripts/afgroedekoder_fra_pdf.py` from SGAV's PDF. The official list has codes 319 and 567 twice
with slightly different names; the first is kept. The section → group mapping is in that script. Each year: convert the
new PDF to `afgroedekoder-<year>.csv`, point `afgroeder.BUNDLED` at it, and run the tests.
Catch crops (efterafgrøder) are not in this list; they are declared separately in the fællesskema (see T2.1).

- `kvaelstofnormer_2026_27.csv`: gødskningsbekendtgørelsen 2026/27 (BEK nr. 654 af 8. juli 2026), Bilag 1, Tabel 1:
  kvælstofnormer pr. afgrødekode og jordtype-kolonne, forfrugtsværdi, udbyttekorrektion og fosfor. Udtrukket af den officielle
  PDF med `scripts/udtraek_kvaelstofnormer.py` (2 rækker uden norm sprunget over: græs uden norm, paludikultur).
  En ny planperiode = en ny fil + en linje i `kvaelstof.PERIODS`.
