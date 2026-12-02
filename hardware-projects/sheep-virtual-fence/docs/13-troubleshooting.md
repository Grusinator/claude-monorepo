# 13: Troubleshooting and maintenance

## Collar

| Symptom | Likely cause | Fix |
|---|---|---|
| No chirp at power-up | battery polarity, PCM tripped, dead pack | check the + marking on the RAK19007 JST. Charge over USB to reset the PCM |
| `gnss ok 0` | RAK12501 loose or in the wrong slot, or something on J10 | it belongs in **slot D**; J10 must be empty (its TX1/RX1 are the GNSS UART). With an old RAK12500 set `GNSS_MODULE GNSS_UBLOX` and use slot C |
| `fix valid 0` for minutes | indoors, patch under the solar panel or upside down | patch under the GNSS window, ceramic up, sky view |
| hacc always > 5 m | multipath (trees, walls), patch partly shaded | move the fence into open sky. Consider an L1/L5 upgrade (docs/12) |
| `motion ok 0` | RAK1904 address or slot | slot C. The firmware tries 0x18 and 0x19 |
| Never appears in the UI | wrong key (re-provisioned server), not registered, out of range | re-run `tools/provision.py` for this ID and reflash. Check the server log for "unknown device" or "authentication failed" |
| "replayed/old counter" in the server log | DB restored from an old backup | `UPDATE devices SET up_counter=-1 WHERE id=…` in SQLite |
| Fence ⏳ never clears | collar out of range for downlinks (uplink OK, downlink lost) | raise the base antenna. Check the base log for TXERR (duty cycle) |
| Battery drains in winter | panel dirty, too many hours in the 1 Hz zone | clean the panel, move the fence, raise `far_interval_s` (docs/03) |
| Battery never charges in frost | expected: charging pauses below 0 °C | it resumes when warm. Check the pack sits against the throat |
| Tone too quiet | buzzer not against the thin window, passive vs active buzzer | glue the membrane to the window. It must be a *passive* transducer |
| Collar rotates on the neck | bottom pod too light, strap too loose | two-finger fit. The battery pod is the counterweight |

## Base station

| Symptom | Fix |
|---|---|
| UI pill "base OFFLINE" | USB cable, `dialout` group, wrong `FLOCK_SERIAL_PORT`. `ls /dev/ttyACM*` |
| `TXERR,-102` in the log | duty-cycle guard: too many downlinks. Usually means a fence is being re-sent to many collars at once. It recovers on its own |
| Short range | antenna not vertical, coax too long, connector water ingress. Use the coverage walk (docs/11) |

## Server log quick reference
`journalctl -u flockfence -f`. Look for `unknown device`, `authentication failed`, `replayed`,
`ALERT`.

## Maintenance schedule

| Interval | Task |
|---|---|
| Daily | read alerts. Glance at the map |
| Weekly | collar fit, skin under the electrodes, strap and buckle, battery list in the UI |
| Monthly | clean the panels (damp cloth). Check that the glands are tight. Back up the DB |
| Each season | replace silica gel if pods were opened. Check O-rings. Update firmware if needed |
| Yearly | replace straps and buckles. Check battery capacity (charge time) and replace packs below about 70 % |
| Off-season storage | batteries at about 50 %, collars dry and indoors. The firmware keeps hibernating and checking voltage |
