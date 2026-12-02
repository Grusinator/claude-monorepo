# 003 – Offentlige datakilder (afprøvet 2026-12-02)

## Kontekst
Appen skal vise luftfoto, kunne sætte ejendommen op ud fra matrikler og helst ikke få landmanden til at tegne marker,
som myndighederne allerede har. DAWA er lukket (2026), og Datafordeleren er moderniseret (ny nøgle-model, WFS på GeoServer).

## Afprøvet

| Kilde | Adresse | Adgang | Status | Indhold, vi kan bruge |
|---|---|---|---|---|
| **Datafordeler, GeoDanmark Ortofoto** | `wmts.datafordeler.dk/GeoDanmarkOrto/orto_foraar_webm/1.0.0/WMTS` | API-nøgle (`apikey=`) | **Virker**, i brug | Forårsluftfoto i Web Mercator-felter (samme net som OSM) |
| **Datafordeler, Matriklen2** | `wfs.datafordeler.dk/MATRIKLEN2/MatGaeldendeOgForeloebigWFS/1.0.0/WFS` | API-nøgle | **Virker** (GML 3.2, ikke GeoJSON) | `mat:Jordstykke_Gaeldende`: matrikelnummer, ejerlavskode, `samletFastEjendomLokalId` (BFE), registreret areal, geometri i EPSG:25832. Også `SamletFastEjendom`, `Matrikelskel`, `FredskovFlade`, `StrandbeskyttelseFlade`, `KlitfredningFlade`, `OptagetVej` |
| **Landbrugsstyrelsen/SGAV, Marker** | `geodata.fvm.dk/geoserver/Marker/wfs`, lag `Marker:Marker_2008` … `Marker_2026` | Åben, ingen nøgle | **Virker** (GeoJSON) | Alle indberettede marker pr. år: `Marknr`, `IMK_areal`, `CVR`, `Afgkode`, `Afgroede`, `GBanmeldt`, `Markblok`, geometri. **Bedriftens egne marker og afgrøder 2008–2026 kan hentes ud fra CVR** |
| **SGAV, Markblokke** | `geodata.fvm.dk/geoserver/Markblokke/wfs`, lag `Markblokke_2005` … `Markblokke_2027` | Åben | **Virker** | `MARKBLOKNR`, `GB_AREAL` (støtteberettiget areal), `GB_FRADRAG`, `MB_TYPE` |
| **SGAV, Jordbundskort** | `geodata.fvm.dk/geoserver/wfs`, `Jordbunds_og_terraenforhold:Jordbundskort_2024` | Åben | **Virker** | `JB_kode` og jordtype pr. flade (til analyse og normer) |
| **SGAV, Udledningsbaseret markregulering** | `geodata.fvm.dk/geoserver/wfs`, `Udledningsbaseret_mark_regulering:*` | Åben | **Virker** | Udledningsgrænser 2027, kvælstofretention, kystvandoplande (N-reguleringen fra 2027) |
| SGAV, øvrige lag | samme server | Åben | Ikke afprøvet i detaljer | Lavbund, bræmmer/randzoner, småbiotoper, HNV, fradrag i grundbetaling |

## Beslutning
- **Luftfoto:** Datafordeler med bedriftens API-nøgle. Appen henter felterne selv (`/kort/luftfoto/{z}/{x}/{y}`),
  så nøglen aldrig når en browser. En ny nøgle svarer 401 en gang imellem de første timer; adapteren prøver igen.
- **Matrikler (B1):** Matriklen2-WFS'en på Datafordeleren. Søgning med bbox (punkt på kortet) eller ejerlav + matrikelnummer.
- **Egne marker og historik (ny, B6):** SGAV's åbne Marker-lag filtreret på bedriftens CVR. Giver grænser, marknumre og
  afgrødekoder for alle år siden 2008, og viser, hvordan striberne er indberettet i fællesskemaet.
- **Markblokke og jordbund:** SGAV's åbne lag som referencelag.
- Alt hentes via adaptere i `src/markregister/adapters/`, så en ændret adresse kun rammer adapteren.

## Konsekvenser
- Nøglen er en hemmelighed i `.env` (`MARKREGISTER_DATAFORDELER_API_KEY`) og skal med i backup (det er den allerede, fordi `.env` kopieres).
- Data fra Datafordeleren og SGAV gemmes som kopi med kilde og dato. Appen fungerer, selv om kilderne er nede.
