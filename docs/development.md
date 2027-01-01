<!-- ABOUTME: How to test, package and change idevice-configurator. -->
<!-- ABOUTME: Written in Simplified Technical English. -->

# Development

Install [uv](https://docs.astral.sh/uv/), then run `uv sync --extra gui`. The project needs Python 3.14 or newer.

Run `make all` for the lint, type, test and secret checks. `make` shows all the targets. The secret check needs
[betterleaks](https://github.com/betterleaks/betterleaks). `tests/simulator.py` contains the simulated iPhone.
The simulator does not use TLS and cannot show how a real iOS version reacts.

The pipeline runs the tests on Linux and Windows. The tests of the schedule use a stand-in for systemd. They also pass
on Windows, but automatic backups do not work there.

## Generated files

Apple publishes the schema of the profiles. `make schema` converts it to `src/idevice_configurator/payload_schema.json`.
To get newer settings, change `SCHEMA_COMMIT` in the `Makefile` first.

`assets/logo.svg` is a copy of `src/idevice_configurator/gui/app-icon.svg` for the README. A test fails if they differ.

The icons come from [Lucide](https://lucide.dev). `make icons` downloads them again.
To add an icon, write its name in `ICONS` in the `Makefile` first. A test fails if no page uses an icon.

`make screenshots` makes the pictures in `docs/images` from the simulated iPhone. It needs a graphics card.

After each change on `main`, the pipeline generates `docs/reference`: pages for the Python package and a list of the files.
To change a page, change its source.

## Packages

To build and test the packages on your computer, run `make package` and `make package-test`. Both need `buildah`.
On Windows, `uv run --no-project scripts/package_windows.py` builds the installer and the MSI package. The test
`uv run pytest tests/packaging/windows_installer.py` installs and removes the app, so do not run it where you use the app.
It needs administrator rights. The script downloads [WiX](https://github.com/wixtoolset/wix), which has its own
[terms for the download](https://github.com/wixtoolset/wix/blob/main/OSMFEULA.txt).
