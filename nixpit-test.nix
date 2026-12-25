# Boots nixpit.nix next to a real AdGuard Home in a virtual machine: Cockpit must come from
# NixPit, AdGuard must keep port 53 while VMs get DHCP, and demo disks must be created once.
# The demo VMs need KVM inside this VM, so they are not started here.
{ pkgs, modules }:
pkgs.testers.runNixOSTest {
  name = "homeserver-nixpit";
  nodes.server = { lib, ... }: {
    imports = modules ++ [ ./nixpit.nix ];
    virtualisation = { cores = 2; memorySize = 3000; diskSize = 8000; };
    services.adguardhome = {
      enable = true;
      settings.dns = { bind_hosts = [ "0.0.0.0" ]; port = 53; upstream_dns = [ "127.0.0.1:5399" ]; };
    };
    services.nginx.enable = true;
    environment.systemPackages = [ pkgs.dig ];
    # Exercise the network without the VMs, which cannot run here.
    services.nixpit.workloads.vms = lib.mkForce { };
    systemd.services.nixvirt.unitConfig.ConditionPathExists = lib.mkForce [ ];
    sops.age.keyFile = "/var/lib/test-age.key";
  };
  testScript = ''
    server.wait_for_unit("multi-user.target")
    server.wait_for_unit("cockpit.socket")
    server.wait_for_unit("adguardhome.service")
    server.wait_until_succeeds("ss -lun | grep -F ':53 '")
    server.succeed("systemctl show -P Result nixvirt.service | grep -x success")
    server.succeed("virsh net-list | grep -E 'default +active'")

    # A restart of the network while AdGuard holds port 53 is the hard case.
    server.succeed("virsh net-destroy default", "virsh net-start default")
    owners = server.succeed("ss -lunp 'sport = :53'")
    assert "dnsmasq" not in owners, owners
    server.succeed("ss -lunp 'sport = :67' | grep dnsmasq")
    server.succeed("dig +time=5 +tries=1 @192.168.122.1 example.com | grep 'status:'")
    server.succeed("grep dns-server,192.168.122.1 /var/lib/libvirt/dnsmasq/default.conf")

    # Disks: created, bootable format, and never overwritten.
    disks = "/var/lib/libvirt/images"
    for name in ["debian", "alpine", "nixos"]:
        server.succeed(f"qemu-img info {disks}/showcase-{name}.qcow2 | grep 'file format: qcow2'")
    server.succeed(f"echo mine > {disks}/showcase-alpine.qcow2")
    server.succeed("systemctl restart showcase-disks.service")
    server.succeed(f"grep -x mine {disks}/showcase-alpine.qcow2")

    # Both panels ship the shared theme and its fonts.
    for panel in ["nixpit", "nixpit-vmhealth"]:
        server.succeed(f"test -r /etc/cockpit/share/cockpit/{panel}/theme.js")
        server.succeed(f"test -r /etc/cockpit/share/cockpit/{panel}/fonts/geist.woff2")

    # The panel's backend is read-only and lists the showcase.
    server.succeed("nixpit-repo status | grep showcase")
    server.fail("nixpit-repo update-all")
  '';
}
