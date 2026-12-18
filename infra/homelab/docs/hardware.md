# Hardware

This is the only record of the physical setup. Keep it current.

## Inventory

| Name | Device | CPU / RAM / disk | GPU | Network | Role | Idle W | Status |
|------|--------|------------------|-----|---------|------|--------|--------|
| gw | UniFi Cloud Gateway Max (to be confirmed, question A1) | - | - | 5x 2.5 GbE | gateway, firewall, DHCP, VPN | ~10-15 (est.) | owned |
| lap1 | laptop (model?) | ? | ? | ? | bootstrap + worker (test) | ? | owned |
| lap2 | laptop (model?) | ? | ? | ? | control + worker (test) | ? | owned |
| desktop | main desktop (runs HA, markregister) | ? | ? | LAN | not in cluster (yet) | ? | owned |

Measure idle watts with a smart plug after install, and fill them in.

## The UniFi gateway

If it is a **UCG-Max**, it is a router/firewall appliance, not a compute node. It is well
suited as the network core:

- VLANs and zone-based firewall between networks.
- DHCP per VLAN, including the **Network Boot** option (next-server + boot file), which can
  point LAB machines at the PXE server. We still prefer proxy-DHCP on the bootstrap node so
  PXE config lives in git (see [provisioning.md](provisioning.md)).
- Built-in WireGuard/Teleport VPN (we use Tailscale instead, see ADR-0006, but keep one of
  these as break-glass access).
- IDS/IPS, DNS ad/threat filtering, traffic insight per client.
- Its NVMe slot is for UniFi Protect (cameras) - useful for the farm, not for the cluster.

Do **not** run cluster workloads on it. A managed UniFi switch is needed to carry VLANs to
the nodes if the gateway's own ports are not enough.

## Laptops as test nodes

Laptops are good first nodes: low idle power and a built-in UPS (the battery). Watch for:

- **Wired Ethernet is required** for PXE and reliable clustering. USB-C/USB adapters often
  cannot PXE boot; check in UEFI. Fallback: boot iPXE from a USB stick (still network install).
- **Wake-on-LAN** often only works on the built-in port and only from sleep, not from off.
- Lid closed: set `HandleLidSwitch=ignore`. Run lid open if cooling suffers.
- **Battery health**: limit charge to ~60-80 % (TLP or vendor tool) when plugged in 24/7;
  swollen batteries are a fire risk. Check them every few months.
- Turn off Wi-Fi and Bluetooth on nodes.

## What to buy next (guidance, not a decision)

Prioritise in this order; buy when a phase needs it.

1. **Managed switch with VLANs** (UniFi Switch Lite 8 PoE or similar) - phase 1.
2. **Always-on low-watt node** (mini PC with N100/N150 or a used business mini PC,
   16-32 GB RAM, NVMe; 6-12 W idle) - bootstrap + control plane. Or a Raspberry Pi 5 for
   bootstrap only.
3. **Small UPS** for gateway, switch and always-on node (~600 VA is enough) - phase 3.
4. **GPU node** (phase 6). Options, by price-performance and watts:

| Option | Usable memory for models | Idle / load W | Good for | Note |
|--------|--------------------------|---------------|----------|------|
| Used desktop + **used RTX 3090** | 24 GB VRAM | 60-90 / 350 (cap to 250) | 30B-class models fast, vision, fine-tuning small models | best value; power-limit the card; sleeps when idle |
| 2x RTX 3090 | 48 GB | 90-120 / 600 | 70B-class Q4 | needs strong PSU and cooling |
| RTX 4060 Ti 16 GB / 5060 Ti 16 GB | 16 GB | 40-60 / 180 | 8-14B models, embeddings, whisper | efficient entry |
| Unified-memory mini PC (AMD Ryzen AI Max "Strix Halo", 128 GB) | ~96-110 GB | 10-20 / 120-150 | large MoE models at moderate speed | very energy efficient; slower prompt processing; ROCm/Vulkan |
| NVIDIA DGX Spark class (128 GB) | ~120 GB | ~ / 170-240 | large models, CUDA ecosystem | expensive |

Rule of thumb: 1 W running all year is ~8.8 kWh, i.e. roughly 10-20 kr/year depending on
your price (see [energy.md](energy.md)). A machine idling at 80 W around the clock costs
~1,000-1,500 kr/year; one that sleeps 20 h a day costs a fraction.

5. **Storage nodes / disks** for Longhorn and object storage - phase 8-9.
6. **3rd control-plane node** for HA - phase 9.

## Placement and environment

- Dust and humidity in barns kill electronics: use a closed cabinet with filtered airflow,
  or keep servers in the house/office.
- Note the waste heat: a GPU node at full load is a ~300-600 W heater. Place it where that
  heat is useful in winter (office, workshop, wood drying) and not a problem in summer.
