# 06: Base station assembly and installation

Time: about 1.5 h plus mounting.

## Parts
RAK4631 + RAK19007, 868 MHz fibreglass antenna (5–6 dBi, N-female), N-bulkhead-to-IPEX pigtail,
N-male–N-male coax (keep it short), IP65 box, Raspberry Pi Zero 2 W (or Pi 4) with SD card,
PoE splitter + injector, cable glands, mast clamp.

## Where to put it
- **Height beats everything.** Put the antenna 1–3 m above the roof ridge of the highest building,
  with a clear view over the pastures. Every few metres of height adds a lot of range over hills
  and hedges.
- **Short coax.** 1 m of RG-58 loses about 0.5 dB at 868 MHz, and 10 m loses about 5 dB. Put the
  box on the mast next to the antenna and bring one Ethernet cable (PoE) down to the house.
- Expected range at SF9: 2–5 km to collars in open country, and less through woodland. Check it
  with the coverage walk in [docs/11](11-testing-and-commissioning.md#coverage-walk).

## Steps
1. **Flash the base station** before installing it: `firmware/scripts/build.ps1 base-station -Port COMx`
   ([docs/07](07-firmware-flashing.md)). Open the serial monitor at 115200 baud and type `PING`.
   It should answer `PONG,flockbase,1.0`.
2. Drill the box: one N-bulkhead hole (16 mm) in the **bottom** face (water runs off), one cable
   gland for the Ethernet cable, and a small vent hole with a breathable membrane or a drip loop.
3. Mount the N bulkhead and connect the IPEX end to the RAK4631 **LoRa** connector.
   **Never power the RAK4631 without the antenna connected.**
4. Fix the RAK19007 and the Pi on a plastic plate with foam tape or M2.5 standoffs.
5. Connect the PoE splitter → Pi power, and Pi USB (OTG port on a Zero) → RAK19007 USB-C.
   The RAK is powered over USB, so no battery is needed.
6. Install the server on the Pi ([docs/08](08-server-setup.md)). The base station shows up as
   `/dev/ttyACM0`.
7. Mount the antenna vertically on the mast clamp, then connect the coax with a drip loop.
   Wrap the N connectors with self-amalgamating tape.
8. Connect the Ethernet cable to the PoE injector, then to your router.

## Legal note (EU)
869.4–869.65 MHz allows **500 mW ERP** and a **10 % duty cycle**. The firmware runs at +22 dBm
(about 160 mW). With a 5.8 dBi antenna (about 3.7 dBd) and 0.5 dB cable loss that is about
26 dBm ERP, below the 27 dBm limit. **Do not use an antenna above 6 dBi with +22 dBm.**
The base station firmware stops transmitting at 330 s per hour (below 10 %).
