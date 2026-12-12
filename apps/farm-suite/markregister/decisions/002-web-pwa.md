# 002 – Web-app til mobil først (PWA)

**Status:** Besluttet (dec. 2026)

## Kontekst
Registrering skal ske på telefonen, i marken eller ved køkkenbordet, og af flere personer. Analyse sker typisk på en pc.

## Beslutning
En web-app, der er designet til mobil først, og som kan installeres på hjemmeskærmen som en PWA. Der laves ingen desktop- eller app store-app.
Siderne renderes på serveren (Jinja + htmx), og kortet vises med Leaflet.

## Begrundelse
- Én kodebase virker på telefon, tablet og pc.
- Ingen build-kæde til frontend og ingen app store.
- En PWA kan senere registrere uden net (service worker + lokal kø).

## Konsekvenser
- Telefoner kræver HTTPS for PWA og service worker, også på det lokale wifi (T0.8).
- Tunge analyser senere kan stadig laves i browseren eller som eksport.

## Alternativer
- **Desktop-app:** fravalgt, virker ikke på telefonen.
- **Native mobilapp:** fravalgt, to kodebaser og app store-distribution.
- **Single page app (React o.l.):** fravalgt for nu, fordi den kræver en build-kæde. Kan komme, hvis UI'et bliver meget interaktivt.
