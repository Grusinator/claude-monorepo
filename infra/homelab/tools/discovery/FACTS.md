# Facts format (schema 1)

Sent by the discovery image as one JSON object in `POST /facts`. Max 1 MiB.

| Field | Type | Notes |
|-------|------|-------|
| `schema` | int | must be `1` |
| `mac` | string | MAC of the NIC that PXE-booted; any common notation, stored lower case with colons |
| `system` | object | `vendor`, `product`, `serial`, `chassis` (from dmidecode, e.g. `Notebook`, `Desktop`) |
| `cpu` | object | `model`, `cores`, `threads` |
| `memory_mb` | int | installed RAM |
| `disks` | list | `name` (e.g. `nvme0n1`), `size_bytes`, `model`, `rotational` (bool), `removable` (bool), `transport` (`nvme`, `sata`, `usb`, ...), `smart_ok` (bool or null if unknown) |
| `gpus` | list | `vendor` (`NVIDIA`, `Intel`, `AMD`), `model`, `vram_mb` (int or null) |
| `nics` | list | `name`, `mac`, `driver`, `speed_mbps` (int or null), `wol` (the Wake-on-LAN modes the NIC **supports**, ethtool "Supports Wake-on" letters, e.g. `pumbg`; `g` = magic packet; `d` or empty = no Wake-on-LAN), `wired` (bool) |
| `battery` | object or null | `present` (bool), `health_pct` (int or null: full charge / design capacity) |
| `firmware` | object | `uefi` (bool), `secure_boot` (bool or null) |

The receiver adds `received_at` (ISO 8601, UTC).
