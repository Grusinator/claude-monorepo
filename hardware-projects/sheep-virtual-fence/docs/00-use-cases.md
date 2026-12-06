# 00: Use cases

Who uses FlockFence, for what, and what that means for the setup. Each use case maps to a
**configuration preset** in the web UI (collar → Settings → Preset) and to a **Lab scenario** you
can rehearse without hardware ([docs/15](15-testing-lab.md)).

## Users
- **Small sheep farmer** (20–150 ewes, part-time). Wants fewer hours spent building and moving
  fences and fewer escapes, and a phone alert when something is wrong. Low tolerance for fiddly
  tech: the setup must be "install once, then mostly the app".
- **Conservation grazier** (*naturpleje*). Sheep graze heath, dunes, wet meadows and nature areas
  where permanent fences are unwanted, expensive or not allowed. Animals are visited less often,
  so welfare alarms matter more than fine control.
- **Hobby keeper** with a few sheep. Mainly tracking, the "where is she?" locate beep, and
  theft/escape alerts. Often sound-only.

## Use cases

| # | Use case | What happens | Needs | Preset |
|---|---|---|---|---|
| U1 | **Training** a flock to the cue | Virtual line 2–5 m inside a physical fence. Animals learn that the tone means "turn" | Sound only, short warning zone, daily per-animal pulse/warning counts | `training` |
| U2 | **Permanent virtual paddock** | Day-to-day containment where a physical fence is missing or broken | Reliable cue, escape alarm, battery that lasts the winter | `standard` |
| U3 | **Strip / rotational grazing** | Fence moved every few days to a fresh strip | Fast fence editing and move-in-steps workflow, quick sync, more 1 Hz time near the line | `strip_grazing` |
| U4 | **Conservation grazing**, remote | Large irregular areas, few visits | Long battery life, inactivity (cast sheep) and offline alarms, wide warning zone | `conservation` |
| U5 | **Tracking only** | Find animals, detect theft/escape, monitor activity | No cues at all, low power | `tracking_only` |
| U6 | **Find a sheep** | Lambing or illness: locate a specific animal | Locate beep command, last position and track | (command) |
| U7 | **Welfare watch** | Sheep stuck on its back, ill or lame | Activity per report, "no movement" alarm, activity trend | (all presets) |
| U8 | **Gathering** | Moving the flock to another paddock | Assign the new fence to the whole flock in one action. Escapes during the move are expected | (fence assign) |

## Presets (applied per collar or to all)

| Setting | training | standard | strip_grazing | conservation | tracking_only |
|---|---|---|---|---|---|
| learning mode (sound only) | **on** | on* | on* | on* | on |
| warning zone (m) | 6 | 10 | 8 | 15 | 3 |
| 1 Hz zone (m) | 20 | 30 | 25 | 35 | 8 |
| min tone before pulse (ms) | 5000 | 5000 | 5000 | 8000 | 30000 |
| report every (s) | 300 | 600 | 600 | 900 | 900 |
| fix when grazing (s) | 20 | 30 | 30 | 60 | 120 |
| fix when resting (s) | 600 | 900 | 900 | 1800 | 1800 |

\* A preset never switches the stimulus on. That is always a separate, explicit, confirmed step
([docs/10](10-animal-welfare-and-legal.md)). `tracking_only` uses a 3 m zone and a 30 s minimum
tone, which together make cues practically never happen, and it keeps the stimulus off.

## What this changes in the setup
- **The first-run setup checklist** in the UI (Settings) walks through: base station connected →
  fence drawn → collars registered → alerts configured → a test report received from each collar.
- **Training comes first** (U1) for every new animal. The preset defaults reflect that.
- **Remote sites** (U4) need the base antenna high, and the coverage walk in docs/11. Check it with
  the Lab's "radio dead zone" scenario first, so you know what missing data looks like in the UI.
- **Strip grazing** (U3): move the line in steps of 10–20 m. A collar shows ⏳ until it has the
  new fence. Don't release the animals onto the new strip before every collar has synced.

## Not covered (v1)
- Exclusion zones *inside* a paddock (a pond, a tree plantation). Workaround: draw the paddock
  boundary around them as one polygon with a notch.
- Herding / virtual moving of animals.
- Cattle and goats (different collar size, stimulus and research basis).
