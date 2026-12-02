# 08: Server setup

The server is a single Python process: FastAPI + SQLite + the serial bridge to the base station.
It runs on a Raspberry Pi Zero 2 W, any Pi, or any always-on PC.

## Raspberry Pi (Raspberry Pi OS Lite 64-bit)

```bash
sudo apt update && sudo apt install -y python3-venv git
git clone <this repo> ~/flock && cd ~/flock/hardware-projects/sheep-virtual-fence/server
python3 -m venv .venv && . .venv/bin/activate && pip install -r requirements.txt
python -m flockfence.cli init --port /dev/ttyACM0
sudo usermod -aG dialout $USER     # serial port access, then log out and back in
```

If you provisioned collars on your PC, **copy `server/.env` and `flockfence.db` to the Pi**,
because the master key must match the collars.

### Run as a service

```bash
sudo cp deploy/flockfence.service /etc/systemd/system/
sudo sed -i "s#/home/pi#$HOME#g; s#User=pi#User=$USER#" /etc/systemd/system/flockfence.service
sudo systemctl daemon-reload && sudo systemctl enable --now flockfence
journalctl -u flockfence -f
```

Open `http://<pi-address>:8080`. Viewing needs no token. To make changes, paste the **admin token**
from `server/.env` into the "Read-only" bar at the top (or under Settings), or open the **login link**
the server prints at start-up (`http://localhost:8080/#token=...`). The token is then remembered in
that browser and removed from the address bar.

## Settings (`server/.env`)

| Variable | Meaning |
|---|---|
| `FLOCK_MASTER_KEY` | 64 hex chars. Derives every collar key. **Secret. Back it up offline.** |
| `FLOCK_ADMIN_TOKEN` | Needed for any change in the UI/API |
| `FLOCK_SERIAL_PORT` | `/dev/ttyACM0` (Pi) or `COM7` (Windows) |
| `FLOCK_HTTP_HOST` / `FLOCK_HTTP_PORT` | default `0.0.0.0:8080` |
| `FLOCK_NTFY_URL` | push alerts, e.g. `https://ntfy.sh/flock-8f3k2j9x…` (pick a long random topic) |
| `FLOCK_WEBHOOK_URL` | optional JSON POST for Home Assistant, etc. |
| `FLOCK_LOW_BATT_MV` | alert threshold, default 3550 |
| `FLOCK_INACTIVITY_REPORTS` | alert after N reports with no motion (default 6 = 1 h at 10-min reports). Catches a sheep stuck on its back |
| `FLOCK_OFFLINE_MINUTES` | alert when a collar is silent this long (default 60) |

## Phone alerts with no SIM in the collars
Install the **ntfy** app (Android or iOS), subscribe to your topic, and set `FLOCK_NTFY_URL`.
Escapes, low battery, inactivity and offline collars are pushed to your phone over the farm's
internet connection.

## Remote access
Do **not** port-forward the UI to the internet. Use **Tailscale** (free for personal use) on the
Pi and your phone. That also gives you HTTPS (`tailscale serve`), which phones need for the
"walk the line" GPS feature ([docs/09](09-boundary-setup.md)).

## Backups
`flockfence.db` (SQLite) and `.env`. A nightly copy is enough:
`sqlite3 flockfence.db ".backup '/media/usb/flock-$(date +%F).db'"`.

## Windows (testing / no Pi)

```powershell
cd server
.\.venv\Scripts\Activate.ps1
python -m flockfence.cli run --port COM8
```

## Without hardware: the Lab
`python -m flockfence.cli init-demo` and then `python -m flockfence.cli run --simulate`.
Five virtual sheep walk the demo paddock using the real protocol and encryption. The 🧪 Lab tab
runs scenarios and injects faults ([docs/15](15-testing-lab.md)).
`run --port COM8 --simulate` runs the real base station **and** the Lab at the same time.

## First-run checklist
**Settings → Setup checklist** shows what is still missing: base station, fence, collars
registered and assigned, every collar heard, everything synced, phone alerts, admin token.

## Tests

```powershell
cd server; .\.venv\Scripts\python -m pytest -q
```
