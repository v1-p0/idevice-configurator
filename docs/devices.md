<!-- ABOUTME: How to manage a device: Wi-Fi connections, apps, files, photos, the screen and iOS updates. -->
<!-- ABOUTME: Written in Simplified Technical English. -->

# Devices

## Connect without a cable

1. Connect the device by USB one time, and pair it.
2. Run `idevice-configurator wifi on`.
3. Remove the cable. The device and the computer must be on the same network.
4. Write `--udid UDID` before the command. The tool searches the network if the device is not attached.

If the search does not find the device, write `--host ADDRESS` also. A firewall can block the search.

A locked iPhone leaves the network after some seconds. The desktop app asks the iPhone to stay awake while it is
connected by Wi-Fi. This uses more of its battery. The check box in "Connect by Wi-Fi" switches this off. If the app
stops, the request ends after 3 minutes. The tool cannot wake a device that is already asleep. Unlock the device, and the
app connects again. For a long command, write `--stay-awake` before the command. Then the device stays awake until the
command ends.

## Manage a device

| Task                         | Command                                                   |
| ---------------------------- | --------------------------------------------------------- |
| Show the device data         | `info`, `battery`                                         |
| Show the live power          | `battery --watch`                                         |
| Show the space by type       | `storage`                                                 |
| Show the technical details   | `details`                                                 |
| Show the known devices       | `devices --known`                                         |
| Watch the connection         | `connection --watch`                                      |
| Change the app's settings    | `settings show`, `settings set --keep-awake off`          |
| Pair without a prompt        | `pair --identity home`                                    |
| Change the name              | `rename NAME`                                             |
| Set the wallpaper            | `wallpaper FILE.png --identity home`                      |
| Control the power            | `restart`, `shutdown`, `sleep`                            |
| List, install or remove apps | `apps list`, `apps install FILE.ipa`, `apps uninstall ID` |
| Add contacts from a vCard    | `contacts add FILE.vcf`                                   |
| Save the contacts            | `contacts save FILE.vcf`                                  |
| Copy the photos              | `photos pull DIRECTORY`                                   |
| List the photos              | `photos list --kind videos`                               |
| Copy some photos             | `photos copy DIRECTORY IMG_0001.HEIC IMG_0002.JPG`        |
| Save a photo as a picture    | `photos show IMG_0001.HEIC FILE.jpg`                      |
| Show the sizes of the apps   | `apps list --details`                                     |
| Save the icon of an app      | `apps icon ID FILE.png`                                   |
| Manage provisioning profiles | `provisioning list`, `install FILE`, `remove UUID`        |
| Copy the music               | `music pull DIRECTORY`                                    |
| Manage the media folder      | `files ls --long`, `files pull`, `files push`, `files rm` |
| Make or rename a folder      | `files mkdir PATH`, `files rename PATH NAME`              |
| Manage the files of an app   | `files ls /Documents --app ID`                            |
| Show the live log            | `log --match TEXT`                                        |
| Copy the crash reports       | `crashes pull DIRECTORY`                                  |
| Keep the home screen layout  | `home-screen save FILE`, `home-screen restore FILE`       |

- The commands that copy, save, extract or export do not replace files. For most of them, choose another name. These
  commands also accept `--force` to replace files:
  `photos pull`, `files pull`, `files push`, `crashes pull`, `home-screen save`, `profile kiosk`, `backup extract` and
  the `export` commands for records. For `profile restrictions` the option is `--replace`, because `--force` sets a
  restriction there.
- Write `--udid UDID` before the command if more than one device is connected.
- Write `--all-devices` before a command to run it on each attached device, one after the other. This works for
  `pair`, `supervise`, `wifi`, `wallpaper`, the power commands, `backup create`, `contacts add`,
  `blueprint apply` and `home-screen restore`. It also works when you install or remove apps and profiles.
- Write `--json` before the command for JSON output.
- Write `--stats` before the command to see the speed. At the end it shows the time and the amount of data.
- Close the desktop app before you use `settings set`. The app can write its own settings again.
- `details` hides private values, and values that the tool does not know. To see them, write `--private`.
- `photos copy` puts all the photos into one folder, and leaves out the files that are already there. It copies all the
  files of a photo. `--kind`, `--from` and `--to` select photos, also for `photos list`.
