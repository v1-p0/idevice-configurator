<!-- ABOUTME: How to create, edit, sign and install configuration profiles. -->
<!-- ABOUTME: Written in Simplified Technical English. -->

# Configuration profiles

![The profile editor with the restrictions of iOS](images/profile-editor.webp)

## Install profiles

With `--identity`, a supervised device installs the profile without a prompt.
Without it, you must approve the profile on the device.

```fish
idevice-configurator profile restriction-keys
idevice-configurator profile restrictions --deny allowCamera --output restrictions.mobileconfig
idevice-configurator profile kiosk com.apple.mobilesafari --output kiosk.mobileconfig
idevice-configurator profile wifi "My Network" --output wifi.mobileconfig
idevice-configurator profile install kiosk.mobileconfig --identity home
idevice-configurator profile list
idevice-configurator profile remove idevice-configurator.kiosk --identity home
```

A kiosk profile locks the device to one app. Many restrictions operate only on a supervised device.

**Warning:** a Wi-Fi profile contains the password of the network as plain text.

## Create and edit a profile

One profile can contain many kinds of settings. The tool has all the settings that Apple describes for iOS.
It leaves out the settings that only other systems have, for example those of macOS.
These are 49 kinds, for example Wi-Fi, VPN, passcode, restrictions, certificates, accounts, notifications and the home screen.

1. List the kinds of settings. Then list the keys of one kind.

   ```fish
   idevice-configurator profile kinds
   idevice-configurator profile kinds wi-fi
   ```

2. Create the profile, and add settings to it.

   ```fish
   idevice-configurator profile create school.mobileconfig "School"
   idevice-configurator profile add school.mobileconfig passcode minLength=6
   idevice-configurator profile add school.mobileconfig wi-fi SSID_STR=Classroom Password
   ```

   Write only the key of a password. The command asks for the password.

3. Show the numbers of the settings. Then change or remove them by number. Number 0 is the profile itself.

   ```fish
   idevice-configurator profile show school.mobileconfig
   idevice-configurator profile edit school.mobileconfig 1 minLength=8
   idevice-configurator profile drop school.mobileconfig 2
   ```

4. Look for missing values. You can also give the versions of iOS on your devices.
   Then the command finds the settings that one of these versions does not have.

   ```fish
   idevice-configurator profile check school.mobileconfig --from-ios 17 --to-ios 26
   ```

| Value                    | How to write it                                                                  |
| ------------------------ | -------------------------------------------------------------------------------- |
| A key in a group         | `DNSSettings.DNSProtocol=TLS`                                                    |
| An entry of a list       | `Pages.0.1.BundleID=com.example.notes`. The first entry has the number 0.        |
| A list of simple values  | Write the key again for each value.                                              |
| A file, or property list | The path of the file, for example `PayloadContent=authority.pem`                 |
| No value                 | `minLength=`                                                                     |
| Another payload type     | `profile add FILE com.example.type --raw settings.plist`                         |
| A certificate            | The UUID that `profile show` gives. The desktop app has a menu with their names. |

When you install a changed profile, it replaces the earlier version on the device.
The editor also opens profiles from other programs. It keeps the settings that it does not know.

You can show, check, export and import the settings of a signed profile. The tool does not check the signature.
A change breaks the signature, so the commands that change a profile refuse a signed one.
Write a copy without the signature, and change the copy. Then you can sign it again.

```fish
idevice-configurator profile unsign school-signed.mobileconfig school.mobileconfig
```

The desktop app opens a signed profile in a blueprint. If you save the profile, the app removes the signature.
The tool cannot read a signature in the BER form with indefinite lengths. The device can possibly read it.

You can move settings between profiles and files. The tool gives the copies their own identifiers.
References to a certificate follow if you import the certificate at the same time.

| Task                                                | Command                                                         |
| --------------------------------------------------- | --------------------------------------------------------------- |
| Import all the settings of another profile          | `profile import school.mobileconfig other.mobileconfig`         |
| Import only the settings with the numbers 1 and 3   | `profile import school.mobileconfig other.mobileconfig 1 3`     |
| Import a property list or JSON                      | `profile import school.mobileconfig rules.json --kind passcode` |
| Export the settings with the number 2               | `profile export school.mobileconfig 2 wifi.plist`               |
| Duplicate the settings with the number 2            | `profile duplicate school.mobileconfig 2`                       |
| Change a copied file into another, separate profile | `profile renew copy.mobileconfig`                               |
| Find settings by their name                         | `profile search school.mobileconfig camera`                     |
| Move an entry of a list one place up                | `profile raise school.mobileconfig 1 Pages.0.1`                 |

In the desktop app, these functions are in the menu "More" of the editor. There you can also copy and paste settings.
You can also drop files on the editor and on the page Blueprints.

The editor in the desktop app has these functions:

- The search finds the settings by name, also those that the profile does not have.
  If you click such a result, the editor adds the settings to the profile.
- The restrictions are in sections. Each section shows how many of its settings have a value.
- "Only with a value" hides the settings that the profile does not contain. An empty check box is also a value.
- "Name and description" contains the labels and the identifier of the settings. These fields are optional,
  because the editor makes the identifier.
- "Other keys" shows the keys that Apple's schema does not have. The search does not find these keys.
  To change them, click "Edit as text…". This is not possible for the general settings.

You can sign a profile with a supervision identity or with your own certificate.
The command writes a signed copy, so keep the original file for later changes.

```fish
idevice-configurator profile sign school.mobileconfig school-signed.mobileconfig --identity home
idevice-configurator profile sign school.mobileconfig school-signed.mobileconfig --certificate company.p12
idevice-configurator profile sign school.mobileconfig school-signed.mobileconfig --certificate fullchain.pem --key privkey.pem
```

The certificate can be a `.p12`, `.pfx`, `.pem`, `.crt` or `.cer` file. The key must be an RSA or an elliptic curve (ECDSA) key.
If the key is encrypted, the command asks for its password. The tool does not store the key or the password.
The signature includes the other certificates in the file, for example those of the authority.
The device shows the signature as verified only if it trusts the certificate.

Some kinds operate only on a supervised device. A device accepts some other kinds only from a management server (MDM).
The list of the kinds tells you this.

**Warning:** a profile contains its passwords as plain text.
