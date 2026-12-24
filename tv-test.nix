# Boots tv.nix in a virtual machine, with stand-ins for the printer, AdGuard
# and Cockpit, and checks that the TV comes up, keeps its screen on during a
# print, and comes back after a crash. Needs KVM.
{ pkgs, oberonModule }:
let
  page = name: pkgs.writeTextDir "index.html" "<title>${name}</title><h1>${name}</h1>";
  moonraker = pkgs.writeText "moonraker.py" ''
    import http.server, json, pathlib
    state = pathlib.Path("/run/print-state")
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            now = state.read_text().strip() if state.exists() else "standby"
            body = json.dumps({"result": {"status": {"print_stats": {"state": now}}}}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        def log_message(self, *args):
            pass
    http.server.ThreadingHTTPServer(("127.0.0.1", 7125), Handler).serve_forever()
  '';
  serve = port: root: {
    wantedBy = [ "multi-user.target" ];
    serviceConfig.ExecStart = "${pkgs.python3}/bin/python3 -m http.server ${toString port} -d ${root}";
  };
in
pkgs.testers.runNixOSTest {
  name = "homeserver-tv";
  nodes.server = {
    imports = [ oberonModule ./tv.nix ];
    virtualisation = {
      cores = 4;
      memorySize = 5000;
      # Umbriel needs a real DRM device; the size is the laptop panel's.
      qemu.options = [ "-vga none" "-device virtio-gpu-pci,xres=1366,yres=768" ];
    };
    systemd.services = {
      mainsail = serve 80 (page "Mainsail");
      adguard = serve 3000 (page "AdGuard Home");
      cockpit-page = serve 9090 (page "Cockpit");
      moonraker = {
        wantedBy = [ "multi-user.target" ];
        serviceConfig.ExecStart = "${pkgs.python3}/bin/python3 ${moonraker}";
      };
    };
  };
  testScript = ''
    def tv(cmd):
        return f"runuser -u tv -- env XDG_RUNTIME_DIR=/run/user/$(id -u tv) {cmd}"

    def status_has(text, timeout=900):
        server.wait_until_succeeds(tv("oberon status") + f" | grep -E '{text}'", timeout=timeout)

    def umbriel_pid():
        return server.succeed(tv("systemctl --user show -P MainPID umbriel")).strip()

    def tv_is_up():
        status_has("^showing: +home$")
        status_has("loaded=true")
        for app in ["printer", "adguard", "cockpit"]:
            status_has(f"^  {app} +(running|showing)")
        for unit in ["umbriel", "oberon", "homeserver-print-hold"]:
            server.wait_until_succeeds(tv(f"systemctl --user is-active {unit}"), timeout=60)

    server.wait_for_unit("greetd.service")
    tv_is_up()
    server.sleep(5)
    server.screenshot("home")

    with subtest("Get apps is on, for the system install.sh builds"):
        server.wait_for_unit("oberon-store.service")
        server.succeed("systemctl show -P ExecStart oberon-store | grep -- '--configuration homeserver'")
        server.succeed(tv("oberon store status"), timeout=120)
        server.fail("systemctl is-enabled oberon-store-update.timer")
        failed = server.succeed("systemctl --failed --plain --no-legend").strip()
        assert not failed, failed

    with subtest("The phone terminal is on for oad only"):
        server.wait_for_unit("oberon-terminal.socket")
        server.succeed("systemctl cat oberon-terminal@.service | grep -- '\\--users.*oad.*--su'")
        import json
        users = json.loads(server.succeed("cat /etc/oberon/config.json"))["terminal"]["users"]
        assert users == ["oad"], users

    with subtest("Every tile opens"):
        for app in ["printer", "adguard", "cockpit", "system"]:
            server.succeed(tv(f"oberon open {app}"), timeout=120)
            status_has(f"^showing: +{app}$", 60)
        server.succeed(tv("oberon key back"))
        status_has("^showing: +home$", 60)

    with subtest("The screen stays on during a print"):
        server.succeed("echo printing > /run/print-state")
        status_has("^hold: +printing", 90)
        server.succeed(tv("oberon screen idle"))
        server.succeed(tv("oberon status") + " | grep on=true")
        server.succeed("echo complete > /run/print-state")
        # The last hold runs out, and the screen goes off after all.
        status_has("on=false", 200)
        server.succeed(tv("oberon home"))
        status_has("on=true", 60)

    with subtest("The TV comes back after the compositor crashes"):
        old = umbriel_pid()
        server.succeed(f"kill -KILL {old}")
        server.wait_until_succeeds(tv(f"systemctl --user show -P MainPID umbriel | grep -vx -e 0 -e {old}"), timeout=300)
        tv_is_up()

    server.fail("journalctl -b | grep -i 'ordering cycle'")
  '';
}
