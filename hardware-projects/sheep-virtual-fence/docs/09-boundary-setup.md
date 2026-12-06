# 09: Setting up boundaries

Open the web UI → **Fences**. There are three ways to make a fence. All produce a polygon of
up to 64 corners that is pushed to the collars over LoRa (a 64-corner fence takes about
6 downlinks, delivered within a few minutes).

## 1. Draw on the satellite map (fastest)
1. **Fences → ✏️ Draw on map.** Click the corners in order around the paddock.
2. Drag corners to adjust them. **Undo** removes the last one.
3. The panel shows area, perimeter and any problems (crossing edges, too small).
4. Name it and **Save**, then **Assign to all** (or pick the fence per collar under Flock).

Satellite images can be a few metres off and out of date. Check corners against reality with
method 2, or with an RTK survey (method 3).

## 2. Walk the line with your phone
Phones only give web pages GPS over **HTTPS** (or on localhost). The easiest way is Tailscale on
the Pi and your phone, with `sudo tailscale serve --bg 8080`. Then open the `https://…ts.net`
address on the phone.

1. **Fences → 🚶 Walk the line.** Allow location access.
2. Walk to a corner and stand still for 10 s. Press **📍 Add corner here**. It averages the last
   10 s of positions, weighted by accuracy, which typically gives ±2–4 m.
3. Repeat at every corner, then **Save**.
4. Or tick **auto-trace**: it records a point every 3 m as you walk the whole line. Press
   **Simplify** afterwards to reduce it to the real corners (1.5 m tolerance).

## 3. Import (RTK survey, QGIS, Google Earth, SW Maps…)
**Fences → Import** accepts:
- GeoJSON (`Polygon`, `LineString`, `Feature` or `FeatureCollection`, EPSG:4326 lon/lat)
- KML (the first `<coordinates>` block, e.g. a polygon drawn in Google Earth)

More than 64 points are simplified automatically. Export any fence as GeoJSON with the
**GeoJSON** button.

## Where to put the virtual line (important)
- **Put the virtual line 5–10 m inside** any real hazard: roads, rivers, cliffs, neighbours. The
  warning starts 10 m before the line (`warn_dist_m`), and GNSS error is 2–3 m.
- **Avoid sharp, narrow corners.** Sheep get trapped in a "funnel" where the warning sounds from
  two sides. Keep corner angles above about 60°.
- **Water and shelter must be well inside**, at least 20 m from the line.
- **No lines through woodland or right beside buildings.** GNSS is worse there, so the collar
  disables cues. Keep the line in open sky.
- **Moving a fence (strip grazing):** move it in steps of at most 10–20 m and leave a gap of a few
  hours before animals get there. Sheep learn the cue, not the place. Check that every collar
  shows the new version (no ⏳ in the list) before relying on it.
- In the first week of training, use the virtual fence **alongside a physical fence**
  ([docs/10](10-animal-welfare-and-legal.md)).

## Moving a fence: the safety check
**Assign to all** first checks where every sheep was last reported. If any of them are *outside*
the new fence, it lists them and asks again: those animals would immediately count as escaped (no
cues, escape alarms). Move the animals first, or move the fence in steps. You can rehearse this
in the Lab.

## Presets
**Flock → select a collar → Preset** applies the settings for a use case (training, standard,
strip grazing, conservation, tracking only) to one collar or to all ([docs/00](00-use-cases.md)).
A preset never enables the stimulus.

## Settings per collar (Flock → select → Collar settings)

| Setting | Default | Meaning |
|---|---|---|
| Warning zone | 10 m | the tone starts inside this distance, only while moving outward |
| 1 Hz GPS zone | 30 m | inside this, the collar tracks continuously (costs power) |
| Pulse only within | 2 m | a pulse is possible only this close to the line, or past it |
| Min. tone before pulse | 5 s | the warning must have played this long |
| Max position error | 5.0 m | worse fixes switch all cues off |
| Learning mode | **on** | sound only |
| Stimulus enabled | **off** | see docs/10 |
| Pulse length | 500 ms | hard cap 1000 ms |
| Max pulses per escape / per day | 3 / 20 | hard caps 3 / 20 |

## Big flocks and big fences: sync time
The base station may transmit at most 10 % of each hour (EU 869.5 MHz rules, enforced in its
firmware). A fence of **up to 24 corners reaches 100 collars within an hour**. A 64-corner fence for
100 collars takes about two hours. Keep fences simple (the walk tool simplifies automatically), and
wait until no collar shows ⏳ before you release animals onto a new strip (REQ-FUN-05).
