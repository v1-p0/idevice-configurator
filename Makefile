# ABOUTME: Local developer tooling for idevice-configurator: lint, type check, tests and secret scan.
# ABOUTME: Pipelines run the tools directly, not make.
.DEFAULT_GOAL := help

.PHONY: help all install lint screenshots fmt-fix typecheck shaders schema icons test scan package package-test desktop-entry

help: ## Show the targets
	@awk 'BEGIN {FS = ":.*## "} /^[a-zA-Z0-9_ -]+:.*## / {printf "  %-22s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

all: install lint typecheck test scan ## Run install, lint, typecheck, test and scan

install: ## Install the locked dependencies
	uv sync --locked

lint: ## Check the code, its format and the QML
	uv run ruff check
	uv run ruff format --check
	uv run pyside6-qmllint --max-warnings 0 --import disable --missing-property disable --unqualified disable \
		src/idevice_configurator/gui/*.qml

fmt-fix: ## Correct the code and its format
	uv run ruff check --fix
	uv run ruff format

typecheck: ## Check the types for Linux and Windows
	uv run pyright
	uv run pyright --pythonplatform Windows

# Qt loads only compiled shaders, so commit the .qsb files and the checksums together with their sources.
# The compiler runs in a container, because pyside6-essentials does not include it.
shaders: ## Compile the shaders
	podman run --rm -v ./src/idevice_configurator/gui:/gui -w /gui docker.io/library/debian@sha256:110eb7328fd5fe79e6ffe98b9049db1d444f645f6978f5b3575aefdf998d4dea sh -ec '\
		apt-get update -qq; apt-get install -y -qq --no-install-recommends qt6-shader-baker >/dev/null 2>&1; \
		for shader in *.frag; do /usr/lib/qt6/bin/qsb --glsl "100 es,120,150" --hlsl 50 --msl 12 -o "$$shader.qsb" "$$shader"; done; \
		sha256sum *.frag > shaders.sha256'

# The profile editor reads Apple's schema as JSON. To update it, change the commit and run this again.
# It runs in a container, because the project has no YAML library.
SCHEMA_COMMIT := 4247d8083a5d86f9e10df303ba5f60d7e5f48f3c
schema: ## Update the schema of the profiles
	podman run --rm -v ./scripts:/scripts:ro -v ./src/idevice_configurator:/out docker.io/library/debian@sha256:110eb7328fd5fe79e6ffe98b9049db1d444f645f6978f5b3575aefdf998d4dea sh -ec '\
		apt-get update -qq; apt-get install -y -qq --no-install-recommends ca-certificates curl python3-yaml >/dev/null 2>&1; \
		mkdir /schema; cd /schema; \
		curl -sSfL https://codeload.github.com/apple/device-management/tar.gz/$(SCHEMA_COMMIT) | tar xz --strip-components=1; \
		python3 -I /scripts/build_payload_schema.py mdm/profiles /out/payload_schema.json $(SCHEMA_COMMIT); \
		cp LICENSE.txt /out/payload_schema.LICENSE.txt'

# The icons come from Lucide (https://lucide.dev, ISC license). To add one, write its name here and run this again.
LUCIDE_COMMIT := 92e9f3192b35c5ef10375626234e68bf29afde52
ICONS := aperture archive arrow-right-left bookmark bug calendar check chevron-down chevron-left chevron-right circle-arrow-up clock contact copy \
	cpu database download eraser eye file file-archive file-music file-pen-line file-text film folder folder-open folder-plus \
	folders hard-drive image info key layers layout-grid list-todo lock lock-open message-circle \
	message-square-text mic pencil phone play plus power refresh-cw rotate-ccw-clock rotate-cw scroll-text search settings \
	shield-check shopping-bag smartphone square sticky-note trash triangle-exclamation-point upload voicemail wallet wifi wrench x zap
icons: ## Download the icons
	mkdir -p src/idevice_configurator/gui/icons
	set -e; for icon in $(ICONS); do \
		curl -sSfL -o src/idevice_configurator/gui/icons/$$icon.svg \
			https://raw.githubusercontent.com/lucide-icons/lucide/$(LUCIDE_COMMIT)/icons/$$icon.svg; done
	curl -sSfL -o src/idevice_configurator/gui/icons/LICENSE.txt \
		https://raw.githubusercontent.com/lucide-icons/lucide/$(LUCIDE_COMMIT)/LICENSE

# The pictures in the README, from the simulated iPhone.
screenshots: ## Make the pictures of the README
	uv run scripts/screenshots.py

test: ## Run the tests
	uv run pytest

# The packages install these two files for all users. This does it for one user, and starts the app from the source code.
CHECKOUT ?= $(CURDIR)
DATA_HOME = $(or $(XDG_DATA_HOME),$(HOME)/.local/share)
desktop-entry: ## Add the app of this checkout to the menu
	install -D -m 644 src/idevice_configurator/gui/app-icon.svg \
		"$(DATA_HOME)/icons/hicolor/scalable/apps/idevice-configurator.svg"
	mkdir -p "$(DATA_HOME)/applications"
	sed 's|^Exec=.*|Exec="$(CHECKOUT)/.venv/bin/idevice-configurator-gui"|' packaging/prefix/idevice-configurator.desktop \
		> "$(DATA_HOME)/applications/idevice-configurator.desktop"

# Scans the files, not the history, so it also works before the first commit.
scan: ## Scan the files for secrets (needs betterleaks)
	betterleaks auto --redact src tests docs README.md CHANGELOG.md CONTRIBUTING.md SECURITY.md pyproject.toml

# Both need buildah. The packages for this architecture go to dist/.
package: ## Build the packages in dist/ (needs buildah)
	scripts/package.sh

package-test: ## Install the packages in containers (needs bats and buildah)
	bats tests/packaging
