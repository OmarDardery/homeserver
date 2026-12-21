# TV screen (design)

Status: design only, nothing is built yet. Written 21 Dec 2026.

The laptop's own screen, mounted with the lid open, becomes a TV-style status screen: clock and status cards, a row of apps that open fullscreen, a screensaver, and a phone remote over the LAN. It runs on [Umbriel](https://github.com/noctalia-dev/umbriel) with the [Noctalia](https://docs.noctalia.dev/noctalia/v5.8.0/) shell.

The launcher and phone remote are **Oberon**, a separate general-purpose component in [OmarDardery/oberon](https://github.com/OmarDardery/oberon). Its design is in that repository's `docs/design.md`. This file covers only what this server adds: turning Oberon on, the session on the laptop screen, the app list, and the homeserver-only cards and sleep rules.

## Session

- New `tv.nix`, imported by `module.nix`, behind `homeserver.tv.enable` (default `false`, so the CI test host is unchanged until it's turned on).
- New flake inputs `umbriel`, `noctalia` and `oberon`. Umbriel and Noctalia on their `cachix` branches so `noctalia.cachix.org` serves binaries ([Noctalia NixOS](https://docs.noctalia.dev/noctalia/v5.8.0/getting-started/nixos/), [Umbriel install](https://docs.noctalia.dev/umbriel/installation/)). Oberon is private for now, so Nix fetches it with the same GitHub access token it already uses for this repository.
- User `tv`: normal user, no password, no sudo, group `video`.
- greetd `initial_session` runs `start-umbriel` as `tv`. Noctalia runs as a systemd user service, with desktop widgets and the idle service and no bar.
- Lid and blanking: `module.nix` already ignores the lid switch and blocks every sleep state, so the screen stays usable with the lid open. `consoleblank=300` only affects the text console; once Umbriel owns the screen, blanking is done by Oberon's idle hooks below, so it can stay as the fallback when the TV session isn't running.
- Output: the laptop panel, expected `eDP-1`. `umbriel outputs` on the server confirms the name and resolution.

## Oberon configuration

```nix
homeserver.tv.enable = true;

programs.oberon = {
  enable = true;
  user = "tv";
  output = "eDP-1";
  port = 8095;
  apps = {
    mainsail = { name = "Printer"; icon = "printer"; order = 1; url = "http://127.0.0.1/"; keepOnIdle = true; };
    adguard  = { name = "AdGuard"; icon = "shield";  order = 2; url = "http://127.0.0.1:3000/"; };
    cockpit  = { name = "Cockpit"; icon = "server";  order = 3; url = "https://127.0.0.1:9090/"; insecureLocalhost = true; };
    system   = { name = "System";  icon = "cpu";     order = 4; command = [ "foot" "--app-id" "oberon.system" "btop" ]; };
    screensaver = { name = "Screensaver"; url = "http://127.0.0.1:8096/"; hidden = true; };
  };
  screensaver.app = "screensaver";
  noctalia.idle.enable = true;
  noctalia.plugin.enable = true;
};
```

nginx serves `tv.home.arpa` (AdGuard already rewrites `*.home.arpa` to the server) with `allow 192.168.1.0/24; deny all;`, proxying to `127.0.0.1:8095` with buffering off for `/api/events`. No Cloudflare route; `cloudflare/ingress.json` is not changed.

## Homeserver-only parts

- **Built-in Noctalia widgets** for the clock and CPU/RAM/temperature (`clock`, `sysmon`, [desktop widgets](https://docs.noctalia.dev/noctalia/v5.8.0/desktop/widgets/)).
- **Status cards**, a local Noctalia plugin `homeserver-status` that reads the services directly with `noctalia.http` ([runtime API](https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/runtime-api/)):
  - Printer: Moonraker `GET http://127.0.0.1:7125/printer/objects/query?print_stats&display_status&virtual_sdcard&extruder&heater_bed` every 2 s ([Moonraker printer API](https://moonraker.readthedocs.io/en/latest/external_api/printer/)). Loopback is already a trusted Moonraker client, so no login.
  - AdGuard: `GET /control/stats` (`num_dns_queries`, `num_blocked_filtering`) and `GET /control/status` (`protection_enabled`) every 30 s with basic auth (from an older copy of the [AdGuard OpenAPI spec](https://tuxpa.in/a/badguardhome/raw/commit/dc237f10a81cc2d8d198ce4eef749d6e36297c61/openapi/openapi.yaml); field names to check on our version). The login goes in the secrets store as a new variable.
  - Services: `systemctl is-active` for klipper, moonraker, nginx, adguardhome, cockpit.socket, aiostreams-stack, claude-stack and cloudflared every 10 s.
- **Print-aware sleep**: while Moonraker reports a print, the status plugin runs `oberon hold printing 120` every minute, so the screen dims instead of turning off.
- **Screensaver page**: a small static page on `127.0.0.1:8096` (nginx, loopback only): a slow drifting clock and soft gradients so nothing sits still on the panel; while printing, a big progress ring with time left, layer and temps.
- **Branding**: navy `#0B1D30` background, cards `#132A43` with `#1E3550` lines, cream `#F4EEE1` text, beige `#EEE5D3` secondary, blue `#285DCB` highlight, red `#FF6B6B` on navy for errors; Newsreader for the clock and titles, Geist for labels, Geist Mono for numbers. Set through Noctalia's theme so Oberon's remote follows it.

Home layout (resolution to confirm): clock and date top left, printer card top right, system and AdGuard in the middle, service dots under them, Oberon's app row along the bottom.

## Build order here

1. Session only: inputs, `tv.nix`, user, greetd, Umbriel and Noctalia with clock and sysmon. This is also Oberon's phase 1 spike.
2. Turn on Oberon once its core works, with the app list above and the nginx vhost.
3. `homeserver-status` plugin, AdGuard login in the secrets store.
4. Screensaver page and print-aware sleep.

## Open questions

1. **Panel.** Connector name and resolution of the laptop screen.
2. **HTTPS for the remote.** Stay on HTTP, use a local CA whose root you install on the phone, or a Cloudflare route behind Access (against "no new public routes").
3. **AdGuard login.** AdGuard Home has no read-only user as far as I found, so the card would use the admin login from the secrets store. OK?
4. **Apps on day one.** Beyond Mainsail, AdGuard, Cockpit and btop: AIOStreams, Claude, anything else?
5. **Updates.** Umbriel's developers say config keys may still change between releases, so `nix flake update umbriel noctalia oberon` should be a deliberate step, like Nixpkgs here.
