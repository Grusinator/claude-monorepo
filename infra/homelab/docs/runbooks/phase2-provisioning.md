# Runbook: phase 2 - the Pi as boot server, discovery and laptop installs

Steps marked **(you)** need your hands, accounts or UEFI screens. Everything else is a command.
Ansible runs from **WSL (Ubuntu) on your PC**. It does not run on Windows itself.

Expected time: Pi setup ~1 hour (mostly the 3 GB Ubuntu download); each laptop after that
~20-30 minutes, without touching a keyboard on it.

## 0. Before you start

- Phase 1a is done: the UCG is behind the ZTE, the lab switch is on the UCG LAN, and you know the
  **LAN subnet** (UniFi default: `192.168.1.0/24`) - see phase 1a in [TASKS.md](../../TASKS.md).
- **(you)** In UniFi, give the Pi a **fixed IP** (DHCP reservation), e.g. `192.168.1.2`.
- **(you)** A USB stick of 32 GB or more for the Pi.
- Your PC must reach the Pi: be on the UCG LAN (cable or UniFi Wi-Fi), or use Tailscale later.

## 1. Flash the Pi **(you)**

1. Raspberry Pi Imager on the PC -> *Raspberry Pi 3* -> **Raspberry Pi OS Lite (64-bit)** -> the
   USB stick.
2. Edit settings: hostname `pi`; user **`ops`** (any password, it is locked by Ansible later);
   locale `Europe/Copenhagen`, keyboard `dk`; **no Wi-Fi**.
   Services: SSH on, **public-key authentication only**, paste the key from `ssh_keys/ops-pc.pub`.
3. A **Pi 3B+** boots from USB as it is. A **Pi 3B** needs USB boot switched on once: boot it from
   an SD card with `program_usb_boot_mode=1` in `config.txt`, then remove the SD card.
4. Cable the Pi to the lab switch and power it on. Check from WSL: `ssh ops@192.168.1.2 hostname`.

## 2. Tell the inventory about the network

In `inventory/bootstrap.yaml` set `ansible_host: 192.168.1.2`. In `inventory/group_vars/all.yml`
set `lab_subnet: 192.168.1.0/24`. Commit both changes in a PR.

## 3. Tools in WSL (once)

```bash
cd /mnt/c/Users/<you>/repo/claude-monorepo/infra/homelab/ansible
python3 -m pip install --user uv
~/.local/bin/uv venv -p 3.12 ~/.venvs/homelab
~/.local/bin/uv pip install -p ~/.venvs/homelab -r requirements-dev.txt
source ~/.venvs/homelab/bin/activate
ansible-galaxy collection install -r requirements.yml
# The repo is on a Windows drive, which Ansible counts as "world writable", so it ignores
# ansible.cfg there unless told explicitly:
export ANSIBLE_CONFIG=$PWD/ansible.cfg
```

Run `source ~/.venvs/homelab/bin/activate` and the `export` again in every new WSL shell.

## 4. Secrets: Tailscale key with SOPS (optional for the first run)

Without a key, Tailscale is installed but not joined. You can add the key later.

1. **(you)** In the Tailscale admin console, add the tags `tag:bootstrap` and `tag:lab-node` to the
   ACL (`tagOwners`). Then create an auth key that is **reusable** and **pre-approved** and has those tags.
2. Create an age key on the PC (once). Keep a copy offline:
   `sudo apt install age && age-keygen -o ~/.config/sops/age/keys.txt`
3. Install `sops` (a release from github.com/getsops/sops). Add `infra/homelab/.sops.yaml` with
   your age **public** key:
   ```yaml
   creation_rules:
     - path_regex: .*\.sops\.yaml$
       age: age1...your-public-key...
   ```
4. `sops inventory/group_vars/all.sops.yaml` and write `tailscale_authkey: tskey-auth-...`.
   Only the encrypted file goes in git.

## 5. Configure the Pi

```bash
ansible-playbook playbooks/bootstrap.yml --check --diff   # dry run first: read it
ansible-playbook playbooks/bootstrap.yml                  # PXE still off (pxe_enabled: false)
ansible-playbook playbooks/bootstrap.yml                  # second run: expect changed=0
```

The first dry run reports some errors. That is normal: those tasks need packages that the dry run
does not really install (dnsmasq, nginx and so on).

The firewall step stops on its own if your SSH session comes from outside the lab network or
Tailscale. It would otherwise lock you out.

Check that the Pi answers:

