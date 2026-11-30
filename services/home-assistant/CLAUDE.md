# home-assistant

You are working on **home-assistant**: the official Home Assistant container
(home automation hub), run as-is. We don't build or change its code; this
folder only holds how it is deployed. Repo-wide rules are in the root `CLAUDE.md`.

## How it runs

- Image: `ghcr.io/home-assistant/home-assistant:stable`
- UI: http://localhost:8123 (first visit runs the onboarding wizard and creates the owner account)
- Config and database live in the Docker volume `claude-monorepo_ha-config`, mounted at `/config`.
  They are **not** in git: they hold secrets, tokens and the history database.
- Timezone is set with `TZ` in `compose.yaml`.

## Devices

Config lives in the volume, so this list is the only record in git. Keep it current.

| Device | IP | How it's added | Notes |
|--------|----|----------------|-------|
| Sonos Roam 2 | 192.168.32.6 | `sonos:` block in `configuration.yaml` (manual host) | `advertise_addr` = host LAN IP 192.168.32.8; port 1400 published for Sonos events |
| Panasonic air-to-air heat pump "TinyHouse1" | cloud | Marketplace: Panasonic Comfort Cloud (`panasonic_cc`), set up in the UI | Main entity `climate.tinyhousemain_tinyhouse1`; daily energy sensors on. Account uses 2FA, so re-auth needs a code from the user |
| Netatmo weather station (main indoor unit) | cloud | Built-in Netatmo integration, set up in the UI (OAuth via Nabu Casa account linking) | Temperature, humidity, CO2, pressure, noise (`sensor.tinyhousemain_indoor_*`). Do the OAuth step in a normal browser: in the Claude browser pane the login replaces the HA page and the setup is lost |
| Netatmo outdoor module + extra indoor module "ekstra" | cloud | Same Netatmo integration | Offline at setup (2026-11-30): the indoor module's battery is 0%, and the outdoor module isn't reaching the base station |
| Netatmo smart valve "Bedroom" + home heating schedule | cloud | Same Netatmo integration | `climate.bedroom_bedroom` unavailable at setup; `select.*_schedule` works |

## Marketplace (community integrations)

HACS is built into Home Assistant as **Marketplace** (sidebar → Marketplace). Never install
HACS by hand: Marketplace deletes `custom_components/hacs` on startup.

Before installing anything from Marketplace, review its code and its PyPI requirements
(network hosts, credential handling, eval/exec/subprocess). Then check that the installed
files match what was reviewed.

| Integration | Version | Reviewed | Notes |
|-------------|---------|----------|-------|
| Panasonic Comfort Cloud (sockless-coding/panasonic_cc) + `aio-panasonic-comfort-cloud` | 2026.11.0 | 2026-11-30, installed files hash-matched | Talks only to Panasonic (`authglb.digital.panasonic.com`, `accsmart.panasonic.com`), plus Play Store/AppBrain for the app version. Debug logging writes the access token to the log, so keep debug off. Unofficial API that imitates the Android app; may break when Panasonic changes things |

Updates show up in Settings → Updates. Review a new version's diff before installing it.

The IPs come from the router's DHCP. If a device stops responding, check whether its IP
changed; reserving fixed IPs in the router avoids this.

## Commands (from the repo root)

```powershell
docker compose up -d home-assistant
docker compose logs -f home-assistant
docker compose restart home-assistant       # after editing configuration.yaml
docker compose pull home-assistant; docker compose up -d home-assistant   # update
```

Edit config files inside the volume:

```powershell
docker compose exec home-assistant vi /config/configuration.yaml
```

## Backups

Use Settings → System → Backups in the UI, or copy the whole volume to a tar file in the current folder:

```powershell
docker run --rm -v claude-monorepo_ha-config:/config -v ${PWD}:/backup alpine tar czf /backup/ha-config.tgz -C /config .
```

## Limits while running on Windows (Docker Desktop)

- **No host networking**, so automatic discovery of devices on the LAN (mDNS, UPnP,
  Chromecast, HomeKit) mostly won't work. Add integrations manually by IP address.
- **No USB passthrough**, so Zigbee or Z-Wave dongles can't be used directly.
  The usual fix is to run the dongle in a network coordinator, or wait for the Linux laptop.
- On the Linux host later, switch to `network_mode: host` (remove `ports:`), and
  add `devices:` for any USB dongle. Move the config with the backup tar above.
