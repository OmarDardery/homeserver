# Source images for the demo VMs (workloads.nix), pinned by hash.
{ pkgs }:
let
  nixosGuest = import (pkgs.path + "/nixos/lib/eval-config.nix") {
    inherit (pkgs.stdenv.hostPlatform) system;
    modules = [ ./web.nix ];
  };
  # Debian asks for a locale and root password on the serial port at first boot. These VMs
  # have none, so it would wait forever. In the image's root filesystem (partition 1), mask
  # that service and give root the empty password the other demo VMs have.
  debian = pkgs.runCommand "showcase-debian.qcow2" {
    nativeBuildInputs = [ pkgs.qemu-utils pkgs.e2fsprogs pkgs.util-linux pkgs.jq ];
    src = pkgs.fetchurl {
      url = "https://cloud.debian.org/images/cloud/trixie/20261217-2695/debian-13-nocloud-amd64-20261217-2695.qcow2";
      hash = "sha512-YU+tPrYvqIY8/zDifdVyjmGoFfB9MeHDadqa+gD1EJzlz7sVamITaHL0iNbhU3vkk5ITrxgGZBVFKBc1lqRDeg==";
    };
  } ''
    qemu-img convert -O raw "$src" disk.raw
    start=$(sfdisk --json disk.raw | jq '.partitiontable.partitions[] | select(.node == "disk.raw1") | .start')
    root="disk.raw?offset=$((start * 512))"
    unit=/etc/systemd/system/systemd-firstboot.service
    debugfs -w -R "symlink $unit /dev/null" "$root"
    debugfs -R "stat $unit" "$root" | grep -F 'Fast link dest: "/dev/null"'
    debugfs -R "cat /etc/shadow" "$root" | sed 's/^root:!unprovisioned:/root::/' > shadow
    grep -q '^root::' shadow
    debugfs -w -f - "$root" <<'EOF'
    rm /etc/shadow
    write shadow /etc/shadow
    set_inode_field /etc/shadow mode 0100640
    set_inode_field /etc/shadow uid 0
    set_inode_field /etc/shadow gid 42
    EOF
    debugfs -R "cat /etc/shadow" "$root" | cmp - shadow
    e2fsck -fn "$root"
    qemu-img convert -c -O qcow2 disk.raw "$out"
  '';
in {
  showcase-debian = {
    format = "qcow2";
    file = debian;
  };
  showcase-alpine = {
    format = "raw";
    file = pkgs.fetchurl {
      url = "https://dl-cdn.alpinelinux.org/alpine/v3.25/releases/x86_64/alpine-virt-3.25.1-x86_64.iso";
      hash = "sha256-iYodvKhAlfjRVP6zTBkNLn0MFYBXv0ATtBtmYhLVc1I=";
    };
  };
  showcase-nixos = {
    format = "raw";
    file = "${nixosGuest.config.system.build.isoImage}/iso/${nixosGuest.config.image.fileName}";
  };
}
