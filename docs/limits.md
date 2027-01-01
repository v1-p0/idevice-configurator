<!-- ABOUTME: What the tool cannot do, and what the authors did not test. -->
<!-- ABOUTME: Written in Simplified Technical English. -->

# Limits

The tool does not do these tasks:

- It does not buy apps that cost money. Buy the app on the device first.
- It does not add photos to the photo library or songs to the music library. It only copies them from the device.

These limits also apply:

- The tool cannot read reminders from iOS 15 or earlier, the text of locked notes, or drawings in notes.
- A song from Apple Music has copy protection. A copy of its file does not play.
- `music pull` adds the location on the device to the names of songs that have the same artist, album and title. If you add
  such a song later, the command copies the earlier song again under its longer name.
- Apple does not document the databases in a backup. A new iOS version can change them.
- The tool cannot remove Activation Lock.
- The tool is not an MDM server. Automated Device Enrollment needs Apple Business Manager or Apple School Manager.
- A restore can remove profiles or supervision on some iOS versions. Run `status` and `profile list` after a restore.
- The authors did not test the tool on macOS. For Windows, see [Windows](installation.md#windows).
- On Windows, the administrators of the computer can also read the private files, such as identities and exports.

## Related projects

- [pymobiledevice3](https://github.com/doronz88/pymobiledevice3) is the library that this tool uses for the Apple protocols.
- [iDescriptor](https://github.com/iDescriptor/iDescriptor) is a general device manager. It also has AirPlay, a virtual
  location and a mounted file system.
- [configuratorlinux](https://github.com/dtg01100/configuratorlinux) enrolls supervised devices in a management server
  (MDM). It can also erase a device and install iOS from a file.
