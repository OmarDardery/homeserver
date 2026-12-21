# TV screen (design)

Status: design only, nothing here is built yet. Written 21 Dec 2026.

The laptop's own screen, mounted with the lid open, becomes a TV-style home screen for the server: a home screen with live status cards, a row of apps that open fullscreen, an idle screensaver, and a phone remote over the LAN. It runs on [Umbriel](https://github.com/noctalia-dev/umbriel) (Wayland compositor) with the [Noctalia](https://docs.noctalia.dev/noctalia/v5.8.0/) shell, talking to both directly over their IPC. There is no compositor abstraction layer.

## Goals

- Boot straight into the TV screen on the built-in display (`eDP-1` expected), no login, no desktop.
- Home screen: clock, printer status (Moonraker), CPU/RAM/disk, AdGuard stats, service health, and an app row.
- Apps and web apps are listed in the Nix config. Each runs as its own window, stays running in the background when not shown, and comes to the front fullscreen when picked.
- A phone remote over the LAN: app grid, arrows/select/back/home, text input, wake and sleep the screen.
- Idle: a branded screensaver after a few minutes, print progress while printing, screen off after a longer time (unless printing).
- Everything set up by `nix run github:OmarDardery/homeserver`, like the rest of this repository. No manual steps on the server apart from pairing the phone.

## Non-goals

- No new public routes. The remote is LAN-only and is not added to the Cloudflare tunnel.
- No general desktop. There is no app store, file manager or terminal on the TV.
- No arbitrary commands from the remote. It can only open apps the Nix config lists and press keys.
- Not for the external Samsung VGA monitor. One screen only (the laptop panel).
- No video streaming or audio stack in the first version.

## Components

```
                 LAN (192.168.1.0/24)
 phone ──HTTP──► nginx tv.home.arpa ──► homeserver-tv daemon (127.0.0.1:8095, Go)
                                          │  │  │  │
          Umbriel IPC socket ◄────────────┘  │  │  └──► Moonraker 127.0.0.1:7125, AdGuard 127.0.0.1:3000, systemd
          (windows, workspaces, dpms)        │  └─────► /dev/uinput (virtual keyboard for the remote)
                                             └────────► SSE /api/events ◄── Noctalia plugin (home cards, app row)
 Noctalia idle service ──► `homeserver-tv screensaver on|off`, `homeserver-tv screen off`
```

| Part | What it is | Runs as |
|---|---|---|
| Session | greetd autologin of user `tv` into `start-umbriel` | `tv` |
| Umbriel | compositor, one output, one workspace per app plus `home` and `screensaver` | `tv` |
| Noctalia | shell: desktop widgets on `home`, idle service, brightness | `tv` (systemd user service) |
| `homeserver-tv` | Go daemon: app registry, Umbriel IPC client, remote HTTP API, status aggregator, uinput keyboard | `tv` (systemd user service) |
| Noctalia plugin `dardery/homeserver-tv` | Luau desktop widgets: printer, AdGuard, services, app row | inside Noctalia |
| App units | one systemd user service per app, `tv-app-<id>.service`, generated from Nix | `tv` |
| Remote web app | plain JS + CSS served by the daemon | phone browser |

### Why a daemon and a plugin, not just a plugin

Noctalia plugins can call Umbriel actions (`noctalia.umbriel.action`), make HTTP requests and run commands ([runtime API](https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/runtime-api/)), but they cannot listen on a port. The remote needs a server, so the daemon owns state and the LAN API, and the plugin only draws what the daemon reports. Both use Umbriel's IPC directly.

### Why one workspace per app, not scratchpads

