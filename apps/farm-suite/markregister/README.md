# Markregister – produktbeskrivelse (v0.1)

## Vision
Ét sted, hvor alt om bedriftens marker bliver registreret én gang og bagefter kan genbruges:
til lovpligtig dokumentation (sprøjtejournal, gødningsregnskab, N-register 2027), til fællesskema/tilskud
og til planlægning og udbyttemodeller. Markregistret er modul 1 i farm-suite. Alle andre moduler læser dets data.

## Brugere
- **Landmanden (primær):** registrerer i marken eller ved køkkenbordet. Det skal gå hurtigt og kunne bruges på mobil med
  arbejdshandsker og dårlig dækning.
- **Konsulent/revisor (sekundær):** modtager eksporter (CSV/PDF) og skal ikke have adgang til systemet.
- **Andre moduler (systembruger):** tilskudstjek, økonomi, AgOpenGPS-integration og modeller læser via API'et.

## Afgrænsning
**MVP (v1) indeholder:**
- Marker med geometri, import fra offentlige markkort, historik pr. år
- Sædskifte (afgrøde pr. mark pr. år, incl. efterafgrøde)
- Aktivitetslog (jordbearbejdning, såning, gødning, sprøjtning, radrensning, høst)
- Input-katalog (frø, gødning, plantebeskyttelsesmidler)
- Høstregistrering
- Eksport af sprøjtejournal og en markoversigt

**Ikke i MVP:** økonomi/DB, tilskudsberegning, satellit, vejr, automatisk sync med AgOpenGPS, flere brugere med roller,
direkte indberetning til offentlige systemer (der er intet åbent API, så eksporten bruges til manuel indtastning).

## Foreslået løsning
| Område | Valg | Begrundelse |
|---|---|---|
| Backend | Python 3.12 + FastAPI + uv (som `apps/demo-api`) | Kendt stack i repoet |
| Database | PostgreSQL 16 + PostGIS | Polygoner, arealberegning og overlap. Kører i compose med named volume. |
| Migrationer | Alembic | Skemaet skal kunne ændre sig sikkert |
| Frontend | Server-renderet HTML (Jinja + htmx) + Leaflet-kort, mobilvenligt | Ingen build-kæde. Virker på telefon. |
| Koordinater | Lagres i EPSG:25832 (UTM32/ETRS89), vises i WGS84 | Dansk standard. Areal i ha beregnes korrekt i UTM. |
| Port | 8001 | Næste ledige port i repoet |
| Auth | Én bruger med adgangskode fra `.env` | Nok til MVP på eget LAN/Tailscale |
| Backup | `pg_dump` til fil, beskrevet i CLAUDE.md | Data er forretningskritiske |

**farmOS** blev overvejet. Det er modent, men domænet (danske afgrødekoder, sprøjtejournalformat, N-register)
er så specifikt, at et lille eget skema giver mindre friktion. Spike T0.2 skal bekræfte valget, inden der bygges.

## Datamodel (første udkast)
```
Bedrift(id, navn, cvr)
Mark(id, bedrift_id, marknr, navn, aktiv)                    -- stabil identitet på tværs af år
MarkVersion(id, mark_id, aar, geometri, areal_ha, markblok)   -- grænser kan ændre sig år for år
Afgroede(kode, navn, gruppe)                                  -- fællesskemaets afgrødekoder
Saedskifte(id, mark_id, aar, hovedafgroede_kode, sort, efterafgroede_kode, oekologisk)
Input(id, type[froe|goedning|middel|andet], navn, reg_nr, enhed, n_pct, p_pct, k_pct)
Aktivitet(id, mark_id, aar, type, dato_start, dato_slut, maskine, areal_ha, note,
          bbch, vejr_note, udfoert_af, oprettet, aendret)
AktivitetInput(aktivitet_id, input_id, maengde, enhed, dosis_pr_ha)
Hoest(id, mark_id, aar, afgroede_kode, maengde_t, vand_pct, kvalitet, dato)
AuditLog(id, tabel, raekke_id, handling, foer, efter, tidspunkt)
```
