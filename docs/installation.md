<!-- ABOUTME: How to install idevice-configurator on Linux and Windows, and how to run it from a checkout. -->
<!-- ABOUTME: Written in Simplified Technical English. -->

# Installation

## Packages

Each [release](https://github.com/v1-p0/idevice-configurator/releases) has packages for x86_64 and aarch64.
They contain Python, Qt and all the other dependencies. `SHA256SUMS` has their checksums.

| System                    | Command                                                                |
| ------------------------- | ---------------------------------------------------------------------- |
| Debian 13, Ubuntu 24.04   | `sudo apt install ./idevice-configurator_VERSION-1_amd64.deb`          |
| Fedora                    | `sudo dnf install ./idevice-configurator-VERSION-1.x86_64.rpm`         |
| Arch Linux                | `sudo pacman -U idevice-configurator-VERSION-1-x86_64.pkg.tar.zst`     |
| Other distributions       | Make `idevice-configurator-VERSION-x86_64.AppImage` executable         |
| No installation           | Extract `idevice-configurator-VERSION-linux-x86_64.tar.gz`, use `bin/` |
| Windows 11, for one user  | Run `idevice-configurator-VERSION-windows-x86_64-setup.exe`            |
| Windows 11, for all users | `msiexec /i idevice-configurator-VERSION-windows-x86_64.msi`           |

The AppImage opens the desktop app. If you give it arguments, it runs the command-line tool.
With the AppImage or the archive, install `usbmuxd` yourself.

The packages need glibc 2.34 or newer on x86_64, and glibc 2.39 or newer on aarch64.

To check that the workflow of this repository made a file, use the [GitHub CLI](https://cli.github.com):

```sh
gh attestation verify FILE --repo v1-p0/idevice-configurator
```

## NixOS

Add the flake `github:v1-p0/idevice-configurator/vVERSION` as an input. Then use its module, which also starts `usbmuxd`:

```nix
imports = [ idevice-configurator.nixosModules.default ];
programs.idevice-configurator.enable = true;
```

## Run it from a checkout

1. Install `usbmuxd`. On CachyOS, run `sudo pacman -S usbmuxd`.
2. Run `uv sync` in this directory.
3. Connect the device by USB and unlock it.
4. Run `uv run idevice-configurator devices`. The output shows the UDID of the device.

The examples in the guides omit `uv run`.

## Windows

Windows support is a test version. All tests passed on Windows Server 2025 with the simulated iPhone, but they draw the
window off screen. The authors also tested a real iPhone on Windows 11. They made one backup by USB, ran commands that only
read from the device, and opened the page "Overview". They did not test a restore, Wi-Fi or the other pages.

1. Install the app Apple Devices from the Microsoft Store. It replaces `usbmuxd`.
2. Open Apple Devices one time and accept its license, because its service does not start before that.
3. Run `idevice-configurator-VERSION-windows-x86_64-setup.exe` from the release. It does not need administrator rights.
4. Open iDevice Configurator from the Start menu, or run `idevice-configurator devices` in a new terminal.

The installers have no signature, so Windows shows a warning when you open one. Compare its checksum with `SHA256SUMS` first.
A new version replaces the old one. To remove the app, use the page "Installed apps" in the Settings of Windows.
To run the app from the source code, install [uv](https://docs.astral.sh/uv/) and use the commands above.

The installers are for x86_64. They also permit Windows 11 on ARM64, which can run x86_64 programs by emulation.
The authors did not test the app on ARM64, with or without an iPhone. There is no native version for ARM64.

### Install it for all users

The MSI package installs the app for all the users of a computer, in `C:\Program Files\idevice-configurator`. It needs
administrator rights. Use it to install the app on many computers, for example with a group policy or Intune.

```bat
msiexec /i idevice-configurator-VERSION-windows-x86_64.msi /qn
msiexec /x idevice-configurator-VERSION-windows-x86_64.msi /qn
```

The first command installs the app without a window, and the second one removes it. A new version replaces the old one.
Each user must have the app Apple Devices, as in the steps above.

You cannot install both packages at the same time. To change the package, remove the other one first. Your data stays.

### Functions that do not work

These functions do not work on Windows:

- Automatic backups, because they need systemd.
- Updates of iOS.

Windows does not allow some characters in names, such as a colon. A single file gets a number in place of the character,
for example `12%3A30.txt`. The tool does not copy a folder from the device if a name in it has such a character.
