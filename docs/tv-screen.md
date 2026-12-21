# TV screen (design)

Status: design only, nothing here is built yet. Written 21 Dec 2026, revised the same day.

The laptop's own screen, mounted with the lid open, becomes a TV-style home screen for the server: status cards, a row of apps that open fullscreen, an idle screensaver, and a phone remote over the LAN. It runs on [Umbriel](https://github.com/noctalia-dev/umbriel) (Wayland compositor) with the [Noctalia](https://docs.noctalia.dev/noctalia/v5.8.0/) shell.

The work is split in two:

1. **`umbriel-remote`**: a standalone, general-purpose component that turns any Umbriel session into a TV-style launcher with a phone remote. It talks to Umbriel only through its public IPC and Wayland protocols, has no homeserver code in it, and ships its own NixOS and Home Manager modules with a one-line switch. Once it works here, it can be offered to the Umbriel/Noctalia developers as an optional component.
2. **This repository**: turns it on, lists the apps, and adds the homeserver-only parts (printer, AdGuard and service cards, print-aware screen sleep, branding).

## Goals

- Boot straight into the TV screen on the built-in display (`eDP-1` expected), no login, no desktop.
- Apps and web apps are listed in Nix. Each runs as its own window, keeps running in the background, and comes to the front fullscreen when picked.
- Phone remote over the LAN: app grid, arrows/select/back/home, text input, wake and sleep the screen.
- Home screen with clock, system stats, printer, AdGuard and service status.
- Idle: a branded screensaver after a few minutes, print progress while printing, screen off after a longer time unless printing.
- Set up by `nix run github:OmarDardery/homeserver`, like the rest of this repository.

## Non-goals

- No changes to Umbriel itself, and no network code inside the compositor.
- No new public routes. The remote is LAN-only and not added to the Cloudflare tunnel.
- No general desktop on the TV, and no endpoint that runs arbitrary commands.
- Not for the external Samsung VGA monitor.
- No audio or video streaming in the first version.

## Where the code lives

Recommendation: **a separate public repository, `OmarDardery/umbriel-remote`, MIT licensed, from the first commit.** This repository adds it as a flake input, the same way it uses sops-nix.

Why not a subfolder here first:

- This repository is private and holds homeserver details (addresses, tunnel names, encrypted secrets). The component has to be public to be offered upstream, and splitting history out of a private repo later means either rewriting history or starting over.
- A separate flake forces the boundary: if the component needs something from the homeserver, that shows up as a missing option instead of a quiet import.
- The Umbriel and Noctalia developers can read, run and review it without access to anything private.
- Its own CI can run it against Umbriel nested or headless without building the whole homeserver.

Creating that repository is a step for you to take, or for me on your word. Until it exists, the component's phase 1 can start in `tv/umbriel-remote/` here with no imports from the rest of the repo, and move with `git subtree split` when the repo is created.

## Part 1: `umbriel-remote`

### What it does

- Reads an app list (name, icon, URL or command).
- Gives each app its own Umbriel workspace, starts it, and opens it fullscreen when picked.
- Serves a phone remote over HTTP with pairing and tokens.
- Types remote key presses and text into the focused app through a Wayland virtual keyboard.
- Turns the screen off and on, and shows a "screensaver app" on idle.
- Publishes its state as an event stream, so a Noctalia plugin or anything else can draw it.
- Ships an optional Noctalia plugin with an app row and a pairing-code card.

It does not know about printers, DNS or any particular service. Those are added from outside through the extension points below.

### Pieces

```
 phone ──HTTP (LAN)──► [reverse proxy, optional] ──► umbriel-remote daemon (Go)
                                                        │        │        │
                       Umbriel IPC socket ◄─────────────┘        │        └──► SSE /api/events
                       (windows, workspaces, actions, theme)     │              ▲
                       Wayland virtual keyboard ◄────────────────┘              │
                                                          Noctalia plugin (app row, pairing card)
 Noctalia idle service ──► `umbriel-remote screensaver on|off`, `umbriel-remote screen off|wake`
```

| Piece | What it is |
|---|---|
| `umbriel-remote` | Go daemon and CLI in one binary, runs as a systemd user service in the Umbriel session |
| Generated Umbriel config fragment | workspaces and window rules for the apps, picked up through Umbriel's `[include]` |
| App units | one systemd user service per app, `umbriel-remote-app-<id>.service` |
| Remote web app | plain JS and CSS embedded in the binary |
| Noctalia plugin `umbriel-remote` | app row and pairing card on the desktop, reads the daemon's event stream |

