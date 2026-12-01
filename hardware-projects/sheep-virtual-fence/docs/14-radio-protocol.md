# 14: Radio protocol (FlockFence v1)

Implementations: [`firmware/collar/src/proto.cpp`](../firmware/collar/src/proto.cpp) and
[`server/flockfence/protocol.py`](../server/flockfence/protocol.py). Tests:
`server/tests/test_protocol.py`. **Change both together.**

## Physical layer

| | |
|---|---|
| Frequency | 869.525 MHz (EU863-870 sub-band g3: 10 % duty cycle, ≤ 500 mW ERP) |
| Modulation | LoRa SF9, BW 125 kHz, CR 4/5, preamble 8, explicit header, CRC on |
| Sync word | 0x12 (private network) |
| TX power | collar +20 dBm, base +22 dBm |

Outside the EU, change `LORA_FREQ_MHZ` (collar and base) and the duty-cycle limit for your
region, for example US915 at 915.0 MHz.

## Frame

```
 0      1      2..3        4..7         8 .. 8+n-1        8+n .. 8+n+15
┌──────┬──────┬───────────┬────────────┬─────────────────┬───────────────┐
│ 0xF1 │ type │ device_id │ counter    │ ciphertext (n)  │ Poly1305 tag  │
│      │      │ u16 LE    │ u32 LE     │                 │ 16 bytes      │
└──────┴──────┴───────────┴────────────┴─────────────────┴───────────────┘
   └────────── header = AAD (authenticated, not encrypted) ──┘
```

- AEAD: **ChaCha20-Poly1305 (RFC 8439)**.
- Nonce (12 bytes): `device_id u16 LE | direction u8 (0 = up, 1 = down) | 0x00 | counter u32 LE | 00 00 00 00`.
- Per-device key: `HMAC-SHA256(master_key, "flockfence-device-key" || device_id u16 LE)`.
  The master key stays on the server. Each collar only gets its own derived key
  (`tools/provision.py`).
- Replay protection: the receiver rejects a counter that is not greater than the last one it
  accepted for that device and direction. The collar reserves counter blocks of 256 in flash, so
  its counter keeps rising across reboots. The server stores its downlink counter in SQLite.
- All integers are little-endian. Latitude and longitude are degrees × 10⁷ (int32).

## Uplink payloads

### 0x01 STATUS (30 bytes): every `report_interval_s`
| Field | Type | Notes |
|---|---|---|
| lat, lon | i32, i32 | last good fix |
| hacc_dm | u16 | horizontal accuracy, decimetres |
| dist_dm | i16 | signed distance to boundary in dm, + inside. −32768 = unknown |
| batt_mv | u16 | |
| temp_c | i8 | MCU die temperature |
| sats | u8 | |
| state | u8 | 0 NO_FENCE, 1 SAFE, 2 NEAR, 3 WARNING, 4 ESCAPED, 5 NO_FIX, 6 HIBERNATE |
| flags | u8 | b0 fix valid, b1 stimulus armed, b2 learning mode, b3 economy, b4 critical battery, b5 moving, b6 disarmed by command, b7 accelerometer OK |
| fence_ver | u16 | committed fence version (0 = none) |
| cfg_ver | u16 | |
| warn_today, pulse_today | u16, u16 | counters since UTC midnight |
| activity | u16 | seconds with motion since the last STATUS |
| uptime_h | u16 | |

### 0x02 EVENT (14 bytes): sent immediately
`code u8, arg u8, lat i32, lon i32, dist_dm i16, batt_mv u16`

| code | Event | arg |
|---|---|---|
| 1 | WARNING_START | — |
| 2 | TURNED_BACK | — |
| 3 | PULSE | pulse number within the event |
| 4 | ESCAPED | 0 = more than 5 m outside, 1 = max pulses reached, 2 = outside for 60 s |
| 5 | RETURNED | — |
| 6 | LOW_BATTERY | 1 economy, 2 critical, 3 hibernate |
| 7 | GNSS_LOST | — |
| 9 | STIM_INHIBITED | 1 poor fix, 2 not armed or learning, 3 limit reached, 4 battery, 5 too soon |
| 10 | FENCE_APPLIED | — |
| 11 | CONFIG_APPLIED | — |

### 0x03 HELLO (7 bytes): at boot
`fw_version u16, reset_reason u8, fence_ver u16, cfg_ver u16`

### 0x05 PULL (7 bytes): asks for the next pending downlink
`fence_ver u16, cfg_ver u16, rx_fence_ver u16, next_chunk u8 (0xFF = none in progress)`

## Downlink payloads

The first byte of every downlink is `dl_flags`. Bit 0 (**MORE**) means more is pending: the
collar answers with PULL and opens another receive window. There are at most 12 downlinks per
session.

| Type | Payload |
|---|---|
| 0x81 ACK | `dl_flags u8, unix_time u32` |
| 0x82 CONFIG | `dl_flags, cfg_ver u16, warn_dist_m u8, near_dist_m u8, pulse_dist_m u8, cfg_flags u8 (b0 stimulus enabled, b1 learning mode), report_interval_s u16, far_interval_s u16, rest_interval_s u16, pulse_ms u16, min_audio_ms u16, max_pulses_event u8, max_pulses_day u8, max_hacc_dm u16` (21 bytes) |
| 0x83 FENCE_CHUNK | `dl_flags, fence_ver u16, chunk_idx u8, chunk_count u8, total_vertices u8, n u8, n × (lat i32, lon i32)`. At most 12 vertices per chunk and 64 per fence. `total_vertices = 0` clears the fence |
| 0x84 COMMAND | `dl_flags, cmd u8, arg u16`. 1 LOCATE (arg = seconds), 2 DISARM, 3 REARM, 4 REBOOT, 6 CLEAR_ESCAPE, 7 TEST_TONE |

The collar **clamps every config value** to hard limits compiled into the firmware
(`config.h`: pulse ≤ 1000 ms, ≥ 5 s between pulses, ≤ 3 pulses per event, ≤ 20 per day).
The server cannot raise them.

## Timing

```
collar: TX uplink ─┐ RX window 2 s ─────────────┐  (MORE?) TX PULL ─┐ RX 2 s …
base:              └► USB "RX,…" ─► server ─► "TX,…" ─► LoRa ─────┘
```

The server has to answer within about 1.5 s. Typically it takes 50–100 ms, plus 350 ms of airtime.

## Base station serial protocol (USB CDC, 115200 baud, lines end with `\n`)

| Direction | Line |
|---|---|
| base → host | `RX,<rssi dBm>,<snr dB>,<hex frame>` |
| host → base | `TX,<hex frame>` → base replies `TXOK,<airtime ms>` or `TXERR,<code>` |
| host → base | `PING` → `PONG,flockbase,<fw>` |
| base → host | `BOOT,flockbase,<fw>` at start-up, `#…` for debug text |
