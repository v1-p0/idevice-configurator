<!-- ABOUTME: How to report a bug and how to send a change to idevice-configurator. -->
<!-- ABOUTME: Written in Simplified Technical English. -->

# Contribute

## Report a bug

Use the form for bug reports. Remove private data first: UDIDs, serial numbers, phone numbers, names and file paths.
Never attach a backup, an identity, a token or a profile that contains a password.

## Send a change

1. For a large change, open an issue first.
2. Write a test that fails without your change. [Development](docs/development.md) tells you how to run the tests.
3. Give each function of the desktop app a command too. A test compares both.
4. Run `make lint typecheck test`.
5. Open the pull request. Tell us if you tested the change on a real device, and with which version of iOS.

The maintainers work in a different repository and copy it to this one. They do not merge your pull request with the button.
They copy your change, name you in the commit message, and then close the pull request.

Your change gets the license GPL-3.0-or-later.
