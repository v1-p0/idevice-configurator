<!-- ABOUTME: Start page of idevice-configurator: what it does, how to install it and the first steps. -->
<!-- ABOUTME: Written in Simplified Technical English. The guides are in docs/. -->
<!-- markdownlint-disable MD033 MD041 -->

<p align="center">
  <img src="assets/logo.svg" alt="Logo of idevice-configurator" width="128">
</p>

<h1 align="center">idevice-configurator</h1>

<p align="center">Supervise, configure and back up iPhones and iPads from Linux. You do not need a Mac.</p>
<!-- markdownlint-enable MD033 MD041 -->

- **Supervision:** manage an erased device with your own identity.
- **Profiles:** create, edit, sign and install configuration profiles.
- **Blueprints:** apply the same profiles, apps and home screen to many devices.
- **Backups:** make encrypted and automatic backups, and restore them.
- **Records:** export messages, WhatsApp, contacts, notes and more from a backup.

It is a free and open-source alternative to [iMazing](https://imazing.com) for Linux.
It has a desktop app and a command-line tool with the same functions, for USB and Wi-Fi.

![The desktop app with a simulated iPhone](docs/images/overview.webp)

| Profile editor                                                                      | Blueprints                                          |
| ----------------------------------------------------------------------------------- | --------------------------------------------------- |
| ![The profile editor with the restrictions of iOS](docs/images/profile-editor.webp) | ![The page Blueprints](docs/images/blueprints.webp) |

## Requirements

- Linux on x86-64 or ARM64, or Windows 11. Windows support is a test version.
- An iPhone or iPad, and a USB cable

## Install

Download the package for your system from the [releases](https://github.com/v1-p0/idevice-configurator/releases):

| System                    | Package                                               |
| ------------------------- | ----------------------------------------------------- |
| Debian 13, Ubuntu 24.04   | `.deb`                                                |
| Fedora                    | `.rpm`                                                |
| Arch Linux                | `.pkg.tar.zst`                                        |
| Other distributions       | `.AppImage` or `.tar.gz`                              |
| NixOS                     | [Flake](docs/installation.md#nixos)                   |
| Windows 11 (test version) | [`setup.exe` or `.msi`](docs/installation.md#windows) |

[Installation](docs/installation.md) has the commands.

## Use

Connect the device by USB, unlock it and open the app from the menu of your desktop. Or use the terminal:

```sh
idevice-configurator devices
idevice-configurator profile create home.mobileconfig "Home"
idevice-configurator profile add home.mobileconfig wi-fi SSID_STR=Garden Password
idevice-configurator profile install home.mobileconfig
```

iOS accepts supervision only on an erased device. Read [Supervision](docs/supervision.md) before you erase a device.

## More information

- [Desktop app](docs/desktop-app.md): the pages of the app
- [Supervision](docs/supervision.md): identities, blueprints and the passcode
- [Profiles](docs/profiles.md): create, edit, sign and install profiles
- [Devices](docs/devices.md): Wi-Fi, apps, files, photos, the screen and updates of iOS
- [Backups and records](docs/backups.md): backups, restores, exports and the move to a new device
- [Limits](docs/limits.md): what the tool cannot do, and related projects
- [Development](docs/development.md) and [contributions](CONTRIBUTING.md)
- [Changelog](CHANGELOG.md): the changes of each version
- [Security](SECURITY.md): how to report a problem

## Disclaimer

AI tools helped to develop this project.

The license is [GPL-3.0-or-later](LICENSE), because
[pymobiledevice3](https://github.com/doronz88/pymobiledevice3) uses that license.
The schema of the profiles has the MIT license of Apple. The icons of [Lucide](https://lucide.dev) have the ISC license.

This project has no connection with Apple or with DigiDNA, the maker of iMazing.
iPhone, iPad, iOS and Apple Configurator are trademarks of Apple Inc. iMazing is a trademark of DigiDNA.
