# 001 – Vi bygger markregistret selv

**Status:** Besluttet (dec. 2026)

## Kontekst
Bedriften registrerer i dag på papir. Vi har brug for en log over marker, striber, afgrøder og arbejde, som senere skal kunne
bruges til analyse og på sigt erstatte Mark Online. Der findes et modent open source-system til driftsregistrering, farmOS.

## Beslutning
Vi bygger selv i Python (FastAPI, PostgreSQL/PostGIS), som resten af monorepoet. farmOS bliver hverken forket eller integreret.

## Begrundelse
- farmOS er bygget i PHP på Drupal. Både en fork og en integration ville binde os til en anden stack end resten af repoet.
- Det, der er særligt for os, skulle vi alligevel bygge: danske afgrødekoder, opdeling i striber, AgOpenGPS-spor og danske regler.
- Domænet er lille nok til, at et eget skema er overskueligt.

## Konsekvenser
- Vi låner farmOS' grundidé: **ting med geometri** (mark, delareal, senere bed og plante) og **hændelser på dem** (aktiviteter med mængder).
- Integrationer bygges som adaptere bag et fælles interface (ports & adapters), så kernen ikke afhænger af eksterne formater.
- Vi skal selv vedligeholde login, backup og sikkerhed.

## Alternativer
- **farmOS som backend via dets JSON:API:** færre ting at bygge, men en ekstra stack og et datamodel-kompromis.
- **Fork af farmOS:** frarådet. Drupal udvides med moduler, og en fork er dyr at holde opdateret.
- **Mark Online (SEGES):** lukket system uden åbent API. Bruges evt. via en konsulent, indtil vi kan erstatte det.
