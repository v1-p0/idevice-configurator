# ABOUTME: Nix flake for idevice-configurator: the package, its overlay and a NixOS module, with a check that
# ABOUTME: runs the commands. The dependencies are the wheels that uv.lock pins.

{
  description = "idevice-configurator - supervise and manage iPhones and iPads from Linux";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/48e834d301be73d566e432864f8165bab20bed56";

  outputs =
    { self, nixpkgs, ... }:
    let
      inherit (nixpkgs) lib;

      forAllSystems =
        f:
        lib.genAttrs [
          "x86_64-linux"
          "aarch64-linux"
        ] (system: f nixpkgs.legacyPackages.${system});
    in
    {
      packages = forAllSystems (pkgs: {
        default = pkgs.callPackage ./packaging/nix/package.nix { };
      });

      # For a NixOS configuration, see the module below. This is for a
      # configuration that only wants the package: `pkgs.idevice-configurator`.
      overlays.default = final: _prev: {
        idevice-configurator = final.callPackage ./packaging/nix/package.nix { };
      };

      nixosModules.default = import ./packaging/nix/module.nix self;

      checks = forAllSystems (
        pkgs:
        let
          package = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
        in
        {
          # The app has no end of its own, so 124 from timeout means that its window stayed open.
          commands = pkgs.runCommand "idevice-configurator-commands" { } ''
            export HOME="$TMPDIR" QT_QPA_PLATFORM=offscreen QT_QUICK_BACKEND=software
            ${package}/bin/idevice-configurator profile kinds | grep -i wi-fi
            status=0
            timeout 15 ${package}/bin/idevice-configurator-gui || status=$?
            [ "$status" -eq 124 ]
            touch $out
          '';

          # The module evaluates, and it starts usbmuxd.
          module =
            let
              system = lib.nixosSystem {
                modules = [
                  self.nixosModules.default
                  {
                    nixpkgs.hostPlatform = pkgs.stdenv.hostPlatform.system;
                    system.stateVersion = lib.trivial.release;
                    programs.idevice-configurator.enable = true;
                  }
                ];
              };
            in
            assert system.config.services.usbmuxd.enable;
            assert lib.elem package system.config.environment.systemPackages;
            pkgs.emptyFile;
        }
      );
    };
}
