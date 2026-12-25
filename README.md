# Homeserver

Native NixOS 26.05 homeserver: [NixPit](https://github.com/OmarDardery/NixPit) (Cockpit, virtual machines), ble.sh, Klipper, Moonraker, Mainsail, AdGuard Home and Podman with Cockpit container management.

## Install

On an existing conventional NixOS installation, authenticate Nix to GitHub first (this repository is private), then run as root:

```sh
sudo nix --extra-experimental-features 'nix-command flakes' run github:OmarDardery/homeserver
```

Keep your GitHub access token in root's protected Nix configuration (`access-tokens = github.com=...`), never in this repository or a shell command. For custom host flakes, import `homeserver.nixosModules.default` instead of running the installer. The installer does not partition disks or replace your existing hardware configuration. No Cloudflare token is needed or requested during installation. All local services are installed first; the tunnel stays inactive unless previously connected.

The same command also deploys the printer configuration from [klipper/](klipper) and restarts Klipper (see Printer below).

Cockpit: `https://192.168.1.9:9090` or `https://192.168.1.240:9090` (existing system account); both exact origins are allowed. The server uses the static address 192.168.1.240 on `enp8s0` (NetworkManager profile `homeserver-lan`, gateway and DNS 192.168.1.1); keep it outside your router's DHCP pool to avoid a conflict. Change the interface or gateway in `module.nix` if your network differs. If the address changes, add the exact HTTPS origin including port 9090 to `services.cockpit.allowed-origins` in the host configuration and rebuild. Do not allow wildcard origins. Mainsail: `http://192.168.1.240`. Moonraker is proxied by nginx on port 80; its backend listens on loopback. Keep these services on a trusted LAN, not directly on the public internet.

## AdGuard Home DNS

Visit `http://192.168.1.240:3000` and complete the initial setup wizard. Keep the admin interface on port 3000 (port 80 is reserved for Mainsail). Select the server's stable LAN IP for the DNS listener on port 53 to avoid conflicting with a local DNS stub resolver; choose an admin password and upstream resolvers. Then configure the router DHCP DNS option to advertise the server's LAN IP. Do not forward DNS or admin ports from the internet. The existing host DNS configuration is not modified. Settings persist in the AdGuard service's state directory.

## Private names (home.arpa)

After the AdGuard wizard, open **Filters → DNS rewrites → Add DNS rewrite** and add one wildcard entry: domain `*.home.arpa`, answer `192.168.1.240`. Devices using AdGuard as their DNS (see above) then resolve:

| Name | App |
|---|---|
| `http://printer.home.arpa` | Mainsail (nginx default site) |
| `http://aio.home.arpa` | AIOStreams (nginx proxy to loopback 8080) |
| `http://adguard.home.arpa` | AdGuard Home admin (nginx proxy to 3000) |
| `https://cockpit.home.arpa:9090` | Cockpit (its own self-signed HTTPS; the exact origin is allowed) |
| `http://tv.home.arpa:8095` | Oberon phone remote for the TV screen (see TV screen below) |

These are LAN-only names. AIOStreams still advertises its canonical `https://aio.dardery.work` URL in addon manifests, so install addons from that address. Cockpit is not proxied because it needs HTTPS end to end. The rewrite lives in AdGuard's own settings, which the wizard owns, so it is not declared in Nix.

## AIOStreams (Podman)

The [Compose file](compose.yaml) manages only AIOStreams. Persistent data uses the existing named volume and the host port 8080 is loopback-only.

On first start the encrypted secret manager generates the encryption key and a random admin password. Existing credentials are migrated and preserved. Open **Cockpit → Tools → Secrets** with administrative access to reveal or edit credentials.

Local preview without Cloudflare: if SSH is enabled on the host, forward port 8080 using `ssh -L 8080:127.0.0.1:8080 USER@192.168.1.240`, then open `http://localhost:8080`. The canonical addon URL is `https://aio.dardery.work`; remote clients require the tunnel to be connected.

In Cockpit, use **Podman containers** for container logs and **Services → aiostreams-stack** for whole-stack start/stop. To update the image:

```sh
sudo podman-compose -p aiostreams -f /etc/homeserver/aiostreams/compose.yaml pull
sudo systemctl restart aiostreams-stack
```

The image uses the upstream latest tag, not an immutable digest. Back up the named volume and encrypted secret store and its age key before updating. Stopping the stack does not delete its data.

## Cloudflare Tunnel (native systemd service)

The existing remotely managed `homelab` tunnel is the sole connector. Cloudflared runs directly on NixOS as `cloudflared.service`, not in Podman. Cloudflare holds the ingress configuration:

| Public hostname | Local origin | Access |
|---|---|---|
| 3dprinter.dardery.work | http://127.0.0.1:80 | Cloudflare Access (owner only) |
| aio.dardery.work | http://127.0.0.1:8080 | Application authentication |
| cockpit.dardery.work | https://127.0.0.1:9090 | Cloudflare Access (owner only) |
| cv.dardery.work | unix:/run/cv-demo/app.sock | Public, no login |
| nixpit.dardery.work | https://127.0.0.1:9090 | Same Access application as Cockpit (owner only) |

Unmatched routes return 404. AdGuard remains LAN-only. Cockpit uses its local self-signed certificate; verification is disabled only for that loopback origin, and browser traffic remains HTTPS. The printer and Cockpit routes require valid Access JWTs at the connector.

No tunnel token is required for installation. When ready, open **Cockpit → Tools → Secrets**, set `CLOUDFLARE_TUNNEL_TOKEN` to the Homelab connector token, and Save and apply. Alternatively run `sudo homeserver-connect` in a private terminal. Verify tunnel health in Cloudflare.

Routing is deliberately remotely managed: the dashboard or API changes exact hostnames without a NixOS rebuild. [cloudflare/ingress.json](cloudflare/ingress.json) records the intended routes; it is a reference snapshot, not an automatically applied local configuration. Do not use a wildcard forwarding rule: the explicit routes preserve independent Access enforcement. A local reverse proxy would add another routing layer without benefit for these services.

Migration: the old AIOStreams Cloudflared container is removed when the stack starts. Delete any obsolete `/var/lib/homeserver/aiostreams/cloudflared.env` after verifying the new tunnel. Do not delete the AIOStreams data volume.

## Photo restoration demo (Podman)

`cv-demo.service` builds the `web-demo` branch of [Computer-vision-final-project](https://github.com/OmarDardery/Computer-vision-final-project) on this server and serves it at `https://cv.dardery.work`. The first build downloads several hundred MB, takes several minutes and leaves a 1.8 GB image; follow it with `journalctl -fu cv-demo`.

The page is public, so the container has no network at all: `cloudflared` reaches it through the socket `/run/cv-demo/app.sock`. It is also read-only, runs as `nobody`, and is limited to 3 GB of memory and 3 CPUs.

After pushing to `web-demo`, press **Update server** in Cockpit, or run `sudo systemctl restart cv-demo`, to build and start the new version. The page is down while it builds. If GitHub is unreachable or the build fails, the previous version starts instead. Anyone who can push to that branch can change what the demo runs. Take it offline with `sudo systemctl stop cv-demo`.

## NixPit and the demo VMs

[nixpit.nix](nixpit.nix) loads NixPit as a flake input. It provides Cockpit itself, so `module.nix` only adds this server's allowed addresses and login settings. Turning NixPit off (`services.nixpit.enable = false`) therefore also turns Cockpit off, including the Secrets page.

This repository deploys the server, so NixPit's own update, rollback and secret actions are off; keep using **Cockpit → Tools → Secrets** to update. To move to a newer NixPit, change the commit in `flake.nix`, run `nix flake lock`, and update the server.

| Demo VM | System | After a restart |
|---|---|---|
| showcase-debian | Debian 13 | keeps changes |
| showcase-alpine | Alpine 3.25, live | starts fresh |
| showcase-nixos | NixOS, live, serves `http://showcase.home.arpa` | starts fresh |

Each uses 1 CPU and 1 GB of memory. Log in on the console in **Cockpit → Virtual machines** as `root`, without a password; nothing in the VMs accepts remote logins. They are declared in [showcase/](showcase). To stop one from starting, set `active = false` there.

Disks in `/var/lib/libvirt/images` are created once and never overwritten. To reset one, shut the VM down, delete its disk, then run `sudo systemctl restart showcase-disks nixvirt`. The VMs need hardware virtualization (KVM) enabled in the BIOS; without it they are skipped. VMs get addresses from 192.168.122.0/24 and use AdGuard Home for DNS.

When a custom flake imports this repository, `homeserver.nixosModules.default` already includes NixPit. If the installer cannot add it to an edited `/etc/nixos/flake.nix`, copy the `inputs.nixpit` line and `nixpit.nixosModules.default` from `install.sh`.

## Printer

`nix run` deploys the Dardexy 300 mm (Mercury One.1) configuration in [klipper/](klipper) (SKR Mini E3 V3, M12 probe, sensorless X/Y: `printer.cfg` and `macros.cfg`) after the system switch, then restarts Klipper. The printer's own SAVE_CONFIG block (z_offset, meshes, PID) is kept, the previous printer.cfg is backed up next to it, and nothing is changed while a print is active or paused. Pass `-- --printer-config /path/to/dir-or-printer.cfg` to deploy a different configuration, or `-- --no-printer-config` to leave the printer untouched. Printer files and uploads are mutable under `/srv/printer_data`.

To update only the printer configuration:

```sh
sudo nix --extra-experimental-features 'nix-command flakes' run github:OmarDardery/homeserver#klipper-deploy -- --restart
```

From a checkout, `sudo ./klipper-deploy.sh --restart` does the same.

`klipper/printer.cfg` is the config the printer runs (as of 21 Dec 2026), and every deploy installs it over the live one. After changing a setting in Mainsail, make the same change here, or the next deploy undoes it.

**Probe height:** the calibrated `z_offset` lives in the printer's SAVE_CONFIG block, never under `[probe]`, where it would override the calibrated one. The SAVE_CONFIG block in the repository (`z_offset` and mesh from 21 Dec) is only used when the printer has no block, or with `--fresh`. After moving the probe, nozzle or toolhead, run `PROBE_CALIBRATE` + `SAVE_CONFIG`. If the printer's block has no `z_offset`, Klipper rejects the config and the deploy rolls back.

Deploys keep the printer's SAVE_CONFIG block (unless `--fresh`), comment out the lines in `printer.cfg` that this block also sets (so calibrated PID values survive an update), back up replaced files to `deploy-backups/` in the config directory (five kept), and, if Klipper reports a configuration error after the restart, restore the previous files automatically. A board communication error (for example a firmware protocol mismatch after a Klipper update) is reported, not rolled back; reflash the SKR in that case.

The purge primes the nozzle, draws two solid 0.8 mm × 0.4 mm lines inside the active probed bed mesh at least 8 mm clear of object Y bounds (preferring 11 mm to clear auto-brims and skirts; front first, else rear, else skipped safely in favor of the slicer skirt), wipes without retracting, and restores state before `G92 E0`. `_PRINT_MESH` probes an adaptive mesh (`adaptive_margin: 12`, `speed: 150`, `horizontal_move_z: 6`, `mesh_pps: 2, 2`) whenever all labelled objects fit within probe reach and falls back to a full mesh otherwise. `START_PRINT` clears stale pause/mesh/skew state, resets speed/flow overrides (`M220 S100` / `M221 S100`), homes, meshes, parks at the front-left corner (`X15 Y15`) while the Volcano heats to print temperature so ooze misses the build area, purges, then loads `skew_correction default` (if saved) and arms `_RINGING_SETUP` (if queued). `PAUSE` retracts 3.5 mm and remembers the hotend target; `[idle_timeout]` (1800 s) keeps the heated bed and steppers energized while paused (cooling only the hotend) and `RESUME` returns to the print temperature before unretracting, also after a filament change at 220 °C. Other macros: `PREHEAT_PETG` (bed 80 °C, nozzle 150 °C no-ooze standby), `LOAD_FILAMENT` / `UNLOAD_FILAMENT` / `LOAD_MORE` (220 °C and a 500 mm tube, set in `[gcode_macro _FILAMENT]`; `TEMP=` and `BOWDEN=` override once), `PID_BED`, `PID_HOTEND`, `TEST_SPEED` (skipped-step check), `M600` filament change (pause and park), firmware retraction (`G10`/`G11`, tune live with `SET_RETRACTION`), and optional heat soak (`START_PRINT ... SOAK=10`). Moonraker enables print `[history]`, `[file_manager] enable_object_processing`, and `[octoprint_compat]` so OrcaSlicer can send/start prints directly. `[extruder]` sets `max_extrude_only_distance: 120`, `max_extrude_only_velocity: 50`, `max_extrude_only_accel: 2500`, and `max_extrude_cross_section: 5`; `[fan]` sets `off_below: 0.10`. `[input_shaper]` is present but off until frequencies are set (`RINGING_TEST`, below). `max_accel` (8000, `max_velocity: 220`, `minimum_cruise_ratio: 0.25`) is a hard ceiling: both slicer `SET_VELOCITY_LIMIT` and `M204` commands are clamped to it. `SMOOTH_MODE` lowers the ceiling at runtime (clamped to `min(800, max_accel)`, also `START_PRINT ... SMOOTH=1`), `NORMAL_MODE` restores it. Corner speed is Klipper's default 5, which input shaping assumes.

Set the OrcaSlicer start G-code to `SET_PRINT_STATS_INFO TOTAL_LAYER=[total_layer_count]` followed by `START_PRINT BED_TEMP=[bed_temperature_initial_layer_single] EXTRUDER_TEMP=[nozzle_temperature_initial_layer]` and the end G-code to `END_PRINT`, and enable "Exclude objects" so `_PRINT_MESH` can probe an adaptive mesh over the printed area. Still to tune: the bed screw positions for `SCREWS_TILT_CALCULATE`.

### Calibration (28 Nov 2026, Patron PETG)

| Setting | Value | Where | How |
|---|---|---|---|
| Hotend PID | 25.299 / 1.576 / 101.511 (fallback until re-run) | `printer.cfg`, then SAVE_CONFIG | `PID_HOTEND` |
| Bed PID | not tuned, on/off control | SAVE_CONFIG | `PID_BED` |
| Heater check | 1 °C rise per 60 s | `[verify_heater extruder]` | Volcano block heats slowly |
| Extruder `rotation_distance` | 21.7718 with `gear_ratio: 50:17` (BMG, 20 Dec) | `printer.cfg` | 96 mm out of 100 mm requested |
| Flow ratio | 1.03 | filament profile | OrcaSlicer flow test (YOLO) |
| Nozzle temperature | 225 °C (230 °C first layer) | filament profile | temperature tower |
| Retraction | 3.5 mm at 40 mm/s | printer profile and `[firmware_retraction]` | OrcaSlicer retraction test |
| Pressure advance | 0.65 (old extruder; redo for the BMG) | `printer.cfg` | OrcaSlicer PA pattern (keep it off in the filament profile) |
| Part cooling | 25–75 %, 100 % on overhangs and bridges | filament profile | tuned for PETG HS |

Re-run the flow, temperature and retraction tests for a new filament.

### Tuning order for the Dardexy (24 Dec 2026)

Not measured on this build yet: input shaper, bed PID, pressure advance for the BMG extruder, X/Y at 0.7 A. In this order:

1. `TEST_SPEED ITERATIONS=10`: compare the mcu `stepper_x` / `stepper_y` counts before and after. More than 16 counts plus the normal homing scatter means skipped steps.
2. `PID_BED TEMP=80`, `SAVE_CONFIG`, then `PID_HOTEND TEMP=245`, `SAVE_CONFIG`.
3. Level the bed by its screws (the 21 Dec mesh is about 0.9 mm higher on the left), then `PROBE_CALIBRATE` and `SAVE_CONFIG`.
4. Input shaper: `RINGING_TEST`, then print `orca/ringing_tower.stl` with the `Dardexy Ringing Tower` process. Frequency = 100 × ripples / mm, per axis, into `[input_shaper]` here. Then `RINGING_TEST SHAPER=mzv` and print again.
5. Pressure advance: OrcaSlicer PA pattern, 0 to 1.0, step 0.05. The result goes into the OrcaSlicer filament profile, which overrides `printer.cfg`. If the extruder clicks at corners, lower infill acceleration.
6. Flow ratio, then retraction, in OrcaSlicer.

### Old tuning plan (29 Nov 2026, HyperCube build)

The 28 Nov values were measured at 225 °C, which the Volcano cannot melt fast enough at the speeds sliced, and possibly on damp PETG. Redo them in this order; after each step put the result into `orca/gen_profiles.py` (flag in brackets) and rerun it:

1. Dry the PETG: 60 °C for 8 h (Patron's spec). Keep it with desiccant.
2. Mechanics: solid base instead of the wobbly table, both CoreXY belts plucked to the same pitch, no play in the bushings, Z couplers and screws straight.
3. Temperature tower 255 → 230 °C (`--temp`, default 245).
4. Max volumetric speed, start 8, end 24, step 0.5. Where the surface loses gloss → `--flow-outer`; where it fails, minus 10–20 % → `--flow`.
5. Input shaping (no accelerometer). Console `RINGING_TEST`, then print `orca/ringing_tower.stl` with process `Ringing Tower @HyperCube` and filament `Patron PETG HS @HyperCube (ringing test)` (or use the pre-sliced `orca/test_prints/ringing_tower_PETG_HS.gcode`); do not rotate it. Acceleration rises 1500 + 500 every 5 mm. Next to the X and Y marks count N ripples over D mm: frequency = 100 × N / D. Put both in `[input_shaper]`, `FIRMWARE_RESTART`, then `RINGING_TEST SHAPER=mzv` and `RINGING_TEST SHAPER=ei` and keep the cleaner one (prefer MZV below about 40 Hz: EI smooths more). Below 20–25 Hz, stiffen the frame first. Set `max_accel` to the highest band that is still sharp (`--accel`).
6. Pressure advance: OrcaSlicer PA pattern (`printer.cfg` `pressure_advance`).
7. Flow ratio: OrcaSlicer flow test, pass 1 and 2 (`--flow-ratio`).
8. Retraction 1–4 mm (`--retract`, and `[firmware_retraction]`).
9. First layer: raise `z_offset` with live babystep until the lines just touch.
10. Skew: Klipper XY skew object, `SET_SKEW`, `SKEW_PROFILE SAVE=default`.

## OrcaSlicer profile

[orca/](orca) holds the HyperCube profiles, all written by `uv run orca/gen_profiles.py` (see its `--help`; rerun it after each calibration instead of editing the JSON):

| Profile | Use |
|---|---|
| `HyperCube 300 V2 0.4 Volcano` | printer: Klipper flavour, Bowden extruder, 350 mm/s travel, 3500 mm/s² X/Y, 0.5 s fan speedup, live Mainsail layer progress (`SET_PRINT_STATS_INFO`), START_PRINT/END_PRINT/M600, 3.5 mm retract + 70% retract-before-wipe (2 mm), Z-hop off |
| `0.12mm Fine @HyperCube` | fine detail: 4 walls, 9 top / 6 bottom, gyroid, conditional scarf seams, 110 / 220 / 260 mm/s (outer accel 1200, infill 3500) |
| `0.16mm Quality @HyperCube` | default quality tier: X1C-style widths, 3 walls, 7 top / 5 bottom, cubic, conditional scarf seams, 130 / 240 / 275 mm/s (outer accel 1400, infill 3500) |
| `0.20mm Standard @HyperCube` | fast everyday workhorse: 3 walls, 5 top / 4 bottom, cubic, conditional scarf seams, 145 / 222 / 222 mm/s (outer accel 1750, infill 3500) |
| `0.28mm Fast @HyperCube` | rapid functional parts: 2 walls, 4 top / 3 bottom, adaptive cubic, 103 / 148 / 148 mm/s (flow-capped; print accel capped at 2000 for Bowden PA) |
| `Ringing Tower @HyperCube` | input shaper test only (no slicer acceleration, constant 100 mm/s walls) |
| `Patron PETG HS @HyperCube` (+ `(ringing test)`) | 245 °C, flow 1.03, 20 mm³/s, bed 75/80 °C across all plate types, fan 25–75 % (100 % overhangs), 7 s min layer time |
| `Generic PETG HS @HyperCube` | 250 °C, flow 0.98, 22 mm³/s, bed 75/80 °C across all plate types, fan 25–75 % (100 % overhangs), 7 s min layer time |
| `Generic PLA @HyperCube` | 215 °C, flow 0.98, 22 mm³/s, bed 60 °C across all plate types, fan 80–100 %, 6 s min layer time |

Speeds in the processes are already capped by the filament flow limits, so they show what the printer really does. In OrcaSlicer use **File → Import → Import Configs…** and select `HyperCube 300 V2 0.4 Volcano.orca_printer` (all profiles in one file), or all the JSON files. If import is refused, copy them into `~/.config/OrcaSlicer/user/default/machine`, `process` and `filament` respectively and restart OrcaSlicer.

All profiles have been validated and sliced with **OrcaSlicer 2.5.3** with zero warnings and zero unrecognized keys. [orca/gen_test_print.py](orca/gen_test_print.py) generates a compact 60 × 36 × 18 mm watertight quality test (`orca/test_prints/hypercube_quality_test.stl`) combining a 2.8 mm base, 20 × 20 × 10 mm block + 10 mm bore, 12 mm smooth arc cylinder, 45°/55°/65° overhang ramp, 10 mm & 12 mm bridges, and twin retraction towers. Ready-to-print test G-code lives in [orca/test_prints/](orca/test_prints): `hypercube_quality_test_0.16mm_PETG_HS.gcode` (`0.16mm Quality @HyperCube` + `Patron PETG HS @HyperCube`) and `ringing_tower_PETG_HS.gcode` (`Ringing Tower @HyperCube` + `Patron PETG HS @HyperCube (ringing test)`).


Re-run the installation command to refresh the managed module; the host flake pins the initial Nixpkgs revision. Update that revision deliberately in `/etc/nixos/flake.nix` before rebuilding if desired. Rebuild with `sudo nixos-rebuild switch --flake path:/etc/nixos#homeserver`. Use `sudo nixos-rebuild switch --rollback` to roll back an activated generation; printer data is not rolled back. Back up `/etc/nixos` and `/srv/printer_data` separately. Do not run during an active print.


### Updating from Cockpit

**Cockpit → Tools → Secrets → Server update** shows the deployed commit, the latest commit on GitHub and the changes in between. **Update server** runs `homeserver-update.service`, which:

1. refuses while a print is active or paused;
2. publishes this server's encrypted secrets to GitHub if the file is missing there, and stops if GitHub holds different ones (use **Pull** or **Push** first);
3. runs `nix run --refresh github:OmarDardery/homeserver`: rebuilds NixOS, deploys the printer config and restarts Klipper (rolling the printer config back if Klipper rejects it);
4. checks that Klipper, Moonraker, nginx and Cockpit are running, and fails visibly if not.

The repository is private, so the update reuses the fine-grained token saved under GitHub sync for this fetch (Contents: read and write also covers the download); without it, root's `access-tokens` in nix.conf is used. The service is never restarted by the switch it triggers, and the Cockpit page resumes the log after Cockpit reconnects. **Push to GitHub** replaces the encrypted file on GitHub with this server's ciphertext; values and the age key never leave the server. The button exists after one manual install of this version.

## TV screen (Oberon)

The laptop's own screen is a TV-style home screen: [Oberon](https://github.com/OmarDardery/oberon) on the Umbriel compositor, configured in [tv.nix](tv.nix). At boot the `tv` user logs straight into the Oberon session (greetd), so the panel shows tiles instead of the text console.

- **Tiles:** Printer (Mainsail), AdGuard, Cockpit, System (btop in a terminal). Websites added from the remote become tiles too.
- **Get apps:** installs programs from nixpkgs from the TV or the phone. Set the PIN once, on the server or in Cockpit's Terminal: `sudo oberon store set-pin`. Don't use **Setup on GitHub** there: it replaces `/etc/nixos/flake.nix`, and Cockpit's **Update server** would stop working.
- **Phone remote:** `http://192.168.1.240:8095` or `http://tv.home.arpa:8095`, on the LAN over plain HTTP. Tap **Show code on TV** and type the 6-digit code shown on the screen.
- **Style:** Noctalia's colours by default. Change it in the remote's Settings › Style or with the TV's Style button. To set it here instead, use `programs.oberon.style` in `/etc/nixos/configuration.nix`: `noctalia`, `claude`, `vercel`, `dardery` or `wallpaper` (see Oberon's README).
- **Idle:** screensaver after 5 minutes, screen off after 30. While Klipper prints or is paused, `homeserver-print-hold` keeps the screen on, and it goes off once the print is done. An open Printer tile stays up instead of the screensaver. The power button on the remote works at any time.
- **Off switch:** `programs.oberon.enable = false;` in `/etc/nixos/configuration.nix` brings back the text console. Use this, not only `nixos-rebuild switch --rollback`: a rollback leaves `/etc/nixos` as it is, so the next rebuild brings the TV back.
- **After an update** that changes the TV, reboot or `sudo systemctl restart greetd`; a rebuild doesn't interrupt a running session.
- **Logs:** `sudo journalctl _UID=$(id -u tv) -b`. What a tile's program prints has the tile's ID in front.

Oberon comes from the flake input `oberon` (pinned in [flake.lock](flake.lock)), and the installer adds it to the host flake in `/etc/nixos/flake.nix`. It is fetched without a token, so the Oberon repository must be public. The input is pinned to a commit of Oberon's `main`; switch it to Oberon's `release` branch once that exists.

### Add it to a running server

While nothing is printing, press **Cockpit → Tools → Secrets → Server update**, then restart the server from Cockpit. Nothing needs to be added to the configuration; disks, users, SSH and the NixOS version stay. The first update compiles the TV software on the server, so it takes much longer than usual. A server that already runs a desktop login screen would have it fight the TV for the panel.

To go back to the text console, set `programs.oberon.enable = false;` in `/etc/nixos/configuration.nix` and rebuild.

## Checks

CI evaluates a test NixOS host, checks the installer app, and boots the TV screen in a virtual machine ([tv-test.nix](tv-test.nix)): login, home screen, every tile, the print-aware screen and recovery from a compositor crash. A second virtual machine ([nixpit-test.nix](nixpit-test.nix)) boots NixPit next to AdGuard Home and checks Cockpit, the shared DNS port and the demo disks; the demo VMs themselves are not started there. Hardware operation requires on-device verification.

## Secrets (SOPS + age + sops-nix)

The native Cockpit Secrets plugin uses Cockpit's privileged bridge and a root-only helper, not a separate server. Values are encrypted in `/var/lib/homeserver/secrets/runtime.enc`; the machine age identity is `/var/lib/homeserver/secrets/age.key`. sops-nix installs the encrypted document under `/run/secrets`; service-specific credentials are rendered under `/run/homeserver-secrets` (root only). Do not commit either the age identity or plaintext. Back up the encrypted document and identity securely and separately. Host root, privileged Cockpit users, and rootful Podman administrators can access plaintext; this is not protection from a compromised root account.

Set, reveal, copy, edit or delete variables in Cockpit. The page shows each variable's service, a GitHub sync badge and recent encrypted commits (commit messages name changed variables, never values). **Generate** creates valid random values for `SECRET_KEY` and `AIOSTREAMS_AUTH`. **Import .env** saves several variables in one commit and one restart. **Download encrypted backup** saves the ciphertext `runtime.enc`; it is useless without the separately backed-up age key. Copied values are cleared from the clipboard after 15 seconds where the browser allows it. New variables are scoped to AIOStreams except the Cloudflare token. Required AIOStreams variables cannot be removed, and authentication cannot be disabled. Values are restricted to literal dotenv-safe characters; complex values need a future escaping implementation. Changing SECRET_KEY can invalidate encrypted addon settings. Use a local Cockpit session when changing the tunnel token. Reveal values expire after 15 seconds. Saving applies only the affected service; Retry apply restarts both. If apply fails, the desired encrypted value is retained and can be retried. AIOStreams recreates its container without deleting the persistent volume.

During initial upgrade, existing plain env/token files are imported and removed after encrypted decryption and runtime materialization. Back up before upgrading; a legacy file with unsupported formatting fails closed. If reverting to a pre-secrets generation, restore protected legacy files from backup before starting services. No remote secrets provider is required. No automatic cloud key provisioning occurs.

## GitOps secrets synchronization

The repository's `main:secrets/runtime.enc` is the canonical **encrypted** environment document after connecting GitHub. The local copy is a boot cache read by sops-nix, so rebooting does not need internet access. No secrets are sent by the CI workflow. Only the encrypted document is committed; the machine age identity and GitHub write token stay in root-only files under `/var/lib/homeserver/secrets`, outside the Nix store and Git. Container administrators can still inspect the runtime environment.

1. Install normally (no Cloudflare or GitHub write token needed). Create a [fine-grained personal access token](https://github.com/settings/personal-access-tokens/new) scoped only to this repository with **Contents: Read and write**. This is separate from the read credential used by Nix to fetch the private repository.
2. In Cockpit → Tools → Secrets, paste it in **Connect / rotate token**. If the encrypted document is absent, the current encrypted local values are published. If it already exists and differs, it is not overwritten.
3. Save an environment variable. The server encrypts the complete document and commits only that file using GitHub's optimistic blob-SHA check, then installs the local ciphertext and applies the changes. Network or conflict failures stop the edit before local application. A lost response after a remote commit can be reconciled via Pull. If applying fails after a commit, Retry apply is available.
4. **Pull encrypted secrets from GitHub** explicitly validates and decrypts the remote document before replacing the cache and restarting affected services. No automatic overwriting of local state or forced Git pushes. Until GitHub is connected, changes are local only. If main is branch-protected against direct file updates, writes will fail rather than bypass the protection.

### Reinstall / recover

Back up `/var/lib/homeserver/secrets/age.key` separately in a secure password manager or offline encrypted backup. Never commit it. GitHub cannot recover this key for you. Use a private location outside `/etc/nixos` and any Git checkout.

On a new host, after authenticating Nix to the private repo, run:

```sh
sudo nix --extra-experimental-features 'nix-command flakes' run --refresh github:OmarDardery/homeserver -- --age-key-file /root/recovery/age.key
```

The installer restores the repository ciphertext if present and verifies that the provided identity can decrypt it. It never overwrites an existing local secret document or identity. Without the correct age key a fresh restore stops rather than generating replacement credentials. Reconnect GitHub write access from Cockpit after recovery. This restores environment variables, not printer files, AdGuard settings or Podman volume data; back those up separately. The mutable secret cache is not automatically rolled back with NixOS generations.

GitHub changes to the NixOS modules are still deployed with the same installer. Host-specific hardware, existing users and boot configuration remain local. There is intentionally no automatic unattended OS activation.
