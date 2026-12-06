# 10: Animal welfare, training, and legal

**Read all of this before you put a collar on an animal, and before you enable the stimulus.**

## Legal status: check before using the stimulus

Electric stimulation collars are regulated differently in different countries:

- **Some countries allow approved virtual fencing systems for livestock.** Norway, for example,
  has allowed Nofence for years.
- **Others ban electric collars, or allow virtual fencing only with a permit or as a trial.**
  In **Denmark**, electric collars are generally prohibited under animal welfare legislation,
  and virtual fencing has been handled through specific permits and trials. **Ask the Danish
  Veterinary and Food Administration (Fødevarestyrelsen) before enabling the stimulus.**
  Rules change, so check the current position yourself. This document is not legal advice.
- A home-built stimulus device is not an approved product. Even where commercial virtual
  fencing is legal, your own build may need separate approval.

**The default build is legal to run almost anywhere: sound-only mode (`learning_mode = on`,
`stimulus = off`).** Sound-only virtual fencing works less reliably than sound plus pulse, but it
still gives you tracking, geofence alerts, escape alarms and inactivity alarms. You can also leave
out the pulse hardware completely (HV1 and its parts in the BOM).

## How the cue system is designed (and why)

Research on virtual fencing finds that welfare depends on the animal being able to **predict**
and **control** the stimulus. FlockFence enforces this in firmware and hardware:

| Principle | Implementation |
|---|---|
| Predictable: a warning always comes first | at least 5 s of rising tone (hard minimum 3 s) before any pulse |
| Controllable: turning back always works | the tone stops as soon as the animal stops or turns. No pulse unless it is moving outward |
| No punishment for being outside | never a pulse more than 5 m beyond the line. An escaped animal is left alone and an alarm goes to you |
| Limited exposure | ≤ 3 pulses per escape, ≤ 20 per day, ≥ 5 s apart, pulse ≤ 1 s (hard limits in `config.h`, not changeable from the server) |
| Never on bad data | no cues when position accuracy is worse than 5 m, with fewer than 6 satellites, or when the fix is older than 3 s |
| Fail-safe hardware (Stimulus option) | Two channels in series: the main MCU and an independent ATtiny85 supervisor must both agree. A stuck or toggling line gives no pulse, and a hang is cut at 1.1 s. Watchdog reset, gate pull-downs, boot hold-off (docs/04, docs/16) |
| Low energy | target ≤ 0.2 J per pulse into 500 Ω (Nofence's published figure), far below electric fence energisers (limit 5 J) |
| Low battery | below 3.35 V the stimulus is disabled automatically (sound only) |

## Measuring the pulse (required before enabling)

The generic "mini HV module" in the BOM has **unspecified output**. You must measure it.

1. Load: a 500 Ω, 10 W or higher resistor between the electrodes (the IEC 60335-2-76 standard
   load for fence energisers).
2. Measure: an oscilloscope with a 1000:1 HV probe across the resistor.
   Energy E = Σ V(t)² / 500 Ω · Δt over one pulse burst.
3. Pass criteria: **E ≤ 0.2 J per burst** and peak voltage ≤ about 5 kV into 500 Ω.
   If the energy is too high, shorten `pulse_ms` (300 ms), add series resistance on the module's
   **input** side (1–2 Ω), or choose another module.
4. Without a scope: a digital electric-fence tester shows the peak kV, but not energy.
   This is only a sanity check, so treat the unit as **not commissioned**.
5. Bench command (with stimulus enabled for that collar in the UI, and the load fitted):
   type `STIMTEST YES` in the serial console. **Never test on people or animals.**

## Training protocol (adapted from published virtual-fencing practice)

Animals learn the sound cue in a few days if training is done well:

1. **Days 1–2: collar only.** Fit the collars in a familiar paddock and keep **learning mode on**.
   Check the fit daily (two fingers under the strap). Watch for rubbing.
2. **Days 3–7: virtual line along a physical fence.** Draw the virtual line **2–5 m inside an
   existing electric or physical fence**, so the sheep meet the tone right before the familiar
   physical barrier. If stimulus is legal and you have enabled it, it can be switched on here.
   Most animals then learn to turn on the tone.
3. **Watch the data.** Per animal, the number of pulses per warning should drop sharply within
   2–4 days (Events tab, "today" counters). Animals that keep receiving pulses after a week, or
   that show stress (repeated escapes, not eating, staying in one corner), should come off the
   virtual fence. Not every animal is suitable.
4. **After that**, the virtual line can move away from physical fences. Keep the alerts on.

### Sound-only training in a pen (v1)
Without a pulse, the tone has no built-in consequence, so it has to be *taught* against a real
barrier, and some animals will learn to ignore it. Treat the physical fence as the barrier, and the
tone as a training aid you measure:

1. **Pen with a sound physical fence** (electric netting is ideal) close to the farm. Draw the
   virtual line **2–3 m inside** it, and use the `training` preset.
2. Let the flock meet the tone right before the physical fence for **1–2 weeks**. The fence's own
   consequence is what the tone comes to predict.
3. **Measure per animal** in the Events tab: TURNED_BACK versus WARNING_START. Animals that turn on
   the tone most of the time are candidates for paddocks with a weaker physical boundary. Animals
   that walk on to the fence every time are not.
4. Retrain periodically: a tone that is never followed by anything fades. Put the virtual line
   along a real fence for a few days every month.
5. Off-site fields: use the collars for **tracking and alarms** (escape, no movement, offline,
   battery). Keep the physical fences; the virtual line is an early-warning tripwire inside them.

## Do not use on
- Lambs or small, young animals, unless the collar fits properly and the weight is acceptable
  (adult ewes 50+ kg: about 400 g of collar is under 1 % of body weight)
- Sick, injured, heavily pregnant or lambing ewes
- Animals with long wet fleece over the electrodes (the pulse does not reach them, which makes the
  cue unpredictable). Shear the neck area or use sound-only mode.
- Near roads or railways where a single failure would be dangerous. Use physical fences there.

## Breakaway and entanglement
- The plastic side-release buckle is the **weak link**. If a collar catches on something, it
  should open before the animal is injured. Do not replace it with metal.
- The cable along the strap is zip-tied flat. Check it weekly.

## Monitoring duties (you, the keeper)
- Read alerts at least twice a day. **Escapes and inactivity alarms need a human.** An
  "inactive" sheep may be cast (on its back), which can be fatal within hours.
- Weekly: check collar fit, skin under the electrodes, strap wear, battery levels and panel
  cleanliness.
- Keep a log of pulses per animal (the server stores it). Authorities may ask for it.

## Electrical and battery safety (people)
- The pulse module produces high voltage. Keep it unplugged while the pod is open, and never
  power it on the bench without the test load.
- Lithium-ion pack: protected pack only. Don't puncture, crush or short it. Store it at about 50 %
  charge if the collars are unused for months.
