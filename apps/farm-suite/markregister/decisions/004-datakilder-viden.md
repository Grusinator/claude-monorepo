# 004 – Datakilder til viden og beslutningsstøtte (V0, afprøvet 2026-12-04)

## Kontekst
M9 (viden og beslutningsstøtte) skal kende markerne (jord, terræn, vejr, historik), regler og tilskud, og have forsøgs- og
statistikdata at regne på. Hver kilde er prøvet fra koden med `scripts/tjek_videnskilder.py` omkring gårdens marker;
små eksempelsvar ligger i `tests/fixtures/viden/` til adapternes tests. Kør scriptet igen, når en kilde ændrer sig.

## Afprøvet

| Kilde | Adresse | Adgang | Status | Indhold, vi kan bruge | Bruges i |
|---|---|---|---|---|---|
| **SGAV GeoServer** (jordbund, udledning, lavbund m.m.) | `geodata.fvm.dk/geoserver/wfs` | Åben | **Nede til vedligeholdelse 4/12**; virkede 2/12 (003) | `Jordbunds_og_terraenforhold:Jordbundskort_2024` (JB-kode), `Udledningsbaseret_mark_regulering:*` (udledningsgrænser 2027, retention, kystvandoplande), lavbund, randzoner | V2, V3, V10 |
| **SGAV Marker 2008–2026** | `geodata.fvm.dk/geoserver/Marker/wfs` | Åben | Virker (003), i brug | Afgrødekode pr. mark pr. år ud fra CVR eller område | V1 |
| **Datafordeler, Danmarks Højdemodel** | WCS `wcs.datafordeler.dk/DHMNedboer/dhm_wcs/1.0.0/WCS`, WMS `wms.datafordeler.dk/DHMNedboer/dhm/1.0.0/WMS` | Vores API-nøgle | **Virker** | WCS: `dhm_terraen`, `dhm_overflade` (højder til hældning og lavninger); WMS: skyggekort, kurver | V3 |
| **DMI klimadata** | `opendataapi.dmi.dk/v2/climateData/collections/stationValue/items` (og `10kmGridValue`, kræver celle-id) | Åben, **ingen nøgle** | **Virker** | Døgnværdier pr. station (nedbør, temperatur m.fl.), kvalitetsstemplet | V5 |
| **DMI observationer** | `opendataapi.dmi.dk/v2/metObs/collections/station/items` | Åben | **Virker** | Stationer i nærheden, med drifts-perioder | V5 |
| **DMI prognose (EDR)** | `opendataapi.dmi.dk/v1/forecastedr/collections/harmonie_dini_sf/position` | Åben | **429 "server busy"** ved to forsøg | Punktprognose (temperatur, nedbør) | V5: hent sjældent, gem, prøv igen ved 429 |
| **Danmarks Statistik** | `api.statbank.dk/v1` | Åben | **Virker** | HST88/HST89 (høst af korn, raps og bælgsæd), HST5 (prognose), HST1920 (historisk), AFG-tabeller (arealer), HALM2, GROV88/89 | V6 (sammenligning), V11 |
| **Landsforsøgene Økologisk, sortsforsøg 1992–2024** (OrganicYieldsUP) | Zenodo 10.5281/zenodo.15704182 (SQLite, 7 MB) + metadata 15276082 (xlsx) | Åben download | **Findes**; download blev afbrudt af Zenodos begrænsning efter mange kald | Sorter, år, sted, udbytte (økologisk korn og bælgsæd) | V11, V12 |
| **SortInfo** (SEGES) | `sortinfo.dk` | Hjemmeside | Svarer, **ingen API** | Konventionelle sortsforsøg (forholdstal) | V11: plan B = manuel indtastning eller PDF-tabeller fra "Oversigt over Landsforsøgene" |
| **Nordic Field Trial System** | `nfts.dk` | Hjemmeside | Svarer; enkeltforsøg kan ses, maskinel adgang ikke afklaret | Data pr. forsøg | V11 (senere) |
| **Copernicus Sentinel-2** | `stac.dataspace.copernicus.eu/v1` | Åben søgning (download kræver konto) | **Virker** | Scener med skydække over marken | V7 |
| **Oversvømmelse** (Klimadataportalen) | – | – | **Ikke fundet maskinelt** | – | V3: start med lavninger beregnet fra DHM og SGAV's lavbundskort |

## Beslutning
- **Jord, udledning, lavbund:** SGAV's åbne GeoServer (samme adapter som marker). Kør tjekket igen, når den er oppe.
- **Terræn:** Datafordelerens DHM-WCS med vores nøgle (nøglen bliver på serveren som ved luftfoto). Hældning og lavninger
  beregnes selv pr. mark; skyggekortet kan vises som kortlag.
- **Vejr:** DMI's klimadata pr. nærmeste station med data (nedbør, temperatur), hentet én gang i døgnet og gemt lokalt.
  Prognosen hentes sjældent og gemmes, fordi tjenesten afviser ved belastning.
- **Forsøg:** Økologiske sortsforsøg fra Zenodo (SQLite) først; konventionelle forsøg indtastes eller læses fra PDF-tabeller,
  indtil der findes en maskinel kilde.
- **Statistik:** Danmarks Statistiks høsttabeller som sammenligningsgrundlag og grundtal i faktormodellen.
- Alt via adaptere i `src/markregister/adapters/`, gemt som kopi med kilde og hentedato (som 003).

## Konsekvenser
- **Licens:** sortsforsøgene på Zenodo er **CC BY-NC 4.0** (ikke-kommerciel). Bruges de i et produkt, der sælges (M10/F3),
  skal der aftales tilladelse med rettighedshaverne, eller modellen må ikke bygge på dem i den udgave. Vidensbasen (V11)
  gemmer derfor licensen pr. kilde, og en kilde kan slås fra.
- Datakilder kan være nede (SGAV 4/12) eller begrænse kald (DMI-prognose, Zenodo): adaptere prøver igen med pause,
  og appen arbejder videre med den gemte kopi.
- Åbne punkter: oversvømmelseskort (Klimadataportalen), maskinel adgang til nfts.dk og SortInfo, og SGAV-lagene
  gennemgås i detaljer, når serveren er oppe.
