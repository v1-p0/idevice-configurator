<!-- ABOUTME: How to make, restore, read and export backups, and how to move to a new device. -->
<!-- ABOUTME: Written in Simplified Technical English. -->

# Backups and records

## Make and use backups

| Task                          | Command                                                               |
| ----------------------------- | --------------------------------------------------------------------- |
| Encrypt the backups           | `backup encryption enable`                                            |
| Make a backup                 | `backup create DIRECTORY`                                             |
| Make a complete backup        | `backup create DIRECTORY --full`                                      |
| Keep three older versions     | `backup create DIRECTORY --keep 3`                                    |
| Make a backup each day        | `backup schedule DIRECTORY --every daily`                             |
| Stop the automatic backups    | `backup unschedule`                                                   |
| Show the last automatic one   | `backup status`                                                       |
| See if encryption is on       | `backup encryption status`                                            |
| Show the state of a backup    | `backup info DIRECTORY/UDID`                                          |
| Find a file in a backup       | `backup files DIRECTORY/UDID --search TEXT`                           |
| Extract one file              | `backup extract DIRECTORY/UDID DESTINATION --file DOMAIN/PATH`        |
| Show the backups or the files | `backup list DIRECTORY`, `backup files DIRECTORY/UDID`                |
| Restore a backup              | `backup restore DIRECTORY --confirm UDID`                             |
| Restore to a different device | `backup restore DIRECTORY --source OLD_UDID --confirm UDID`           |
| Restore the data of one app   | `backup restore-app DIRECTORY ID --confirm UDID`                      |
| Extract files from a backup   | `backup extract DIRECTORY/UDID DESTINATION --domain CameraRollDomain` |

- iOS saves the call history only in an encrypted backup.
- A backup in the same folder uses the previous one. The device sends only new and changed files.
  With `--full`, the device sends all the files again.
- iOS changes the previous backup during the new one. If the new one stops, the backup can be incomplete.
  With `--keep`, the tool also keeps older versions, each in its own folder.
  On a file system such as Btrfs, the versions share the space of the files that did not change.
- An automatic backup first tries the cable, then the address that the schedule saved. Then it searches the network.
  It keeps the device awake until the backup is complete.
- iOS refuses to back up a locked device, and it can ask for the passcode at the start of a backup.
  Unlock the device and enter the passcode. The computer cannot do this for you.
  Thus select a time when you are near the device. A notification tells you when a backup starts or is due.
  Notifications need the program `notify-send`.
- After a problem, the tool tries again every 15 minutes until the backup is complete.
  If it does not find the device, it shows one notification. When it finds the device, it shows one notification
  about the passcode. If the problem continues, it shows them again each day.
- The page "Backup" of the desktop app shows the result of the last automatic backup.
- On that page you select the hour of a daily or weekly backup. A weekly backup starts on Monday.
- If you set a schedule with an earlier version of this tool, set it again to get these functions.
- To restore the data of one app, install the app on the device first. The other data on the device stays.
  Apps of the same developer can share a part of the data. The restore also replaces that part.
- Each older version is a full copy. On Btrfs and similar file systems the copies share their disk space.

## Move to a new device

**Warning:** this function is experimental. The authors did not test the restore on a real new device. Keep the old
device and its data until you have checked the new one.

The page "Move" of the desktop app has four steps: the old device, its backup, the new device and the restore.
The app does not change the old device, unless you click "Encrypt" to encrypt its backups. Without encryption, the saved
passwords and the Health data do not move.

Before the restore, the app checks the new device. "Continue" stays off if one of these checks fails:

- It is not the device in the backup, and it is activated.
- Its iOS is not older than the iOS in the backup.
- Find My is off.
- The backup is complete, and it is not larger than the storage of the device.

If the app cannot read a value, it shows a warning. A warning does not stop the restore.

These commands do the same. Make the backup of the old device with `backup create`. Then connect the new device.

```fish
idevice-configurator move check DIRECTORY/OLD_UDID
idevice-configurator move restore DIRECTORY/OLD_UDID --confirm NEW_UDID
```

The eSIM, the cards in Apple Pay, and Face ID or Touch ID do not move. The device downloads the apps from the App Store.

## Read records

```fish
idevice-configurator messages chats DIRECTORY/UDID
idevice-configurator messages show DIRECTORY/UDID --chat "Jana Nováková" --search dinner
idevice-configurator contacts pictures DIRECTORY/UDID FOLDER
```

- `show` operates with all the kinds in "Export records". In a terminal it cuts long text at the edge of the window.
- With `--json`, the field `files` has the names of the attached files. `backup extract --file` accepts these names.

## Export records

```fish
idevice-configurator messages export DIRECTORY/UDID messages.pdf --files attachments
```

The kinds are `messages`, `whatsapp`, `contacts`, `calls`, `voicemail`, `voice-memos`, `notes`, `calendar`, `reminders`,
`wallet`, `safari-history` and `safari-bookmarks`.
The suffix of the file selects the format: `.jsonl`, `.csv`, `.html` or `.pdf`. Contacts also have `.vcf`, and the
calendar also has `.ics`. PDF needs the extra `gui`.

```fish
idevice-configurator messages export DIRECTORY/UDID jana.html --chat "Jana Nováková" --from 2026-12-01 --to 2026-12-31
```

- `--chat` exports one chat of `messages` or `whatsapp`. Use the name that the page "Data" shows.
- `--from` and `--to` limit the export to these days. The last day is included. `contacts` and `safari-bookmarks` have
  no days. An event in the calendar counts on its first day.
- Messages have the names from the contacts in the backup. The field `address` has the number or the email address.

`--files` also copies the photos, recordings and other files that the records name. The export continues if a file is
missing or damaged. It shows the number of missing files and the names of damaged files. If it finds files
but all of them are damaged, the exit code is 1.