```bash
curl http://192.168.1.2/health                           # ok
curl "http://192.168.1.2/boot?mac=aa-bb-cc-dd-ee-ff"     # an iPXE script that starts discovery
```

Then **switch PXE on**. Set `pxe_enabled: true` in `inventory/group_vars/bootstrap.yml` and run the
playbook again. This run downloads Ubuntu (~3 GB) and Alpine (~60 MB) once.

The playbook refuses to start PXE unless the Pi's address is inside `lab_subnet`. PXE must never
answer on another network.

## 6. Each laptop: UEFI settings **(you)**

In the firmware setup (often F2 or F1 at power-on):

- **Network boot / PXE (IPv4): on.** Put network boot **first** in the boot order. Then a reinstall
  needs no keyboard. While nothing is to be installed, the Pi answers "local disk" and the boot
  goes on after a few seconds.
- **Secure Boot: off** (iPXE is not signed).
- **Wake-on-LAN: on** (sometimes called "Power on by LAN" / "Wake on LAN from S4/S5").
- If you see the option, **"Restore on AC power loss": power on**.

## 7. Discover a laptop

1. Cable it to the lab switch and power it on. It PXE-boots, shows
   `homelab: unknown machine ... running discovery`, collects facts in RAM and powers itself off.
   It does **not** touch its disk.
2. Fetch the facts to the PC and make the proposal:
   ```bash
   mkdir -p ~/incoming
   ssh ops@192.168.1.2 'sudo tar -C /var/lib/homelab-boot/facts -cf - .' | tar -xf - -C ~/incoming
   cd ../tools/discovery
   uv run homelab-discovery propose --facts ~/incoming --inventory ../../inventory \
       --hardware-md ../../docs/hardware.md                          # dry run: read the warnings
   uv run homelab-discovery propose --facts ~/incoming --inventory ../../inventory \
       --hardware-md ../../docs/hardware.md --facts-store ../../discovery/facts --write
   ```
3. Review the new `inventory/nodes/<host>.yaml`, the facts copy and the `docs/hardware.md` row.
   Commit them in a PR.

## 8. Install Ubuntu on a laptop

This **wipes `install_disk`**. Check that it is the right disk in the node file.

1. In `inventory/nodes/<host>.yaml` set `install_generation: 1` (later: 2, 3, ... for each
   reinstall). Commit it.
2. Update the Pi's boot configuration: `ansible-playbook playbooks/bootstrap.yml`
   (only `config.json` changes).
3. Power the laptop on (or wake it: `wakeonlan <mac>`). It PXE-boots and installs Ubuntu unattended:
   about 5 minutes to load the ISO from the Pi, then 10-15 minutes to install. It reboots, and the
   Pi now answers "local disk" for it.
4. Find its IP address. Either use the UniFi client list, or run
   `ssh ops@192.168.1.2 "grep <mac-with-dashes> /var/log/nginx/access.log | tail -1"`.
   Put it in the node file as `ansible_host`. A DHCP reservation in UniFi keeps it fixed **(you)**.
5. Configure the node:
   ```bash
   ansible-playbook playbooks/node.yml -l <host> --check --diff
   ansible-playbook playbooks/node.yml -l <host>
   ansible-playbook playbooks/node.yml -l <host>    # expect changed=0
   ```
6. Write down the time from power-on to the last run, for acceptance criterion 7 (under 30 minutes).

**RAM:** the Ubuntu installer loads the whole ISO (~3 GB) into RAM. Laptops with less than 8 GB
may fail here. If one does, tell Claude: the fix is to unpack the ISO on the Pi and boot from that.

## When something goes wrong

| Symptom | Look at |
|---------|---------|
| Laptop does not PXE-boot at all | UEFI network boot and Secure Boot; on the Pi: `journalctl -u dnsmasq -f` (logs every PXE request) |
| iPXE starts but "boot server not reachable" | `systemctl status homelab-boot nginx`; `curl http://<pi>/health` |
| Install failed twice, now boots local disk | `sudo cat /var/lib/homelab-boot/state.json` and the laptop's screen. Fix the cause, then **bump `install_generation`** to try again |
| Discovery: "FAILED to send the facts" | Pi reachable? `journalctl -u homelab-boot`; the laptop retries for 5 minutes before powering off |
| Node playbook cannot connect | IP changed (reserve it in UniFi); host key changed after a reinstall: `ssh-keygen -R <ip>` |

The Pi's state (`/var/lib/homelab-boot/`) can be rebuilt. If it is lost, the worst case is that a
node whose `install_generation` is above 0 installs once more. Set it to 0 in the inventory if you
do not want that.