Go suits a small long-running daemon with an HTTP server and a static binary. Umbriel itself is C++23, so if its developers want the component in their organisation they may prefer another language; that is a question for when it works.

### What it needs from Umbriel

Checked against the [IPC reference](https://docs.noctalia.dev/umbriel/ipc/), the [actions list](https://docs.noctalia.dev/umbriel/actions/), the [configuration page](https://docs.noctalia.dev/umbriel/configuration/) and the [security page](https://docs.noctalia.dev/umbriel/security/).

| Need | Umbriel feature | Status |
|---|---|---|
| Know which windows and workspaces exist, which is focused, fullscreen flags, PIDs | `subscribe` to `windows`, `workspaces`, `outputs` (full snapshots) | Confirmed in docs |
| Follow the shell's colours in the remote UI | `subscribe` to `theme` | Family confirmed, payload not documented |
| Show an app | `workspace-switch <name>` | Confirmed |
| Go home | `workspace-switch home` | Confirmed |
| Put a stray window on its app's workspace | `window-move-to-workspace-silent` | Confirmed (CLI form; JSON field names to check) |
| Make an app fullscreen | `window-toggle-fullscreen`, plus `default_fullscreen` window rule | Confirmed, but toggle only |
| Close an app window | `window-close <id>` | Confirmed |
| Apps view | `overview-open`, `overview-close` | Confirmed |
| Screen off and on | `dpms-off`, `dpms-on` | Confirmed |
| Per-app workspaces and rules without touching the user's config | `[include.optional]`; `[[workspace]]` and `[[window_rule]]` lists append across includes; optional includes are watched and reload when created | Confirmed |
| Type keys and text into the focused app | Wayland virtual keyboard | The security page says virtual keyboards exist and can't approve prompts; the exact protocol name isn't on the pages read |
| Move a pointer (phone touchpad) | virtual pointer or EI | Not confirmed |
| Know when the session is idle | not in IPC; Noctalia's idle service calls the CLI | Works through Noctalia |

Things that would make the component simpler, to raise with the developers later, not needed to start:

- a non-toggling `window-set-fullscreen <id> <true|false>`, so the daemon doesn't have to read the flag first;
- `spawn` replying with the new process ID, or a `match.pid` window rule, to tie windows to apps without relying on app_id;
- an `idle` event family in `subscribe`, so the component can work without Noctalia.

### Apps and workspaces

Each app gets a named workspace `app-<id>` on the chosen output ([workspace config](https://docs.noctalia.dev/umbriel/workspaces-configuration/)) and a window rule that sends its window there fullscreen ([placement rules](https://docs.noctalia.dev/umbriel/window-rules-placement/)). Hidden workspaces don't draw unless `background_render` is set ([behaviour rules](https://docs.noctalia.dev/umbriel/window-rules-behavior/)), so idle apps cost memory but little CPU.

Scratchpads were the first idea. They're documented ([scratchpads](https://docs.noctalia.dev/umbriel/scratchpads/)), but the docs don't say how scratchpad windows behave in fullscreen, and pad windows float by default. Phase 1 tests them; if they work well, only `open` and `home` change.

The daemon writes the fragment to `$XDG_CONFIG_HOME/umbriel/umbriel-remote.toml` whenever the app list changes, and the user's config includes it once:

```toml
[include.optional]
files = ["umbriel-remote.toml"]
```

Generated fragment for an app `mainsail`:

```toml
[[workspace]]
name = "home"
home_output = "eDP-1"

[[workspace]]
name = "app-mainsail"
home_output = "eDP-1"
layout.mode = "stacking"

[[window_rule]]
match.app_id = "^umbriel-remote\\.mainsail$"
default_workspace = "app-mainsail"
default_fullscreen = true
default_focused = false
```

Only list-type keys are used, because plain arrays and scalars in an include would override the user's own settings.

Web apps run in their own browser process and profile so they start and stop one at a time. The window has to report app_id `umbriel-remote.<id>`. Firefox (`--kiosk --no-remote --profile <dir> --name <app_id>`) and Chromium (`--app=<url> --user-data-dir=<dir> --class=<app_id>`) both have a flag meant for this; which one works on Wayland is checked in phase 1. If neither does, the daemon matches the window by the unit's PID (Umbriel's `windows` snapshot includes PIDs) and moves it with `window-move-to-workspace-silent`.

Opening an app: start its unit if needed and wait up to 15 s for its window, `workspace-switch app-<id>`, and toggle fullscreen once if the snapshot says it isn't.

### Remote input

Remote keys go to the focused window through a Wayland virtual keyboard owned by the daemon. This keeps it inside the compositor's own security model: the security page says virtual input cannot approve Umbriel's permission prompts and is discarded while the session is locked. It also needs no `/dev/uinput` access or extra group. If Umbriel's virtual keyboard support turns out not to fit, `/dev/uinput` is the fallback.

Keys by view:

- On home: arrows move the highlight in the app row, select opens. The daemon handles these itself.
- In an app: arrows, select = Enter, back = Escape (per-app override, for example Alt+Left for web apps), play/pause = Space.
- Home always returns home. Holding back for a second does too.

Text is typed key by key for a US layout. Characters it can't type go through the clipboard (`wl-copy`, then Ctrl+V).

### Screen and idle

The component doesn't run its own idle timer. It exposes commands that an idle service calls; the docs and the Nix module include a ready Noctalia idle config ([idle service](https://docs.noctalia.dev/noctalia/v5.8.0/services/idle/)):

```toml
[idle.behavior.screensaver]
timeout = 300
action = "command"
command = "umbriel-remote screensaver on"
resume_command = "umbriel-remote screensaver off"

[idle.behavior.screen-off]
timeout = 1800
action = "command"
command = "umbriel-remote screen off"
resume_command = "umbriel-remote screen wake"
```

- `screensaver on`: remember the current view and show the configured screensaver app (any app from the list, usually a web page). Apps with `keepOnIdle` stay on screen.
- `screen off`: `dpms-off`, unless a **hold** is active. Holds are the extension point for "keep the screen on while X": any local client can `POST /api/screen/hold {"reason":"printing","ttl":600}` and renew it. While held, `screen off` dims instead, by running a configurable dim command (default: `noctalia msg brightness-set current 30%`).
- Any remote press wakes the screen, because virtual keyboard input counts as activity. If it turns out it doesn't, the daemon calls `dpms-on` itself on every remote request.

### Command API

The daemon listens on `127.0.0.1:<port>` and on `$XDG_RUNTIME_DIR/umbriel-remote.sock` (CLI and idle hooks). LAN access goes through a reverse proxy, or the daemon can bind a LAN address itself if the user sets one.

| Method and path | CLI | Does |
|---|---|---|
| `GET /api/state` | `umbriel-remote status` | apps (running, showing), current view, highlight, screen state, holds, theme |
| `GET /api/events` | | the same state as Server-Sent Events on every change |
| `POST /api/apps/{id}/open` | `umbriel-remote open <id>` | open an app |
| `POST /api/apps/{id}/restart` | `umbriel-remote restart <id>` | restart its unit |
| `POST /api/apps/{id}/stop` | `umbriel-remote stop <id>` | stop its unit |
| `POST /api/home` | `umbriel-remote home` | go home |
| `POST /api/overview` | `umbriel-remote overview` | toggle Umbriel's workspace overview |
| `POST /api/key` `{"key":"up"}` | `umbriel-remote key up` | `up down left right select back home playpause` |
| `POST /api/text` `{"text":"..."}` | `umbriel-remote text ...` | type text |
| `POST /api/screen` `{"action":"wake"}` | `umbriel-remote screen wake\|off` | screen power |
| `POST /api/screen/hold` `{"reason":"...","ttl":600}` | `umbriel-remote hold <reason> <ttl>` | keep the screen on (local socket only) |
| | `umbriel-remote screensaver on\|off` | idle hooks (local socket only) |
| `POST /api/pair` `{"code":"482913"}` | `umbriel-remote pair` | exchange the on-screen code for a token |
| `DELETE /api/pair` | `umbriel-remote unpair --all` | revoke tokens |

### Phone remote

Plain JS, mobile-first. Colours come from Umbriel's `theme` event when its payload carries them, so the remote matches the user's Noctalia theme; otherwise a neutral dark default. Screens:

1. **Pair**: enter the 6-digit code shown on the TV.
2. **Home**: app grid, "now showing" bar with Home.
3. **Remote**: d-pad with select, Back, Home, play/pause, apps view, screen wake/sleep.
4. **Keyboard**: text field and Send, plus Enter, Backspace and Tab.
5. **Apps**: restart or stop each app.

The component's remote has no status cards. A user who wants them adds pages through the Noctalia plugin or their own app.

### Security

- Binds `127.0.0.1` by default. LAN exposure is an explicit option.
- Every `/api` call except `/api/pair` needs `Authorization: Bearer <token>`. Tokens are 32 random bytes, stored hashed in `$XDG_STATE_HOME/umbriel-remote/tokens.json`, revocable from the CLI.
- Pairing shows a 6-digit code on screen for 2 minutes. Five wrong tries lock pairing for 10 minutes.
- `hold` and `screensaver` work only on the local socket.
- The remote can open listed apps and press keys. No endpoint runs commands, reads files or changes config.
- Plain HTTP on a LAN lets someone on the same network read a token in transit. The module documents this and supports putting it behind an HTTPS proxy.

### Nix modules

Two modules, mirroring how Umbriel and Noctalia ship theirs (`nixosModules.default` and `homeModules.default`):

```nix
# NixOS
programs.umbriel-remote = {
  enable = true;
  user = "tv";                # whose Umbriel session it runs in
  output = "eDP-1";
  port = 8095;
  apps.mainsail = { name = "Printer"; icon = "printer"; url = "http://127.0.0.1/"; };
  apps.system   = { name = "System";  icon = "cpu";     command = [ "foot" "--app-id" "umbriel-remote.system" "btop" ]; };
  screensaver.app = "clock";  # any app id
  noctalia.idle.enable = true;    # write the idle behaviours above
  noctalia.plugin.enable = true;  # install and enable the app row plugin
};
```

The option is `programs.umbriel-remote` rather than `programs.umbriel.remote` because a separate flake shouldn't add options inside Umbriel's own namespace: if Umbriel ever adds a `remote` option the two would clash. If the developers adopt the component, the rename is theirs to decide.

Per app: `name`, `icon`, `order`, `url` or `command`, `appId` (override), `startOnBoot`, `keepOnIdle`, `hidden` (not in the app row, for a screensaver app), `backKey`, `insecureLocalhost` (accept a self-signed certificate on loopback only).

The module generates the app units, `apps.json` for the daemon, the daemon's user service, and the `[include.optional]` line through Umbriel's Home Manager settings where those are used.

### Noctalia plugin

A Luau plugin ([plugins](https://docs.noctalia.dev/noctalia/v5.8.0/plugins/), [entries](https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/entries/), [runtime API](https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/runtime-api/)):

- one `[[service]]` entry holding `noctalia.httpStream` to `/api/events` and storing the state in `noctalia.state`;
- an **app row** desktop widget: tiles in order, the highlight follows the remote, running apps marked;
- a **pairing** desktop widget: code and QR, visible only while pairing.

Plugins are trusted, unsandboxed code, so the plugin stays small and does nothing but draw.

### Making it acceptable upstream later

- **License**: MIT, same as Umbriel (per its README).
- **No compositor changes**: everything goes through IPC, config includes and standard Wayland protocols; network code stays in a separate, optional process.
- **Generic**: no homeserver names, addresses or services in the component. Extension happens through app lists, holds and the event stream.
- **Their conventions**: TOML config, `programs.*` Nix modules, `nixosModules.default`/`homeModules.default`, docs written like their docs pages. Read their `CONTRIBUTING.md` and `SCOPE.md` before proposing, since feature requests there are judged against `SCOPE.md`.
- **Follows their security model**: virtual input that can't approve prompts, nothing while locked, local socket for privileged commands.
- **Tested**: CI runs it against Umbriel nested or on a virtual output (`output-create`) to check open/home/fullscreen.
- **Small wishlist, not demands**: the three IPC additions listed above, each useful without the component.

## Part 2: this repository

New `tv.nix`, imported by `module.nix`, behind `homeserver.tv.enable` (default `false`, so the CI test host is unchanged until it's turned on). New flake inputs: `umbriel`, `noctalia` (both on their `cachix` branches so `noctalia.cachix.org` serves binaries, per the [Noctalia NixOS page](https://docs.noctalia.dev/noctalia/v5.8.0/getting-started/nixos/) and the [Umbriel install page](https://docs.noctalia.dev/umbriel/installation/)), and `umbriel-remote`.

### Session

- User `tv`: normal user, no password, no sudo, group `video`.
- greetd `initial_session` runs `start-umbriel` as `tv`.
- Noctalia as a systemd user service (`programs.noctalia.systemd.enable`), desktop widgets and idle service, no bar.
- The lid is already ignored and every sleep state is blocked in `module.nix`. `consoleblank=300` only affects the text console and can stay.

### Configuration

```nix
homeserver.tv.enable = true;

programs.umbriel-remote = {
  enable = true;
  user = "tv";
  output = "eDP-1";               # confirm with `umbriel outputs`
  port = 8095;
  apps = {
    mainsail = { name = "Printer"; icon = "printer"; order = 1; url = "http://127.0.0.1/"; keepOnIdle = true; };
    adguard  = { name = "AdGuard"; icon = "shield";  order = 2; url = "http://127.0.0.1:3000/"; };
    cockpit  = { name = "Cockpit"; icon = "server";  order = 3; url = "https://127.0.0.1:9090/"; insecureLocalhost = true; };
    system   = { name = "System";  icon = "cpu";     order = 4; command = [ "foot" "--app-id" "umbriel-remote.system" "btop" ]; };
    screensaver = { name = "Screensaver"; url = "http://127.0.0.1:8096/"; hidden = true; };
  };
  screensaver.app = "screensaver";
  noctalia.idle.enable = true;
  noctalia.plugin.enable = true;
};
```

nginx serves `tv.home.arpa` (AdGuard already rewrites `*.home.arpa` to the server) with `allow 192.168.1.0/24; deny all;`, proxying to `127.0.0.1:8095` with buffering off for `/api/events`. `cloudflare/ingress.json` is not changed.

### Homeserver-only parts

These stay here because they only make sense on this server:

- **Status cards**, as a second local Noctalia plugin `homeserver-status` that reads the services directly with `noctalia.http`; no daemon needed:
  - Printer: Moonraker `GET http://127.0.0.1:7125/printer/objects/query?print_stats&display_status&virtual_sdcard&extruder&heater_bed` every 2 s ([Moonraker printer API](https://moonraker.readthedocs.io/en/latest/external_api/printer/)). Loopback is already a trusted client in `module.nix`, so no login.
  - AdGuard: `GET /control/stats` (`num_dns_queries`, `num_blocked_filtering`) and `GET /control/status` (`protection_enabled`) every 30 s with basic auth (from an older copy of the [AdGuard OpenAPI spec](https://tuxpa.in/a/badguardhome/raw/commit/dc237f10a81cc2d8d198ce4eef749d6e36297c61/openapi/openapi.yaml); field names to check on our version). The login goes in the secrets store as a new variable.
  - Services: `systemctl is-active` for klipper, moonraker, nginx, adguardhome, cockpit.socket, aiostreams-stack, claude-stack and cloudflared every 10 s through `noctalia.runAsync`.
- **Built-in Noctalia widgets** for the clock and CPU/RAM/temperature (`clock`, `sysmon`, [desktop widgets](https://docs.noctalia.dev/noctalia/v5.8.0/desktop/widgets/)).
- **Print-aware sleep**: the status plugin calls `umbriel-remote hold printing 120` every minute while Moonraker reports a print, so the screen dims instead of turning off.
- **Screensaver page**: a tiny static page on `127.0.0.1:8096` (nginx, loopback only): slow drifting clock and soft gradients so nothing sits still on the panel; while printing it shows a big progress ring, time left, layer and temps from Moonraker.
- **Branding**: navy `#0B1D30` background, cards `#132A43` with `#1E3550` lines, cream `#F4EEE1` text, beige `#EEE5D3` secondary, blue `#285DCB` highlight, red `#FF6B6B` on navy for errors; Newsreader for the clock and titles, Geist for labels, Geist Mono for numbers. Set through Noctalia's theme so the remote picks it up too.

Home layout (resolution to confirm): clock and date top left, printer card top right, system and AdGuard in the middle, service dots under them, app row along the bottom.

## Build plan

Each phase leaves the server working.

1. **Session, no component yet.** Flake inputs, `tv.nix`, user `tv`, greetd, Umbriel and Noctalia with clock and sysmon widgets, two web apps placed by hand-written rules. On the server: output name and resolution, which browser sets app_id, scratchpads with fullscreen, whether Umbriel's virtual keyboard input wakes the idle timer.
2. **Component core** (in `umbriel-remote`): IPC client, app list, config fragment, app units, CLI `open`/`home`/`status`, NixOS module. Homeserver switches to it.
3. **Remote**: HTTP API, pairing, tokens, virtual keyboard, phone remote, nginx vhost here.
4. **Plugins**: the component's app row and pairing cards; this repo's status cards.
5. **Idle**: idle config, holds, screensaver page, print-aware sleep.
6. **Upstream-ready**: Home Manager module, nested/virtual-output CI test, docs pages, touchpad mode, theme from Umbriel. Then you show it to the developers.

## Open questions

1. **Repository.** Create `OmarDardery/umbriel-remote` as a public MIT repo now, or start in a subfolder here and split it out later?
2. **Name.** `umbriel-remote` describes the remote but not the launcher. Alternatives: `umbriel-tv`, `umbriel-bigscreen`.
3. **Panel.** Connector name and resolution of the laptop screen (`umbriel outputs` on the server). The card layout depends on it.
4. **Browser.** Firefox or Chromium, decided by which sets the Wayland app_id. The PID fallback works either way.
5. **HTTPS for the remote.** Stay on HTTP (simplest), use a local CA whose root you install on the phone (needed for a full installable web app), or a Cloudflare route behind Access (against "no new public routes").
6. **AdGuard login.** AdGuard Home has no read-only user as far as I found, so the card would use the admin login from the secrets store. OK?
7. **Apps on day one.** Beyond Mainsail, AdGuard, Cockpit and btop: AIOStreams, Claude, anything else?
8. **Updates.** Umbriel's developers say config keys may still change between releases, so `nix flake update umbriel noctalia` should be a deliberate step, like Nixpkgs here.

## Sources

- Umbriel README (license, config, Nix): https://github.com/noctalia-dev/umbriel
- Umbriel install (NixOS): https://docs.noctalia.dev/umbriel/installation/
- Umbriel IPC: https://docs.noctalia.dev/umbriel/ipc/
- Umbriel actions: https://docs.noctalia.dev/umbriel/actions/
- Umbriel configuration (includes): https://docs.noctalia.dev/umbriel/configuration/
- Umbriel security: https://docs.noctalia.dev/umbriel/security/
- Umbriel scratchpads: https://docs.noctalia.dev/umbriel/scratchpads/
- Umbriel workspaces config: https://docs.noctalia.dev/umbriel/workspaces-configuration/
- Umbriel placement and behaviour rules: https://docs.noctalia.dev/umbriel/window-rules-placement/, https://docs.noctalia.dev/umbriel/window-rules-behavior/
- Umbriel window states: https://docs.noctalia.dev/umbriel/window-states/
- Noctalia on Umbriel: https://docs.noctalia.dev/noctalia/v5.8.0/compositor-settings/umbriel/
- Noctalia NixOS: https://docs.noctalia.dev/noctalia/v5.8.0/getting-started/nixos/
- Noctalia desktop widgets: https://docs.noctalia.dev/noctalia/v5.8.0/desktop/widgets/
- Noctalia idle service: https://docs.noctalia.dev/noctalia/v5.8.0/services/idle/
- Noctalia plugins: https://docs.noctalia.dev/noctalia/v5.8.0/plugins/, https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/entries/, https://docs.noctalia.dev/noctalia/v5.8.0/plugins/development/runtime-api/
- Noctalia IPC: https://docs.noctalia.dev/noctalia/v5.8.0/ipc/plugins/, https://docs.noctalia.dev/noctalia/v5.8.0/ipc/system-controls/
- Moonraker printer API: https://moonraker.readthedocs.io/en/latest/external_api/printer/
- AdGuard Home OpenAPI (older copy): https://tuxpa.in/a/badguardhome/raw/commit/dc237f10a81cc2d8d198ce4eef749d6e36297c61/openapi/openapi.yaml

Not confirmed from the docs: scratchpad windows in fullscreen, the virtual keyboard protocol name and whether its input resets idle, virtual pointer support, the `theme` event payload, exact JSON fields for some actions, browser app_id flags on Wayland, AdGuard field names on the installed version.
