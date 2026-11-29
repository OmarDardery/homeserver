{ config, lib, pkgs, ... }:
let
  cfg = config.homeserver.agent;
  host = config;
  state = "/var/lib/homeserver/agent";
  pubDir = "${state}/ssh-pub";
  hostIp = "10.77.0.1";
  guestIp = "10.77.0.2";
  mac = "02:00:00:00:00:01";

  # Admin shell into the VM's persistent agy session (run with sudo on the host).
  agentCli = pkgs.writeShellApplication {
    name = "homeserver-agent";
    runtimeInputs = [ pkgs.openssh ];
    text = ''
      opts=(-i ${state}/id_ed25519 -o IdentitiesOnly=yes -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o LogLevel=ERROR)
      if (( $# )); then exec ssh "''${opts[@]}" agent@${guestIp} "$@"; fi
      exec ssh "''${opts[@]}" -t agent@${guestIp} tmux attach -t agy
    '';
  };
in {
  options.homeserver.agent.package = lib.mkOption {
    type = lib.types.package;
    description = "The agy CLI (antigravity-cli from the antigravity flake).";
  };

  config = {
    environment.systemPackages = [ agentCli ];

    # --- Host networking: a private tap network with NAT, no access to the LAN or host.
    networking.networkmanager.unmanaged = [ "interface-name:vm-*" ];
    networking.dhcpcd.denyInterfaces = [ "vm-*" ];
    systemd.network.enable = true;
    systemd.network.wait-online.enable = false; # NetworkManager owns the real link.
    systemd.network.networks."30-vm-agent" = {
      matchConfig.Name = "vm-agent";
      address = [ "${hostIp}/24" ];
      networkConfig.ConfigureWithoutCarrier = true;
      linkConfig.RequiredForOnline = "no";
    };
    networking.nat = {
      enable = true;
      externalInterface = "enp8s0";
      internalInterfaces = [ "vm-agent" ];
    };
    # The VM may reach the internet only: not host services, other LAN devices,
    # Podman networks or VPN ranges. Replies to host-initiated SSH are allowed.
    networking.firewall.extraCommands = ''
      iptables -w -D FORWARD -i vm-agent -j homeserver-agent 2>/dev/null || true
      iptables -w -D INPUT -i vm-agent -j DROP 2>/dev/null || true
      iptables -w -D INPUT -i vm-agent -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT 2>/dev/null || true
      iptables -w -F homeserver-agent 2>/dev/null || true
      iptables -w -X homeserver-agent 2>/dev/null || true
      iptables -w -N homeserver-agent
      for net in 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 169.254.0.0/16 100.64.0.0/10; do
        iptables -w -A homeserver-agent -d "$net" -j DROP
      done
      iptables -w -I FORWARD 1 -i vm-agent -j homeserver-agent
      iptables -w -I INPUT 1 -i vm-agent -j DROP
      iptables -w -I INPUT 1 -i vm-agent -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT
    '';
    networking.firewall.extraStopCommands = ''
      iptables -w -D FORWARD -i vm-agent -j homeserver-agent 2>/dev/null || true
      iptables -w -D INPUT -i vm-agent -j DROP 2>/dev/null || true
      iptables -w -D INPUT -i vm-agent -m conntrack --ctstate ESTABLISHED,RELATED -j ACCEPT 2>/dev/null || true
      iptables -w -F homeserver-agent 2>/dev/null || true
      iptables -w -X homeserver-agent 2>/dev/null || true
    '';

    # --- Admin SSH key (generated on the host, only its public half enters the VM).
    systemd.tmpfiles.rules = [
      "d ${state} 0700 root root -"
      "d ${pubDir} 0755 root root -"
    ];
    systemd.services.homeserver-agent-key = {
      description = "Generate the SSH key used to reach the agent VM";
      wantedBy = [ "microvms.target" ];
      before = [ "microvm@agent.service" ];
      after = [ "systemd-tmpfiles-setup.service" ];
      path = [ pkgs.openssh pkgs.coreutils ];
      serviceConfig = { Type = "oneshot"; RemainAfterExit = true; };
      script = ''
        [ -f ${state}/id_ed25519 ] || ssh-keygen -q -t ed25519 -N "" -C homeserver-agent -f ${state}/id_ed25519
        install -m 0644 ${state}/id_ed25519.pub ${pubDir}/authorized_keys
      '';
    };

    # --- The agent VM.
    microvm.vms.agent = {
      autostart = true;
      config = { config, pkgs, ... }:
        let
          # A D-Bus session plus an unlocked, empty-password keyring: agy keeps its
          # Google sign-in in the OS keyring, and the VM has no desktop to provide one.
          agyStart = pkgs.writeShellScript "agy-start" ''
            eval "$(echo -n "" | gnome-keyring-daemon --daemonize --login)"
            export GNOME_KEYRING_CONTROL
            agy || true
            exec bash -l
          '';
        in {
          system.stateVersion = host.system.stateVersion;
          networking.hostName = "agent";

          microvm = {
            hypervisor = "qemu";
            vcpu = 4;
            mem = 8192;
            interfaces = [{ type = "tap"; id = "vm-agent"; inherit mac; }];
            shares = [
              { proto = "virtiofs"; tag = "ro-store"; source = "/nix/store"; mountPoint = "/nix/.ro-store"; }
              { proto = "virtiofs"; tag = "agent-ssh"; source = pubDir; mountPoint = "/run/agent-ssh"; }
            ];
            volumes = [
              { image = "work.img"; mountPoint = "/work"; size = 51200; }
              { image = "home.img"; mountPoint = "/home/agent"; size = 4096; }
              { image = "nix-overlay.img"; mountPoint = "/nix/.rw-store"; size = 10240; }
            ];
            writableStoreOverlay = "/nix/.rw-store";
          };

          networking.useNetworkd = true;
          networking.nameservers = [ "1.1.1.1" "9.9.9.9" ];
          systemd.network.networks."20-lan" = {
            matchConfig.MACAddress = mac;
            address = [ "${guestIp}/24" ];
            gateway = [ hostIp ];
            dns = [ "1.1.1.1" "9.9.9.9" ];
          };
          networking.firewall.allowedTCPPorts = [ 22 ];

          services.openssh = {
            enable = true;
            authorizedKeysFiles = lib.mkForce [ "/run/agent-ssh/authorized_keys" ];
            settings = { PasswordAuthentication = false; PermitRootLogin = "no"; };
          };

          # The VM is the isolation boundary, so the agent gets full control inside it.
          users.users.agent = {
            isNormalUser = true;
            home = "/home/agent";
            extraGroups = [ "wheel" ];
            autoSubUidGidRange = true;
          };
          security.sudo.wheelNeedsPassword = false;
          nix.settings = {
            experimental-features = [ "nix-command" "flakes" ];
            trusted-users = [ "agent" ];
          };
          virtualisation.podman.enable = true;
          services.gnome.gnome-keyring.enable = true;
          systemd.tmpfiles.rules = [
            "d /work 0755 agent users -"
            "d /home/agent 0700 agent users -"
          ];

          environment.systemPackages = (with pkgs; [
            git gh tmux ripgrep fd jq curl wget unzip gnumake gcc nodejs python3
            go rustc cargo podman-compose dbus gnome-keyring libsecret
          ]) ++ [ cfg.package ];

          # Always-on tmux session running agy. Attach with `sudo homeserver-agent` on
          # the host; the window survives agy exiting so you can sign in or recover.
          systemd.services.agy-session = {
            description = "Persistent agy session";
            wantedBy = [ "multi-user.target" ];
            wants = [ "network-online.target" ];
            after = [ "network-online.target" ];
            path = [ pkgs.tmux pkgs.dbus pkgs.gnome-keyring pkgs.bashInteractive pkgs.coreutils cfg.package ];
            environment.HOME = "/home/agent";
            serviceConfig = {
              User = "agent";
              WorkingDirectory = "/work";
              Restart = "always";
              RestartSec = 10;
            };
            script = ''
              tmux has-session -t agy 2>/dev/null || \
                tmux new-session -d -s agy -c /work "dbus-run-session -- ${agyStart}"
              while tmux has-session -t agy 2>/dev/null; do sleep 5; done
            '';
          };
        };
    };
  };
}
