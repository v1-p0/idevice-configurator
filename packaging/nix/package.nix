# ABOUTME: Nix package of idevice-configurator: a virtual environment with the wheels that uv.lock pins.
# ABOUTME: nixpkgs has a much older pymobiledevice3, so the package does not use the one of nixpkgs.

{
  lib,
  stdenv,
  fetchurl,
  autoPatchelfHook,
  python314,
  uv,
  dbus,
  fontconfig,
  freetype,
  glib,
  krb5,
  libGL,
  libdrm,
  libgbm,
  libice,
  libsm,
  libx11,
  libxcb,
  libxcb-cursor,
  libxcb-image,
  libxcb-keysyms,
  libxcb-render-util,
  libxcb-wm,
  libxkbcommon,
  wayland,
  zlib,
  zstd,
}:
let
  root = ../..;
  project = (lib.importTOML (root + "/pyproject.toml")).project;
  locked = lib.listToAttrs (
    map (package: lib.nameValuePair package.name package) (lib.importTOML (root + "/uv.lock")).package
  );

  # The app with its extra `gui`, and everything below it. This ignores the
  # markers, so it can have more packages than uv installs, never fewer.
  dependencies =
    let
      # One entry for the package itself, and one for each extra that the dependency asks for.
      entries =
        dependency:
        map (extra: {
          key = "${dependency.name}[${extra}]";
          inherit (dependency) name;
          inherit extra;
        }) ([ "" ] ++ dependency.extra or [ ]);
      below =
        { name, extra, ... }:
        if extra == "" then
          locked.${name}.dependencies or [ ]
        else
          locked.${name}.optional-dependencies.${extra} or [ ];
      closure = lib.genericClosure {
        startSet = entries {
          inherit (project) name;
          extra = [ "gui" ];
        };
        operator = item: lib.concatMap entries (below item);
      };
    in
    map (item: locked.${item.name}) (lib.filter (item: item.extra == "") closure);

  # uv selects the best of these for its Python. A source archive is no option, because every
  # dependency has a wheel for Linux.
  isUsable =
    wheel:
    let
      name = baseNameOf wheel.url;
    in
    lib.hasSuffix "-none-any.whl" name
    || (
      builtins.match ".*-(cp314-cp314|cp3[0-9]-abi3|cp31[0-4]-abi3|py3-none)-.*" name != null
      && builtins.match ".*manylinux[^-]*_${stdenv.hostPlatform.parsed.cpu.name}\\.whl" name != null
    );
  wheels = map (
    wheel:
    fetchurl {
      inherit (wheel) url hash;
    }
  ) (lib.concatMap (package: lib.filter isUsable (package.wheels or [ ])) dependencies);

  # The build backend comes from nixpkgs, because uv.lock does not have it.
  builder = python314.withPackages (packages: [ packages.hatchling ]);
in
stdenv.mkDerivation {
  pname = project.name;
  inherit (project) version;

  src = lib.fileset.toSource {
    inherit root;
    fileset = lib.fileset.unions [
      (root + "/LICENSE")
      (root + "/README.md")
      (root + "/packaging/prefix")
      (root + "/pyproject.toml")
      (root + "/src")
    ];
  };

  nativeBuildInputs = [
    autoPatchelfHook
    uv
  ];
  # What the wheels load from the system, mostly Qt.
  buildInputs = [
    dbus
    fontconfig
    freetype
    glib
    krb5
    libGL
    libdrm
    libgbm
    libice
    libsm
    libx11
    libxcb
    libxcb-cursor
    libxcb-image
    libxcb-keysyms
    libxcb-render-util
    libxcb-wm
    libxkbcommon
    stdenv.cc.cc.lib
    wayland
    zlib
    zstd
  ];
  # Qt opens these by name when it starts.
  runtimeDependencies = [
    fontconfig
    libGL
    wayland
  ];

  # PySide6-Essentials has some QML modules that need libraries of PySide6-Addons. The app does not
  # load them. A library of the system that is missing still stops the build.
  autoPatchelfIgnoreMissingDeps = [ "libQt6*" ];

  buildPhase = ''
    runHook preBuild
    mkdir wheels
    ${lib.concatMapStringsSep "\n" (wheel: "ln -s ${wheel} wheels/${wheel.name}") wheels}
    ${builder}/bin/python3 -m hatchling build --target wheel --directory wheels
    runHook postBuild
  '';

  # A virtual environment, because the app starts its workers with `python -I`, which ignores PYTHONPATH.
  installPhase = ''
    runHook preInstall
    environment="$out/libexec/idevice-configurator"
    ${python314}/bin/python3 -m venv --without-pip "$environment"
    UV_CACHE_DIR="$TMPDIR/uv" uv pip install --python "$environment/bin/python3" --offline --no-index \
      --find-links wheels --link-mode copy --compile-bytecode "${project.name}[gui]==${project.version}"

    # Developer tools and database drivers of Qt, which need more libraries.
    qt="$environment/${python314.sitePackages}/PySide6"
    rm -rf "''${qt:?}"/{assistant,designer,linguist,lrelease,lupdate,qmlformat,qmllint,qmlls,balsam,balsamui,svgtoqml}
    rm -rf "''${qt:?}"/{scripts,Qt/libexec,Qt/plugins/{designer,sqldrivers,printsupport,egldeviceintegrations}}
    rm -f "''${qt:?}"/Qt/plugins/platforms/libq{eglfs,linuxfb,vkkhrdisplay,vnc}.so
    rm -f "''${qt:?}"/Qt/plugins/platformthemes/libqgtk3.so

    mkdir -p "$out/bin"
    ln -s "$environment"/bin/idevice-configurator{,-gui} "$out/bin/"
    install -D -m 644 packaging/prefix/idevice-configurator.desktop -t "$out/share/applications"
    install -D -m 644 src/idevice_configurator/gui/app-icon.svg \
      "$out/share/icons/hicolor/scalable/apps/idevice-configurator.svg"
    runHook postInstall
  '';

  # The wheels are stripped, and strip can damage their libraries.
  dontStrip = true;

  meta = {
    inherit (project) description;
    homepage = "https://github.com/v1-p0/idevice-configurator";
    license = lib.licenses.gpl3Plus;
    mainProgram = "idevice-configurator";
    platforms = [
      "x86_64-linux"
      "aarch64-linux"
    ];
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
  };
}
