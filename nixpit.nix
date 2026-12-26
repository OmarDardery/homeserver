# NixPit: KVM/libvirt, Podman, Cockpit with the NixPit and VM Health pages, and the
# demo VMs in showcase/. NixPit provides the Cockpit service itself; module.nix only
# adds this server's settings to it. This repository deploys the server, so NixPit's
# own update, rollback and secret actions are off (use Cockpit → Secrets to update).
{ config, lib, pkgs, ... }:
let
  images = import ./showcase/images.nix { inherit pkgs; };
  pool = "/var/lib/libvirt/images";
in {
  imports = [ ./showcase/workloads.nix ];
  services.nixpit = {
    enable = true;
    selfManaged = false;
    repoSources.showcase = ./showcase;
    # AdGuard Home owns port 53 on every address; VMs use it as their DNS server.
    vmNetwork.dns = false;
  };
  # Alpine's live system ignores the shutdown signal. By default the server would stop VMs
  # one at a time and wait 5 minutes for each; ask all at once and wait 30 seconds.
  virtualisation.libvirtd = { parallelShutdown = 3; shutdownTimeout = 30; };
  virtualisation.podman.defaultNetwork.settings.dns_enabled = lib.mkForce false;
  # The age identity is created by homeserver-secrets-init, never by sops-nix.
  sops.age.generateKey = false;

  # Create each demo disk once. An existing disk is never overwritten.
  systemd.services.showcase-disks = {
    description = "Create the demo VM disks";
    wantedBy = [ "multi-user.target" ];
    before = [ "nixvirt.service" ];
    after = [ "systemd-tmpfiles-setup.service" ];
    path = [ pkgs.qemu-utils pkgs.coreutils ];
    serviceConfig = { Type = "oneshot"; RemainAfterExit = true; };
    script = ''
      install -d -m 0711 ${pool}
    '' + lib.concatStrings (lib.mapAttrsToList (name: image: ''
      if [[ ! -e ${pool}/${name}.qcow2 ]]; then
        rm -f ${pool}/${name}.qcow2.partial
        qemu-img convert -f ${image.format} -O qcow2 ${image.file} ${pool}/${name}.qcow2.partial
        mv ${pool}/${name}.qcow2.partial ${pool}/${name}.qcow2
      fi
    '') images);
  };
  systemd.services.nixvirt = {
    wants = [ "showcase-disks.service" ];
    after = [ "showcase-disks.service" ];
    # Without hardware virtualization no VM can run; don't fail the whole update for it.
    unitConfig.ConditionPathExists = "/dev/kvm";
  };

  # The NixOS demo VM's page, on the LAN only.
  services.nginx.virtualHosts."showcase.home.arpa".locations."/".proxyPass = "http://192.168.122.10";
}
