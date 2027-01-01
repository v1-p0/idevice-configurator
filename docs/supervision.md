<!-- ABOUTME: How to supervise a device, use blueprints and remove a forgotten passcode. -->
<!-- ABOUTME: Written in Simplified Technical English. -->

# Supervision

## Supervise a device

iOS accepts supervision only on an erased device.

**Warning:** the `erase` command erases all data on the device. Make a backup first.
Sign out of Find My first. If you do not, Activation Lock asks for the Apple Account after the erase.

1. Create an identity. Do this one time for all your devices.

   ```fish
   idevice-configurator identity create home --organization "My Home"
   ```

2. Copy the identity file to a safe location. You cannot manage the supervised devices without it.
   A person who has this file can control the devices.
3. Erase the device.

   ```fish
   idevice-configurator erase --confirm UDID
   ```

4. Wait for the Hello screen. Then supervise the device.

   ```fish
   idevice-configurator supervise --identity home
   ```

   If the device is not activated, the command stops. Add `--activate` to activate the device.
   Activation sends the device identifiers to Apple.

5. Check the result.

   ```fish
   idevice-configurator status
   ```

## Set up devices with a blueprint

A blueprint is a set of profiles, apps, one wallpaper and one home screen layout. You can apply it to many devices.

```fish
idevice-configurator blueprint create school
idevice-configurator blueprint add school school.mobileconfig notes.ipa wallpaper.png
idevice-configurator blueprint show school
idevice-configurator blueprint apply school --identity home
idevice-configurator --all-devices blueprint apply school --identity home
```

- `blueprint add-home-screen school` adds the home screen of the attached device.
- The blueprint contains copies of the files. `blueprint show` gives their paths, and `profile edit` accepts these paths.
- The command installs the profiles last, because their restrictions can block the other steps.
- If one step fails, the command continues with the next step. At the end it lists the failed steps.
- Without `--identity`, the blueprint can have only one profile and no wallpaper.

In the desktop app, the page Blueprints has the same functions and an editor for the profiles.

![The page Blueprints](images/blueprints.webp)

## Remove a forgotten passcode

This works only on a device that you supervise, and only if you save a token before you forget the passcode.

1. Remove the passcode in the Settings app of the device.
2. Run `idevice-configurator passcode save-token --identity home`.
3. Set the passcode again.
4. If you forget the passcode, run `idevice-configurator passcode clear --identity home --confirm UDID`.
5. If the device is no longer paired, run `idevice-configurator pair --identity home`.

**Warning:** a person who has the token, the identity and the device can remove the passcode. The token is in
`~/.local/share/idevice-configurator/unlock-tokens`. Only your user can read it, but it is not encrypted.
