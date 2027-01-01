# ABOUTME: NixOS module of idevice-configurator: installs the app and starts usbmuxd, which talks to the devices.
# ABOUTME: flake.nix exports it as nixosModules.default and gives it the flake for the default package.

self:
{
  config,
  lib,
  pkgs,
  ...
}:
let
  cfg = config.programs.idevice-configurator;
in
{
  options.programs.idevice-configurator = {
    enable = lib.mkEnableOption "idevice-configurator, which supervises and manages iPhones and iPads";

    package = lib.mkOption {
      type = lib.types.package;
      default = self.packages.${pkgs.stdenv.hostPlatform.system}.default;
      defaultText = lib.literalMD "the package of this flake";
      description = "The idevice-configurator package to install.";
    };
  };

  config = lib.mkIf cfg.enable {
    environment.systemPackages = [ cfg.package ];
    services.usbmuxd.enable = true;
  };
}
