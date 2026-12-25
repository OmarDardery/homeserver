{
  description = "Native NixOS homeserver installer";
  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
  inputs.sops-nix = {
    url = "github:Mic92/sops-nix/d5abe5e53200ad48254e8e6bd95e6cef94e66577";
    inputs.nixpkgs.follows = "nixpkgs";
  };
  # TV home screen and phone remote on the laptop screen (tv.nix). Brings its
  # own pinned Umbriel release; don't make it follow this nixpkgs.
  # Pinned to a commit of main. Change to .../release once that branch exists.
  inputs.oberon.url = "github:OmarDardery/oberon/9bb5478b8ebb2a8b9be39724f8b88a0f2537b3b8";
  # Cockpit dashboard, KVM/libvirt and the demo VMs (nixpit.nix).
  # Pinned to a commit of dardery/jolly-dijkstra-3rqn5k. Change to main once it is merged.
  inputs.nixpit = {
    url = "github:OmarDardery/NixPit/c798f2efcd14e6d9b13c945bc284dbcba9cbe8c3";
    inputs.nixpkgs.follows = "nixpkgs";
    inputs.sops-nix.follows = "sops-nix";
  };
  outputs = { self, nixpkgs, sops-nix, oberon, nixpit }:
    let
      systems = [ "x86_64-linux" "aarch64-linux" ];
      forAll = nixpkgs.lib.genAttrs systems;
    in {
      nixosModules.default = { imports = [ sops-nix.nixosModules.sops oberon.nixosModules.default nixpit.nixosModules.default ./module.nix ]; };
      nixosConfigurations.test = nixpkgs.lib.nixosSystem {
        system = "x86_64-linux";
        modules = [ self.nixosModules.default {
          system.stateVersion = "26.05";
          fileSystems."/" = { device = "/dev/vda"; fsType = "ext4"; };
          boot.loader.grub.device = "/dev/vda";
        } ];
      };
      # The TV screen, booted in a virtual machine.
      checks.x86_64-linux.tv = import ./tv-test.nix {
        pkgs = nixpkgs.legacyPackages.x86_64-linux;
        oberonModule = oberon.nixosModules.default;
      };
      # NixPit next to AdGuard Home, booted in a virtual machine.
      checks.x86_64-linux.nixpit = import ./nixpit-test.nix {
        pkgs = nixpkgs.legacyPackages.x86_64-linux;
        modules = [ sops-nix.nixosModules.sops nixpit.nixosModules.default ];
      };
      packages = forAll (system:
        let
          pkgs = nixpkgs.legacyPackages.${system};
          klipper-deploy = pkgs.writeShellApplication {
            name = "homeserver-klipper-deploy";
            runtimeInputs = [ pkgs.coreutils pkgs.findutils pkgs.gnused pkgs.gnugrep pkgs.curl pkgs.jq pkgs.systemd ];
            text = ''
              export HOMESERVER_SOURCE=${self.outPath}
              ${builtins.readFile ./klipper-deploy.sh}
            '';
          };
        in {
          inherit klipper-deploy;
          default = pkgs.writeShellApplication {
            name = "homeserver-install";
            runtimeInputs = [ pkgs.coreutils pkgs.findutils pkgs.gnused pkgs.sops pkgs.age klipper-deploy ];
            text = ''
              export HOMESERVER_SOURCE=${self.outPath}
              export HOMESERVER_REV=${self.rev or self.dirtyRev or "unknown"}
              export HOMESERVER_NIXPKGS_REV=${nixpkgs.rev}
              export HOMESERVER_SOPS_REV=${sops-nix.rev}
              export HOMESERVER_OBERON_REV=${oberon.rev}
              export HOMESERVER_NIXPIT_REV=${nixpit.rev}
              ${builtins.readFile ./install.sh}
            '';
          };
        });
      apps = forAll (system: {
        default = { type = "app"; program = "${self.packages.${system}.default}/bin/homeserver-install"; };
        klipper-deploy = { type = "app"; program = "${self.packages.${system}.klipper-deploy}/bin/homeserver-klipper-deploy"; };
      });
    };
}
