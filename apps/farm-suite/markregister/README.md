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
- Kørespor fra AgOpenGPS (upload af markmappe), vist på kortet og brugt til at udfylde aktiviteter
- Eksport af markoversigt og næringsstoffer pr. mark

**Ikke i MVP:** sprøjtejournal (bedriften er økologisk), import af historik, market garden/bede, enkeltplanter,
økonomi/DB, tilskudsberegning, satellit, vejr, automatisk sync med AgOpenGPS-tabletten, flere brugere med roller,
direkte indberetning til offentlige systemer.

## Foreslået løsning
| Område | Valg | Begrundelse |
|---|---|---|
| Backend | Python 3.12 + FastAPI + uv (som `apps/demo-api`) | Kendt stack i repoet |
| Database | PostgreSQL 16 + PostGIS | Polygoner, arealberegning og overlap. Kører i compose med named volume. |
| Migrationer | Alembic | Skemaet skal kunne ændre sig sikkert |
| Frontend | Web-app til mobil først, som PWA: server-renderet HTML (Jinja + htmx) + Leaflet-kort | Ingen build-kæde. Kan lægges på hjemmeskærmen og registrere uden net. Ingen desktop-app. |
| Koordinater | Lagres i EPSG:25832 (UTM32/ETRS89), vises i WGS84 | Dansk standard. Areal i ha beregnes korrekt i UTM. |
| Port | 8001 | Næste ledige port i repoet |
| Auth | Personlige brugere: argon2id + obligatorisk TOTP-2FA, sessioner i DB, CSRF, rate limiting. Passkeys senere. Ingen roller. | Appen står på internettet. Flere registrerer, og det skal kunne ses, hvem der gjorde hvad. |
| Adgang | Test: Caddy med lokal HTTPS på wifi. Senere: eget domæne via Cloudflare Tunnel eller Caddy + Let's Encrypt. Security headers fra start. | Bruges fra mobildata i marken uden VPN-app. Ingen åbne porte med en tunnel. |
| Backup | `pg_dump` til fil, beskrevet i CLAUDE.md | Data er forretningskritiske |

**farmOS** (open source driftsregistrering, GPL, PHP/Drupal, JSON:API) blev fravalgt uden afprøvning.
Det er ikke et GPS-system, men et alternativ til selve markregistret. At forke eller integrere ville binde os til PHP/Drupal,
og det danske domæne (afgrødekoder, N-register, AgOpenGPS-spor) skulle vi alligevel bygge selv.
Vi låner dets grundidé: **ting med geometri** (mark, bed, plante, maskine) og **hændelser på dem** (aktiviteter med mængder).

## Designprincipper
- **Geometrien er ikke låst til polygoner.** I dag er der marker (polygon) og kørespor (multipolygon/linje). Senere skal
  et bed eller en enkelt plante kunne registreres som en polygon eller et punkt, uden at aktivitetsmodellen skal laves om.
- **Kørespor er rådata, aktiviteter er fortolkning.** Spor gemmes uændret og kobles til en aktivitet. Det gør det muligt at regne
  om senere, fx udbytte pr. zone.
- **Alt er knyttet til år.** Marker, sædskifte og aktiviteter er versioneret pr. år.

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
Koerespor(id, mark_id, aktivitet_id?, dato, kilde[agopengps], geometri, areal_ha,
          overlap_ha, fil_hash, raadata_sti)                  -- dækket areal fra GPS
-- senere: Bed / Plante som "ting" med polygon/punkt, som Aktivitet kan pege på
AuditLog(id, tabel, raekke_id, handling, foer, efter, tidspunkt)
```
