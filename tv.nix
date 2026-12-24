{ config, pkgs, lib, ... }:
# TV screen on the laptop's own panel: Oberon (github:OmarDardery/oberon), a
# TV-style home screen on the Umbriel compositor with a phone remote.
# The Oberon NixOS module comes from the flake input (flake.nix, and the host
# flake that install.sh writes); this file only configures it for this server.
let
  oberon = config.programs.oberon;
  # Keeps the screen on while Klipper prints or is paused: renews a 2-minute
  # hold every minute, so the screen never turns off mid-print.
  printHold = pkgs.writeShellApplication {
    name = "homeserver-print-hold";
    runtimeInputs = [ pkgs.curl pkgs.gnugrep pkgs.coreutils oberon.package ];
    text = ''
      while true; do
        if state="$(curl -fsS --max-time 3 'http://127.0.0.1:7125/printer/objects/query?print_stats=state' 2>/dev/null)"; then
          if grep -Eq '"state": *"(printing|paused)"' <<<"$state"; then
            oberon hold printing 120 >/dev/null || true
          fi
        fi
        sleep 60
      done
    '';
  };
in {
  programs.oberon = {
    # Override with `programs.oberon.enable = false;` in configuration.nix to
    # go back to the plain text console.
    enable = lib.mkDefault true;
    # "Get apps" on the TV and the phone. Installed apps go into a profile of
    # their own; the server's versions still only move with this repository.
    # Set the PIN once with `sudo oberon store set-pin`.
    store = {
      enable = lib.mkDefault true;
      # The name install.sh gives the system in /etc/nixos/flake.nix; Oberon
      # would otherwise take the host name. autoUpdate stays off.
      configuration = lib.mkDefault "homeserver";
    };
    # A terminal in the phone remote. It asks for that user's password on this
    # server; over plain HTTP the password crosses the LAN unencrypted.
    terminal = {
      enable = lib.mkDefault true;
      users = lib.mkDefault [ "oad" ];
    };
    # The remote, straight on the LAN: http://192.168.1.240:8095 or, through
    # the AdGuard *.home.arpa rewrite, http://tv.home.arpa:8095. Plain HTTP
    # (HTTPS needs a domain and a DNS token, see Oberon's README).
    listenAddress = "0.0.0.0";
    port = 8095;
    openFirewall = true;
    allowedHosts = [ "tv.home.arpa" ];
    # The address the TV shows for the phone (fixed in module.nix).
    publicURL = "http://192.168.1.240:8095";
    # output = "eDP-1"; # empty: the focused screen, i.e. the laptop panel
    apps = {
      printer = {
        name = "Printer";
        icon = "printer";
        order = 1;
        url = "http://127.0.0.1/"; # Mainsail, the nginx default site
        keepOnIdle = true; # watching a print: no screensaver over it
      };
      adguard = {
        name = "AdGuard";
        icon = "shield";
        order = 2;
        url = "http://127.0.0.1:3000/";
      };
      cockpit = {
        name = "Cockpit";
        icon = "server";
        order = 3;
        # Cockpit serves plain HTTP to localhost, so no certificate warning.
        url = "http://localhost:9090/";
      };
      system = {
        name = "System";
        icon = "cpu";
        order = 4;
        command = [ "foot" "--app-id" "oberon.system" "btop" ];
        backKey = "@home"; # btop would open its own menu on Escape
      };
    };
  };

  # The Cockpit tile's origin (plain HTTP, accepted only from this machine).
  services.cockpit.allowed-origins = lib.mkIf oberon.enable [ "http://localhost:9090" ];

  # The System tile's terminal and monitor.
  environment.systemPackages = lib.mkIf oberon.enable [ pkgs.foot pkgs.btop ];

  # The TV's browsers shouldn't crowd out the printer: above this much memory
  # (of 16 GB) the kernel reclaims from the TV first.
  systemd.user.services.oberon.serviceConfig = lib.mkIf oberon.enable { MemoryHigh = "6G"; };

  # Print-aware screen: only in the Oberon session, as the TV user.
  systemd.user.services.homeserver-print-hold = lib.mkIf oberon.enable {
    description = "Keep the TV screen on while the printer prints";
    wantedBy = [ "graphical-session.target" ];
    partOf = [ "graphical-session.target" ];
    # The target has to be named here: oberon.service starts after it, so
    # without this systemd sees a circle and drops this service.
    after = [ "graphical-session.target" "oberon.service" ];
    unitConfig.ConditionEnvironment = "OBERON_SESSION=1";
    serviceConfig = {
      ExecStart = lib.getExe printHold;
      Restart = "on-failure";
      RestartSec = 10;
    };
  };
}
