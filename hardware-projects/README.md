# Hardware projects

This area holds **buildable** hardware projects: robotics, IoT and other devices made from
off-the-shelf electronics, 3D-printed parts, wiring and firmware. Each project should hold
everything a person needs to build the device from scratch at home.

## Ground rules for every project

1. **No custom PCBs.** Use ready-made modules (dev boards, breakout boards, sensor modules).
   Perfboard, crimped connectors and a little soldering are fine.
2. **Balance cost against ease of assembly.** Pay a few euros more for a plug-in module if it
   saves an hour of fiddly soldering or a likely mistake. Write down the trade-off.
3. **Reproducible software.** Firmware builds from a script with pinned library versions, and
   servers start with one command.
4. **Documentation is part of the product.** The BOM, wiring, assembly, flashing, test and
   troubleshooting docs are all required.
5. **Safety and law first.** Mains voltage, high voltage, lithium batteries, radio rules and animal
   welfare are written up per project, with the safe default switched **on**.

## Standard project layout

```
<project>/
  README.md          overview, architecture picture, quick start, status
  TASKS.md           full task list (design → build → test → field), with checkboxes
  docs/              architecture, BOM, power, wiring, assembly, flashing, setup, testing, safety
  hardware/          bom.csv, enclosure (OpenSCAD/STL), wiring diagrams, print settings
  firmware/          one folder per device, with a build/flash script
  server/            backend and web UI, if any (with tests)
  tools/             calculators, provisioning, simulators
```

Copy [`_template/`](_template/) to start a new project.

## The standard task list (lifecycle)

Every hardware project goes through these phases. The template `TASKS.md` lists them in full.

1. Requirements and constraints (environment, budget, power, regulations)
2. Research existing solutions and prior art
3. System architecture (devices, radio links, backend)
4. Component selection and BOM with prices and alternatives
5. Power budget (worst case: season, temperature, duty cycle)
6. Wiring and pin mapping
7. Mechanical design: enclosure, mounting, sealing, print settings
8. Firmware: drivers, logic, power management, safety interlocks, OTA/config
9. Backend, UI and tools (provisioning, simulator)
10. Security (keys, replay protection, access control)
11. Assembly guide with photos and checkpoints
12. Flashing and provisioning guide
13. Test plan: bench, environmental, field
14. Safety, compliance and ethics
15. Field trial, maintenance and troubleshooting

## Projects

- [sheep-virtual-fence](sheep-virtual-fence/): FlockFence, a GPS virtual-fence collar for sheep
- [autostyring](autostyring/): RTK autosteer for an old tractor with AgOpenGPS (draft)
