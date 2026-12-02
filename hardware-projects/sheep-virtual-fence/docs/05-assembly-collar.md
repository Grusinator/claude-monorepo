# 05: Collar assembly

Time: about 2.5 h for the first collar and about 1 h each after that (excluding printing).
Read [04-wiring](04-wiring.md) first, and keep it open while you work.

> ⚠️ **Lithium battery:** never short the pack, never solder to cells, and charge only through the
> bq24074. ⚠️ **High voltage:** the pulse module stays **unplugged** until bench step 11 of
> [docs/11](11-testing-and-commissioning.md).

## Tools and consumables
Soldering iron, solder, flux, multimeter, wire stripper, flush cutters, heat gun and heat shrink,
3D printer, small screwdrivers, double-sided foam tape, neutral-cure silicone or hot glue,
conformal coating, clear UV-stable sealant (for the panel).

## A. Print and prepare the enclosure
1. Print the parts ([PRINTING.md](../hardware/enclosure/PRINTING.md)): `top_base`, `top_lid`,
   `bottom_base`, `bottom_lid`.
2. Fit the heat-set inserts in both lids, press the O-ring cord into the grooves, and leak-test
   the empty pods.
3. Fit a cable gland in each pod (nut inside).

**Checkpoint:** an empty pod stays dry after 5 min under water.

## B. Program first (before anything is sealed)
4. Snap the **RAK4631** onto the **RAK19007** core slot and screw it down with the M1.2 screws from
   the kit. Snap **RAK12501** (GNSS) into **slot D** and **RAK1904** into **slot C**. Leave slots A and B empty ([docs/04](04-wiring.md)). Connect the
   **LoRa antenna** to the IPEX connector marked LoRa, and the **GNSS patch** to the RAK12501.
   **Never power the board without the LoRa antenna fitted.**
5. Provision and flash the board over USB-C, following [07-firmware-flashing](07-firmware-flashing.md).
   Open the serial monitor and type `DIAG`. You should see `gnss ok 1` and `motion ok 1`.
   Take it outdoors and wait for `fix valid 1`.

**Checkpoint:** the collar appears in the web UI (with the base station running) and shows a position.

## C. Top pod electronics
6. **Charger (bq24074):**
   - Cut the **THERM** jumper trace on the back of the board (check with a meter that THERM no
     longer connects to GND).
   - Solder the panel leads to the board's DC/solar input pads: red to +, black to −. The panel
     leads pass through the hole in the lid, so feed them through first.
   - Solder a 4-pin JST-PH pigtail as the **pod-to-pod connector**: BAT+ and GND to the bq24074
     BAT pads, THERM to the THERM pad, and STIM as a loose wire for step 8.
   - Solder a 2-pin JST-PH pigtail between the same BAT+/GND and the **RAK19007 battery
     connector**. **Check polarity with a meter against the + marking on the RAK19007 before you
     plug it in.**
7. **Buzzer driver (PB1):** build it as shown in [04-wiring](04-wiring.md#pb1-buzzer-driver-top-pod)
   (R1, Q1, D1). Wire IN to **J11 pin 2 (IO1)**, GND to **J12 pin 2**, and VBAT to BAT+.
   Solder short wires to the header pads, or use 2.54 mm headers and Dupont housings.
   **Leave J10 unconnected:** its TX1/RX1 pins carry the GNSS UART.
8. *(Stimulus option)* **STIM line:** wire **J11 pin 1 (AIN1)** to the STIM core of the pod-to-pod
   connector. In v1 leave the STIM core unconnected at both ends.
9. Glue the **buzzer** behind the thin "buzzer window" in the long wall with silicone, membrane
   facing the wall.
10. Put the RAK19007 between the cradle rails on a strip of foam tape. Fix the bq24074 and PB1 with
    foam tape. Stick the **LoRa FPC antenna** flat on the inner side wall that faces away from the
    gland, as far from the battery wires as possible.
11. Stick the **GNSS patch** under the **GNSS window** at the end of the lid, ceramic side up.
    It must not sit under the solar panel.
12. Press a 5 g silica gel bag into a corner.

## D. Bottom pod
> **v1 (Sound):** skip steps 13–15. Print the bottom pod with the default `electrodes = false`
> (no holes), and leave the STIM core of the pod cable unconnected (tape it back).

13. *(Stimulus option)* **Electrodes:** push the M5 bolts through from the skin side with a washer, add the inner
    washer and nut, and fit the ring terminal on the HV wire under a second nut. Tighten firmly.
    The cap nuts go on the outside.
14. *(Stimulus option)* **Pulse gate (PB2 rev3):** build it as shown in
    [04-wiring](04-wiring.md#pb2-two-channel-pulse-gate-rev3-bottom-pod-sound--stimulus-variant-only).
    Solder both AO3400A onto their SOT-23 adapters first, using plenty of flux. Fit a DIP-8 socket
    for U6, and plug in the **programmed** ATtiny85 ([docs/07](07-firmware-flashing.md#pulse-supervisor-attiny85)).
    Check with a meter that each gate reads about 100 kΩ to GND.
15. *(Stimulus option)* **HV module:** solder its input leads: + to F1/C3, − to Q2 drain (Q2 source goes to Q3 drain). Run the two HV output wires
    to the electrode ring terminals, at least 10 mm apart. Leave the **HV module input
    unplugged** (or one input lead unsoldered) until bench testing.
16. **Battery:** tape the 10 k NTC to the middle of the pack (if your pack has none built in).
    Wire the pack + to BAT+, − to GND, and the NTC between THERM and GND. Bring BAT+, GND, THERM
    and STIM to a 4-pin JST-PH that matches the top pod's.
17. Pack the battery in foam so it cannot move. Fill the electrode potting cups with neutral-cure
    silicone. Add a silica gel bag.

## E. Join, coat, close
18. Thread the **4-core PUR cable** through both glands (about 25 cm between the pods for an
    adult ewe; adjust for your breed) and terminate it on the JST-PH pigtails, using the
    colour code red BAT+, black GND, white STIM, green THERM.
19. Plug everything in. The collar boots with **1 chirp** (no fence yet) or 2 (fence stored).
    Run bench tests 1–10 of [docs/11](11-testing-and-commissioning.md).
20. **Conformal coat** the boards (not connectors, antenna connectors, the GNSS patch or the buzzer
    membrane). Let it dry as the can says.
21. **Solar panel:** run a bead of clear UV-stable sealant around the recess, press the panel in,
    seal the lead hole from inside, and run a fillet around the panel edge outside.
22. Close both pods with M3×25 screws from the underside. Tighten in a cross pattern until the lid
    seats evenly on the O-ring. Do not over-tighten (ASA inserts).
23. Tighten the cable glands.

## F. Strap
24. Thread the 38 mm webbing through the strap loops: top pod → around one side of the neck →
    bottom pod → around the other side → side-release buckle → tri-glide for adjustment.
25. Zip-tie the 4-core cable to the webbing every 5 cm with a little slack. The cable must not
    form a loop that a leg or a branch can catch.
26. **Fit on the sheep:** two fingers must fit flat between the strap and the neck. The top pod sits
    just behind the ears, and the bottom pod with its electrodes sits under the throat, where both
    electrodes touch skin through the wool. Re-check the fit after 1, 3 and 7 days.

## Labelling
Write the **collar ID** on both pods with a paint marker, and keep a list of ID → ear tag.
