# Vendored front-end libraries

Served from the app itself, so pages do not depend on outside servers (and the CSP stays 'self').

| Library | Version | Licence | Source | Files |
|---|---|---|---|---|
| Leaflet | 1.9.4 | BSD-2-Clause | npm `leaflet@1.9.4` | leaflet.js, leaflet.css, images/ |
| Leaflet-Geoman (free) | 2.20.8 | MIT | npm `@geoman-io/leaflet-geoman-free@2.20.8` | leaflet-geoman.min.js, leaflet-geoman.css |

Fetched with `npm pack` (integrity checked by npm), source-map comments removed. To update: `npm pack <pkg>@<version>`,
copy the same files from `package/dist`, update this table.

SHA-256:
dc71f8a6880bc3ca1bd9fa8dc5f1af48c702dc510b0a78240a07c5feed7ce935 *leaflet/leaflet.js
a7837102824184820dfa198d1ebcd109ff6d0ff9a2672a074b9a1b4d147d04c6 *leaflet/leaflet.css
e70605521038d51acef60ce5a57070d49031830551da42bb8f9f890dd6af0b07 *geoman/leaflet-geoman.min.js
a0df8e0f6301f9f71d772b2c61913bb9094ae0735fd2223ccd1aecd871ea250c *geoman/leaflet-geoman.css
