<!-- ABOUTME: How to report a security problem in idevice-configurator. -->
<!-- ABOUTME: Written in Simplified Technical English. -->

# Security

## Report a problem

Do not open a public issue for a security problem. On GitHub, open the tab "Security" of this repository and click
"Report a vulnerability". Only the maintainers can read that report.

Tell us the version, the steps and the effect of the problem. Do not send backups, identities, tokens or passwords.

Only the newest release gets corrections.

## Files that you must protect

- **Identities** in `~/.local/share/idevice-configurator/identities`: a person who has this file can control the devices
  that you supervise with it.
- **Unlock tokens** in `~/.local/share/idevice-configurator/unlock-tokens`: together with the identity and the device, a
  token removes the passcode.
- **Profiles:** a profile contains its passwords as plain text.
- **Exports:** an exported file is not encrypted, also when the backup is encrypted.

The tool makes identities, tokens and exports readable only for your user. It does not encrypt them.