- `photos show` saves a picture with the edits, which any program can open. For a video, it saves the small picture.
  This command needs the extra `gui`.
- In a terminal, lists have aligned columns. `profile kinds` also cuts long text at the edge of the window.
  To read the full text, send the output to a program, for example `idevice-configurator profile kinds wi-fi | less`.
  A program gets one line for each entry, with tabs between the values.
- The tool asks for passwords. In a script, send them on standard input.
- `photos pull DIRECTORY --from 2026-12-01 --to 2026-12-31` copies only the photos of these days. The last day is included.
- `contacts add` changes no contact that is on the device, and leaves out equal contacts. It does not copy pictures,
  web addresses or birthdays without a year. The device can refuse contacts, for example if iCloud manages them.
- `contacts save` needs no backup. It saves the names, the companies, the numbers and the email addresses.
- iOS accepts a wallpaper only from the identity that supervises the device.
- An `.ipa` file must have a signature that the device accepts.

## Get apps from the App Store

This needs the program [ipatool](https://github.com/majd/ipatool), which is not from Apple. Install it yourself.

1. Run `ipatool auth login --email ADDRESS` one time. It asks for the password of your Apple Account and for the code.
2. Run `idevice-configurator store search NAME` to find the identifier of the app.
3. Run `idevice-configurator store download ID app.ipa`. For a free app that you never had, write `--purchase` also.
4. Run `idevice-configurator apps install app.ipa`.

`idevice-configurator store install ID` does steps 3 and 4, and keeps no file.

- This tool never gets your password. ipatool keeps the sign-in in the key store of your computer.
- The device must use the same Apple Account to open the app.
- An `.ipa` file can contain the name of your Apple Account. Do not share it.
- Apple can change its service at any time, and can restrict an account that uses other programs.

## Show the screen

Apple offers this only to developers, so you must prepare the device. Do this again after each restart.

1. Run `idevice-configurator screen prepare`.
2. If the command tells you to, switch on Developer Mode on the device. Then do step 1 again.
3. Run `idevice-configurator screen save screen.png`, or use the page "Tools" in the app.

Step 1 can download a disk image of Apple from GitHub. The app replaces the picture again and again until you close it.
`screen watch FILE` does the same with a file until you press Ctrl+C. An image viewer that reads a changed file again
then shows the live screen. `screen lock-screen FILE` saves the lock screen, and needs no preparation.

## Update iOS

**Warning:** this function is experimental. The authors did not test it on a real device. If it fails, the device can
stay in recovery mode, and you can lose its data. The safe way is on the device: Settings, General, Software Update.

The page "Update" of the desktop app installs the newest iOS and keeps the data.

1. Click "Look for an update". The app sends only the model of the device to the website `ipsw.me`.
2. Correct all the failed checks. "Install" stays off until the device passes them.
3. Click "Download". The file comes from Apple and has more than 10 GB. The app compares its checksum with the list.
4. Click "Install" and type the name of the device.

The update needs a USB cable, a battery level of 50 %, and a complete backup from the last 24 hours.
Do not disconnect the device, and do not let the computer sleep. You cannot cancel the installation or close the app.
After the restart, the device can show "Attempting data recovery" for a long time and ask for its passcode.

During an update the device is in recovery mode. On Linux, a user can control such a device only with a udev rule. The
package `libirecovery` contains this rule. If you do not have it, write this line to
`/etc/udev/rules.d/39-iphone-recovery.rules`:

```text
ACTION=="add", SUBSYSTEM=="usb", ATTR{idVendor}=="05ac", ATTR{idProduct}=="122[27]|128[0-3]", TAG+="uaccess"
```

Then run `sudo udevadm control --reload`.

These commands do the same. DIRECTORY is the folder of the backups.

```fish
idevice-configurator update check DIRECTORY
idevice-configurator update download
idevice-configurator update install DIRECTORY --confirm UDID
```

If the device shows a cable and a computer, click "Leave recovery mode" or run `update leave-recovery`. The log of the last update is
`~/.cache/idevice-configurator/update.log`.
