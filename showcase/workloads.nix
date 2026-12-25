# Demo VMs for the NixPit dashboard. Disks come from images.nix. Log in as root without
# a password on the console in Cockpit → Virtual machines; nothing listens for logins.
{
  services.nixpit.workloads.vms = {
    # Debian 13: a normal installed system, so changes survive a restart.
    showcase-debian = {
      uuid = "4c0c8f0e-6a57-4d0a-9d52-0f6a1b7e3d01";
      vcpus = 1;
      memoryGiB = 1;
      disk = "/var/lib/libvirt/images/showcase-debian.qcow2";
    };
    # Alpine and NixOS run live from memory: a restart resets them.
    showcase-alpine = {
      uuid = "4c0c8f0e-6a57-4d0a-9d52-0f6a1b7e3d02";
      vcpus = 1;
      memoryGiB = 1;
      disk = "/var/lib/libvirt/images/showcase-alpine.qcow2";
    };
    # Serves http://showcase.home.arpa
    showcase-nixos = {
      uuid = "4c0c8f0e-6a57-4d0a-9d52-0f6a1b7e3d03";
      vcpus = 1;
      memoryGiB = 1;
      disk = "/var/lib/libvirt/images/showcase-nixos.qcow2";
    };
  };
}
