# The NixOS demo VM: a live system (runs from memory) that serves one page.
{ lib, modulesPath, pkgs, ... }: {
  imports = [
    "${modulesPath}/installer/cd-dvd/iso-image.nix"
    "${modulesPath}/profiles/qemu-guest.nix"
    "${modulesPath}/profiles/minimal.nix"
  ];
  system.stateVersion = lib.trivial.release;
  isoImage.squashfsCompression = "zstd -Xcompression-level 6";
  # Boot from a virtual hard disk, not only from a CD drive.
  isoImage.makeUsbBootable = true;
  boot.loader.timeout = lib.mkForce 1;
  boot.kernelParams = [ "console=ttyS0" "console=tty0" ];
  networking = {
    hostName = "showcase-nixos";
    useDHCP = false;
    interfaces.eth0.ipv4.addresses = [ { address = "192.168.122.10"; prefixLength = 24; } ];
    usePredictableInterfaceNames = false;
    defaultGateway = "192.168.122.1";
    nameservers = [ "192.168.122.1" ];
    firewall.allowedTCPPorts = [ 80 ];
  };
  users.users.root.initialHashedPassword = "";
  services.nginx = {
    enable = true;
    virtualHosts.default = {
      default = true;
      root = pkgs.writeTextDir "index.html" ''
        <!doctype html>
        <html lang="en">
        <meta charset="utf-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>NixPit demo VM</title>
        <style>body{background:#000;color:#ededed;font:18px/1.6 system-ui,sans-serif;max-width:40rem;margin:20vh auto;padding:0 1.5rem}p{color:#a1a1a1}</style>
        <h1>Served from a NixPit VM</h1>
        <p>This page runs on a NixOS virtual machine. Its operating system, web server and this text are all declared in one Nix file.</p>
        </html>
      '';
    };
  };
}