Scratchpads were the first idea: hide idle apps in a pad, summon one with `window-focus <id>`. The docs confirm scratchpads, `default_scratchpad` rules and `window-focus` summoning a hidden pad window ([scratchpads](https://docs.noctalia.dev/umbriel/scratchpads/)), but they do not say whether a scratchpad window can be fullscreen or what happens to fullscreen on hide and show ([window states](https://docs.noctalia.dev/umbriel/window-states/) is silent on it). Pad windows also float by default.

Named workspaces do the same job with documented behaviour:

- each app gets a named workspace `tv-<id>` on `eDP-1` ([workspace config](https://docs.noctalia.dev/umbriel/workspaces-configuration/));
- a window rule sends the app there and opens it fullscreen with `default_workspace` and `default_fullscreen` ([placement rules](https://docs.noctalia.dev/umbriel/window-rules-placement/));
- opening an app is `workspace-switch tv-<id>`, going home is `workspace-switch home` ([actions](https://docs.noctalia.dev/umbriel/actions/));
- `background_render = false` (the default) stops a hidden app from drawing, which saves the laptop's CPU and GPU ([behavior rules](https://docs.noctalia.dev/umbriel/window-rules-behavior/));
- Noctalia's desktop widgets live on the bottom layer, so they show on the empty `home` workspace.

Phase 1 tests scratchpads with fullscreen as well. If they work, the daemon can switch with a small change, since only `open` and `home` touch this.

A bonus of workspaces: Umbriel's workspace overview (`overview-open`) shows every app as a live preview, which works as a "recent apps" view from the remote.

## Session

- New system user `tv`: normal user, no password, no sudo, groups `video`, `input`, `uinput`.
- greetd `initial_session` runs `start-umbriel` as `tv` (the Umbriel NixOS module provides it and registers the session, per its [install page](https://docs.noctalia.dev/umbriel/installation/)). A crash drops back to greetd, which starts it again.
- Lid: `module.nix` already ignores the lid switch and blocks every sleep state. `consoleblank=300` only affects the text console and can stay.
- Umbriel config is generated from Nix into `/etc/xdg/umbriel/config.toml` (Umbriel reads `$XDG_CONFIG_DIRS` after the user dir, per the [README](https://github.com/noctalia-dev/umbriel)). `[general] autostart = ["noctalia"]` is not used: Noctalia runs as a systemd user service instead (`programs.noctalia.systemd.enable`), so it restarts on its own.
- No Noctalia bar on the TV. Desktop widgets and the idle service only.

Generated Umbriel config (sketch, for an app `mainsail`):

```toml
[general]
autostart = []

[output.eDP-1]
workspaces = ["home", "screensaver", "tv-mainsail", "tv-system"]

[[workspace]]
name = "home"
home_output = "eDP-1"

[[workspace]]
name = "tv-mainsail"
home_output = "eDP-1"
layout.mode = "stacking"

[[window_rule]]
match.app_id = "^tv\\.mainsail$"
default_workspace = "tv-mainsail"
default_fullscreen = true
default_focused = false

[keybinds]
"Mod+H" = "spawn homeserver-tv home"
"Mod+O" = "overview-toggle"
```

`default_focused = false` stops an app that starts in the background from pulling the screen away from home.

## Nix module options

New file `tv.nix`, imported by `module.nix`, everything behind `homeserver.tv.enable` (default `false`, so the CI test host and other hosts are unchanged until it is turned on). New flake inputs `umbriel` and `noctalia`, both pinned to their `cachix` branches so the binary cache at `noctalia.cachix.org` hits and the laptop does not compile them ([Noctalia NixOS page](https://docs.noctalia.dev/noctalia/v5.8.0/getting-started/nixos/)). Their `nixpkgs` is not set to follow ours, because that disables the cache.

```nix
homeserver.tv = {
  enable = true;
  output = "eDP-1";             # check with `umbriel outputs` on the server
  user = "tv";

  remote = {
    port = 8095;                # daemon listens on 127.0.0.1 only
    hostName = "tv.home.arpa";  # nginx vhost, LAN only
  };

  idle = {
    screensaverAfter = 300;     # seconds
    screenOffAfter = 1800;
    keepOnWhilePrinting = true; # show print progress instead of turning off
  };

  apps = {
    mainsail = { name = "Printer"; icon = "printer"; order = 1; url = "http://127.0.0.1/"; };
    adguard  = { name = "AdGuard"; icon = "shield";  order = 2; url = "http://127.0.0.1:3000/"; };
    cockpit  = { name = "Cockpit"; icon = "server";  order = 3; url = "https://127.0.0.1:9090/"; insecureLocalhost = true; };
    system   = { name = "System";  icon = "cpu";     order = 4; command = [ "foot" "--app-id" "tv.system" "btop" ]; };
  };
};
```

Per app:

| Option | Meaning |
|---|---|
| `name`, `icon`, `order` | label, icon name (from the branding icon set), position in the app row |
| `url` | web app: opened in a browser app window with its own profile |
| `command` | native app: argv list. Must set its Wayland app_id to `tv.<id>` |
| `appId` | override the app_id regex if the program can't be told what to use |
| `startOnBoot` | start in the background at login (default `true` for web apps) |
| `keepOnIdle` | screensaver doesn't cover this app (for example Mainsail during a print) |
| `insecureLocalhost` | accept the self-signed cert on a loopback URL only (Cockpit) |

From `apps`, the module generates:

1. a `tv-app-<id>.service` systemd user unit per app (`Restart=on-failure`, logs in the journal);
2. the Umbriel workspaces and window rules above;
3. `/etc/homeserver/tv/apps.json`, which the daemon reads at start (list, order, labels, icons, URLs).

Changing an app is a rebuild, like every other service here.

### Web app windows

Each web app runs in its own browser process with its own profile under `~tv/.local/share/homeserver-tv/profiles/<id>`, so they can be stopped and restarted one at a time. The window must report app_id `tv.<id>` so the window rule matches. Two candidates, to settle in phase 1:

- Firefox: `firefox --kiosk --no-remote --profile <dir> --name tv.<id> <url>`. `--name` should set the Wayland app_id. Not yet tested here.
- Chromium: `chromium --app=<url> --user-data-dir=<dir> --class=tv.<id> --ozone-platform=wayland`. Whether `--class` sets the app_id on Wayland varies by version. Not yet tested here.

If neither sets the app_id reliably, the daemon falls back to matching by PID: Umbriel's `windows` query includes each window's PID ([IPC](https://docs.noctalia.dev/umbriel/ipc/)), and the daemon knows each unit's `MainPID`. It then moves the window with `window-move-to-workspace-silent`.

With 16 GB of RAM, four or five browser apps in the background fit, but each costs about 150 to 400 MB. `startOnBoot = false` keeps rarely used ones closed until picked.

## The daemon: `homeserver-tv`

Go, single static binary, built in the flake (`buildGoModule`). Source in `tv/`:

```
tv/
  cmd/homeserver-tv/     main: daemon and CLI in one binary
  internal/umbriel/      IPC client: requests, subscribe to windows + workspaces
  internal/apps/         apps.json, unit start/stop, window matching
  internal/remote/       HTTP API, pairing, tokens, SSE
  internal/input/        uinput virtual keyboard and pointer
  internal/status/       Moonraker, AdGuard, systemd polling
  web/remote/            phone remote: index.html, app.js, style.css
  web/screensaver/       screensaver page
  noctalia-plugin/       plugin.toml + Luau entries
```

No JS build step: plain JS files embedded in the binary with `go:embed`. If tooling is needed later (tests, linting), it uses bun with dependencies declared in the Nix dev shell.

### Talking to Umbriel

From the [IPC reference](https://docs.noctalia.dev/umbriel/ipc/):

- socket `$UMBRIEL_SOCKET`, else `$XDG_RUNTIME_DIR/umbriel-$WAYLAND_DISPLAY.sock`; one JSON object per line; replies `{"ok": ...}` or `{"err": "..."}`.
- one long connection with `{"cmd":"subscribe","events":["windows","workspaces","outputs"]}`. Each event is a full snapshot, so the daemon replaces its copy each time. This is how it knows which app is showing, which windows exist and their `fullscreen` flag.
- a second connection for actions, for example:

```json
{"cmd":"action","action":"workspace-switch","workspace":"tv-mainsail"}
{"cmd":"action","action":"workspace-switch","workspace":"home"}
{"cmd":"action","action":"window-move-to-workspace-silent","window":"<id>","workspace":"tv-mainsail"}
{"cmd":"action","action":"dpms-off"}
{"cmd":"action","action":"dpms-on"}
```

The exact JSON field names for `window-move-to-workspace-silent` and `dpms-off` are taken from the CLI forms in the [actions list](https://docs.noctalia.dev/umbriel/actions/) and the field table in the IPC page; phase 2 confirms them against `umbriel msg`.

If the socket drops (Umbriel restart), the daemon reconnects every second and re-reads state.

### Opening an app

1. If `tv-app-<id>.service` is not active, start it and wait up to 15 s for a window with app_id `tv.<id>` (or the unit's PID).
2. `workspace-switch tv-<id>`.
3. If the window snapshot says `fullscreen` is false, send `window-toggle-fullscreen` to it once.
4. Record it as the current app.

Home is `workspace-switch home`. Apps keep running.

### Command API

The daemon listens on `127.0.0.1:8095` (HTTP, for nginx and the plugin) and on `$XDG_RUNTIME_DIR/homeserver-tv.sock` (for the CLI and Noctalia idle commands). Same commands on both.

| Method and path | CLI | Does |
|---|---|---|
| `GET /api/state` | `homeserver-tv status` | apps (running, showing), current view, home selection, screen state, printer, AdGuard, services |
| `GET /api/events` | | the same state as Server-Sent Events, sent on every change |
| `POST /api/apps/{id}/open` | `homeserver-tv open <id>` | open as above |
| `POST /api/apps/{id}/restart` | `homeserver-tv restart <id>` | restart its unit |
| `POST /api/apps/{id}/stop` | `homeserver-tv stop <id>` | stop its unit (frees memory) |
| `POST /api/home` | `homeserver-tv home` | back to home |
| `POST /api/key` `{"key":"up"}` | `homeserver-tv key up` | `up down left right select back home playpause volup voldown` |
| `POST /api/text` `{"text":"..."}` | `homeserver-tv text ...` | type text into the focused app |
| `POST /api/pointer` `{"dx":4,"dy":-2,"click":"left"}` | | phone touchpad (phase 6) |
| `POST /api/screen` `{"action":"wake"}` | `homeserver-tv screen wake\|off` | screen power |
| | `homeserver-tv screensaver on\|off` | idle hooks only, not over the LAN |
| `POST /api/pair` `{"code":"482913"}` | `homeserver-tv pair` | exchange the on-screen code for a token |
| `DELETE /api/pair` | `homeserver-tv unpair --all` | revoke tokens |

Keys behave by view:

- On home, `left`/`right`/`up`/`down` move the highlight in the app row and `select` opens it. The daemon handles these itself and tells the plugin.
- In an app, keys go to the app through the uinput keyboard: arrows, `select` = Enter, `back` = Escape (Alt+Left for web apps, set per app later if Escape is wrong), `playpause` = Space.
- `home` always returns home. Holding `back` for a second also goes home.

### Remote input: uinput

Umbriel's IPC has no input injection, so the daemon creates a virtual keyboard (and later a pointer) through `/dev/uinput` (`hardware.uinput.enable`, user `tv` in group `uinput`). Events then come from a real input device as far as Umbriel and every app are concerned, and they also count as activity for the idle timer, so any remote press wakes the screen.

Text: the daemon maps characters to key codes for a US layout. Characters it can't type (Arabic, emoji) go through the clipboard instead: `wl-copy`, then Ctrl+V.

### Status aggregation

The daemon collects status once and serves it to both the plugin and the phone.

- Printer: Moonraker websocket on `127.0.0.1:7125`, `printer.objects.subscribe` for `print_stats`, `display_status`, `virtual_sdcard`, `extruder`, `heater_bed` ([Moonraker printer API](https://moonraker.readthedocs.io/en/latest/external_api/printer/)). Loopback is already a trusted client in `module.nix`, so no login.
- AdGuard: `GET /control/stats` (`num_dns_queries`, `num_blocked_filtering`, `avg_processing_time`) and `GET /control/status` (`protection_enabled`, `running`) every 30 s, with basic auth (from the [AdGuard OpenAPI spec](https://tuxpa.in/a/badguardhome/raw/commit/dc237f10a81cc2d8d198ce4eef749d6e36297c61/openapi/openapi.yaml), an older copy; field names to check against our version). Credentials come from the secrets store as a new variable, scoped to the TV daemon.
- Services: `ActiveState` of `klipper`, `moonraker`, `nginx`, `adguardhome`, `cockpit.socket`, `aiostreams-stack`, `claude-stack`, `cloudflared` over D-Bus every 10 s. Reading unit state needs no privileges.
- CPU, RAM, disk, temperature: Noctalia's built-in `sysmon` widget draws these, so the daemon doesn't.

## Home screen

All on the `home` workspace as Noctalia desktop widgets, declared in Nix (`[desktop_widgets]`, [desktop widgets](https://docs.noctalia.dev/noctalia/v5.8.0/desktop/widgets/)). Built-in where Noctalia has one, plugin where it doesn't.

| Widget | Kind | Shows |
|---|---|---|
| Clock and date | built-in `clock` | large digital time, Newsreader |
| System | built-in `sysmon`, two gauges and one graph | CPU, RAM, CPU temperature |
| Printer | plugin | idle / printing / paused / error, file name, progress bar, time left, nozzle and bed temps |
| AdGuard | plugin | queries today, blocked %, protection on/off |
| Services | plugin | one dot per service: blue running, red failed |
| App row | plugin | app tiles in `order`, highlighted tile follows the remote, running apps marked |
| Pairing | plugin | the 6-digit code and a QR code, only while pairing |

The plugin is a local Noctalia plugin with one `[[service]]` entry that holds an `httpStream` to `http://127.0.0.1:8095/api/events` and puts each snapshot in `noctalia.state`, and one desktop widget entry per card that redraws from that state ([entry scripts](https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/entries/)). Nix installs it as a `path` plugin source and enables it, the way the Noctalia NixOS page describes for Nix-managed plugins.

Layout, for a 1366x768 or 1920x1080 panel (resolution to confirm): clock and date top left, printer card top right, system and AdGuard cards in the middle row, service dots under them, app row along the bottom. Positions are `cx`/`cy` in the generated config, so they can be tuned in Noctalia's editor and exported back to Nix.

Branding: background navy `#0B1D30`, cards `#132A43` with `#1E3550` lines, text cream `#F4EEE1`, secondary beige `#EEE5D3`, highlight and progress blue `#285DCB`, errors red (`#FF6B6B` on navy, `#CE2029` on light). Fonts Newsreader (clock, titles), Geist (labels), Geist Mono (numbers). Wallpaper: plain navy with a soft blue gradient, no image.

## Idle and screensaver

Noctalia's idle service does the timing ([idle service](https://docs.noctalia.dev/noctalia/v5.8.0/services/idle/)). It uses the Wayland idle protocol and respects idle inhibitors, so a video playing in a web app holds it off.

```toml
[idle]
pre_action_fade_seconds = 3

[idle.behavior.screensaver]
timeout = 300
action = "command"
command = "homeserver-tv screensaver on"
resume_command = "homeserver-tv screensaver off"

[idle.behavior.screen-off]
timeout = 1800
action = "command"
command = "homeserver-tv screen off"
resume_command = "homeserver-tv screen wake"
```

- `screensaver on`: the daemon remembers the current view and switches to the `screensaver` workspace, where a kiosk browser window shows the daemon's `/screensaver` page. Apps with `keepOnIdle` stay on screen instead.
- The screensaver page: a slow drifting clock and soft navy/blue gradients so nothing sits still on the panel. While printing, it becomes a print card: big progress ring, time left, layer, temps. All canvas and CSS, no external assets.
- `screensaver off`: switch back to the remembered view.
- `screen off`: if a print is running and `keepOnWhilePrinting` is on, lower brightness to 30 % (`noctalia msg brightness-set eDP-1 30%`, [system controls](https://docs.noctalia.dev/noctalia/v5.8.0/ipc/system-controls/)) and keep the print card. Otherwise Umbriel `dpms-off`. When the print finishes, the daemon turns the screen off itself.
- Wake: any key on the laptop, any remote press (uinput input counts as activity), or `POST /api/screen {"action":"wake"}`.

Possible extra, not in the first version: Umbriel has screen effects (`effect-screen-set`, live uniforms over IPC) that could add a subtle animated shader on idle. What effects ship with it is not documented on the pages read.

## Phone remote

Served by the daemon, reached at `http://tv.home.arpa` (AdGuard already rewrites `*.home.arpa` to the server). Plain JS, mobile-first, same branding. Screens:

1. **Pair**: enter the 6-digit code shown on the TV. The daemon returns a random token kept in the phone's local storage.
2. **Home**: app grid (big tiles, tap to open), "now showing" bar with a Home button, small printer line.
3. **Remote**: d-pad with select in the middle, Back, Home, play/pause, overview (apps view), screen wake/sleep. Haptic tap on press where the phone supports it.
4. **Keyboard**: text field and Send, plus Enter, Backspace and Tab buttons.
5. **Status**: printer card, AdGuard numbers, service list with a restart button per TV app (not per system service).

The page subscribes to `/api/events`, so it always shows what the TV shows.

"Add to Home Screen" gives an icon on the phone. A full installable web app (offline shell, service worker) needs HTTPS, which plain `http://tv.home.arpa` is not. See open questions.

## Security

- The daemon binds `127.0.0.1` only. nginx serves `tv.home.arpa` with `allow 192.168.1.0/24; deny all;`, and proxies `/api/events` without buffering.
- No Cloudflare route, and `cloudflare/ingress.json` is not changed.
- Every `/api` call except `/api/pair` needs `Authorization: Bearer <token>`. Tokens are random 32 bytes, stored hashed in `~tv/.local/state/homeserver-tv/tokens.json`, and can be revoked from the CLI.
- Pairing: `homeserver-tv pair` (or a long press of Home on the laptop keyboard) shows a 6-digit code on the TV for 2 minutes. Five wrong codes lock pairing for 10 minutes.
- The remote can only open apps from the Nix list and press keys. There is no endpoint that runs a command, reads files or changes config.
- Plain HTTP on the LAN means someone on the same network could read a token in transit. That is the same level as Mainsail and AdGuard today. HTTPS is an open question below.
- User `tv` has no sudo and no password. Its uinput access lets it type into its own session only.
- The Noctalia plugin is trusted code with no sandbox (per its runtime API page), so it lives in this repository and is reviewed like the rest.

## Build plan

Each phase is one PR and leaves the server working.

1. **Session.** Flake inputs (Umbriel, Noctalia, cachix substituter), `tv.nix` with `homeserver.tv.enable`, user `tv`, greetd autologin, Umbriel and Noctalia config, built-in clock and sysmon widgets, two hand-written web apps. On the server: confirm the output name and resolution, which browser sets app_id, and how scratchpads handle fullscreen. Add the TV module to the CI test host so evaluation is checked.
2. **Daemon core.** Go module, Umbriel IPC client, `apps` option to units, window rules and `apps.json`, CLI `open`/`home`/`status`. Apps switch from the laptop keyboard.
3. **Remote.** HTTP API, pairing, tokens, uinput keyboard, phone remote screens, nginx vhost.
4. **Home cards.** Status aggregation, the Noctalia plugin with printer, AdGuard, services and app row cards, AdGuard credentials in the secrets store.
5. **Idle.** Screensaver page, idle behaviours, print-aware screen off.
6. **Extras.** Phone touchpad mode, overview from the remote, HTTPS for the remote, the printed laptop mount.

## Open questions

1. **Panel.** Connector name and resolution of the laptop screen. `umbriel outputs` on the server answers both. The card layout depends on it.
2. **Browser.** Firefox or Chromium for web apps, decided by which one sets the app_id on Wayland. The PID fallback works either way.
3. **Scratchpads.** This design uses a workspace per app because scratchpad plus fullscreen behaviour isn't documented. Phase 1 tests it. Do you want scratchpads anyway if they work?
4. **HTTPS for the remote.** Options: stay on HTTP (simplest), a local CA whose root you install on the phone (enables the full installable app), or a Cloudflare route behind Access (goes against "no new public routes").
5. **AdGuard login.** The card needs an AdGuard user. A separate read-only user isn't something AdGuard Home offers as far as I found, so it would be the admin login stored in the secrets store. OK?
6. **Apps list.** Which apps should be on the TV from day one beyond Mainsail, AdGuard, Cockpit and btop? AIOStreams (`aio.home.arpa`) and Claude are possible.
7. **Volume keys.** The server has no audio stack. Skip volume until something on the TV plays sound?
8. **Pinning.** Following the `cachix` branches means updates come when CI has built them. Umbriel's developers say config keys may still change between releases, so updates should be deliberate (`nix flake update umbriel noctalia`), like Nixpkgs here.

## Sources

- Umbriel README: https://github.com/noctalia-dev/umbriel
- Umbriel install (NixOS): https://docs.noctalia.dev/umbriel/installation/
- Umbriel IPC: https://docs.noctalia.dev/umbriel/ipc/
- Umbriel actions: https://docs.noctalia.dev/umbriel/actions/
- Umbriel scratchpads: https://docs.noctalia.dev/umbriel/scratchpads/
- Umbriel workspaces config: https://docs.noctalia.dev/umbriel/workspaces-configuration/
- Umbriel placement and behaviour rules: https://docs.noctalia.dev/umbriel/window-rules-placement/, https://docs.noctalia.dev/umbriel/window-rules-behavior/
- Umbriel window states: https://docs.noctalia.dev/umbriel/window-states/
- Noctalia on Umbriel: https://docs.noctalia.dev/noctalia/v5.8.0/compositor-settings/umbriel/
- Noctalia NixOS: https://docs.noctalia.dev/noctalia/v5.8.0/getting-started/nixos/
- Noctalia desktop widgets: https://docs.noctalia.dev/noctalia/v5.8.0/desktop/widgets/
- Noctalia idle service: https://docs.noctalia.dev/noctalia/v5.8.0/services/idle/
- Noctalia plugins, entries, runtime API, IPC: https://docs.noctalia.dev/noctalia/v5.8.0/plugins/, https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/entries/, https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/runtime-api/, https://docs.noctalia.dev/noctalia/v5.8.0/ipc/plugins/, https://docs.noctalia.dev/noctalia/v5.8.0/ipc/system-controls/
- Moonraker printer API: https://moonraker.readthedocs.io/en/latest/external_api/printer/
- AdGuard Home OpenAPI (older copy): https://tuxpa.in/a/badguardhome/raw/commit/dc237f10a81cc2d8d198ce4eef749d6e36297c61/openapi/openapi.yaml

Not confirmed from docs: scratchpad windows in fullscreen, exact JSON fields for some actions, Firefox/Chromium app_id flags on Wayland, which Umbriel screen effects ship, AdGuard field names on the installed version.
