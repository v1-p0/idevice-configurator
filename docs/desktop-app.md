<!-- ABOUTME: The pages of the desktop app and what each one does. -->
<!-- ABOUTME: Written in Simplified Technical English. -->

# Desktop app

To open the app, use the menu of your desktop or run `idevice-configurator-gui`. From a checkout, do these steps:

1. Run `uv sync --extra gui`. This installs Qt.
2. Run `uv run idevice-configurator-gui`.
3. On Linux, run `make desktop-entry` to add the app and its icon to the menu of your desktop. The packages do this for you.

The app shows its pages in the sidebar, below the devices:

| Page       | Tasks                                                                                                                                                                |
| ---------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Overview   | Show the storage by type, the battery and the lock screen. Change the name. Restart the device. Allow Wi-Fi connections.                                             |
| Backup     | Make, encrypt, schedule and restore backups.                                                                                                                         |
| Data       | Read, search and export the records in a saved backup. See the pictures in chats and the cards of contacts. Copy single files.                                       |
| Photos     | Show the photos and videos by month. Double-click a photo to see it large. Copy the selected ones.                                                                   |
| Apps       | List, install and remove apps. Open the documents of an app. Restore the data of one app. Get apps from the App Store.                                               |
| Files      | Copy files to and from the device. Select, rename and delete files, and make folders. Copy all photos.                                                               |
| Manage     | Build, install and remove profiles. Manage provisioning profiles. Create an identity. Set the wallpaper. Remove a forgotten passcode. Supervise or erase the device. |
| Blueprints | Create and edit profiles. Keep sets of profiles, apps, a wallpaper and a home screen, and apply them to one or all devices.                                          |
| Tools      | Show the screen and the live log. Add and save contacts. Copy music and crash reports. Save and restore the layout of the home screen.                               |
| Move       | Move the data of an old device to a new one, in four steps. Experimental.                                                                                            |
| Update     | Update iOS with a cable. Experimental.                                                                                                                               |

The page "Overview" shows the space that is free now. iOS can free more space when it needs it, so the Settings app on
the device can show a higher number. The device does not give that number to a computer.

On the page "Photos", click a photo to select it. Hold Shift and click to select all the photos up to that one.
Double-click a photo, or press Return, to see it large. A video shows only its small picture.
A copy contains all the files of the photo: the video of a Live Photo, and the `.AAE` file with the edits.
Files that are already in the folder stay. Photos that are only in iCloud do not appear, because the device has no file.
To delete photos, use the Photos app on the device. This tool can delete only the file, and iOS does not expect that.

On the page "Data", View opens the records. In a chat, click a picture to see it large.
While you look at messages or WhatsApp, the app keeps the keys of the backup in memory to read the pictures. It does not
keep the password. It removes the keys when you open other records, select another backup or close the app.
"Export from" and "to" limit an export to these days. With "Only the selected chat", the export has only that chat.

On the page "Files", click a file or a check box to select it. Hold Shift to select all the entries up to that one.
Drop files on the list to copy them to the open folder. If the device already has a file, the app asks before it replaces
it. The app does not delete or rename the folders that iOS needs, such as `DCIM`.

On the page "Apps", drop files on an app to copy them to its documents. A red frame shows that the app does not share its
documents. The sizes of the apps appear some seconds after the list.

The page "Data" does not need a device. The app finds a new device automatically.

The app writes each export to a new file in `~/iPhone Exports`. Only your user can read the file.

**Warning:** the exported file is not encrypted, also when the backup is encrypted.

The button "Nerd stats" in the upper right corner shows technical information. The app keeps this choice.
The panel shows the type of the connection, the response time, the lost connections and the speed of the running work.
The app measures only while the panel is on. Over Wi-Fi, it shows no response time if the device can sleep,
because a second connection can stop running work.

While "Nerd stats" is on, the page "Overview" also shows technical lines. They tell you, for example, the power of the
battery, the type of the screen, the storage chip and the versions of the firmware.
The pages "Backup", "Photos", "Apps" and "Files" also show such lines. Examples are the exact sizes, the next start
of an automatic backup and the path of a photo.
The other pages show them too:

- "Data" shows the databases of the records, their size and the time to read them.
- "Manage" shows the UUID of each profile, and the end date and the fingerprint of the selected identity.
- "Blueprints" shows the size and the date of each file.
- "Tools" shows how many lines the log has, and how many come each second.
- "Move" shows the model, the iOS version and the date of the backup.
- "Update" shows the file name, the exact size and the SHA-256 of the download.

The app reads the battery again every 10 seconds. iOS measures it less often.
The maker of the screen comes from a code in its serial number. Apple does not publish these codes, so the maker is
only probable. The code does not tell you if the screen is an original part.

"All details…" opens a list of the values that the device, its backup and the app give. You can search the list.
The app hides private values, for example the serial number and the phone number. Click a value to see it.
"Copy all" does not copy the private values, unless you select "Also copy private values".
The app also hides each value that it does not know, because that value can be private.

Before an erase, a restore or an update of iOS, you must type the name of the device.
After you cancel a backup, make a new backup before you restore or export.
