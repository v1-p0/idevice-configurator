; ABOUTME: Inno Setup recipe of the Windows installer. It installs the app for one user, without administrator rights.
; ABOUTME: scripts/package_windows.py fills the folder Source and passes Source, Output and Version to the compiler.

[Setup]
; Windows finds the installed app by this ID, so it must never change.
AppId={{5E0B8B3A-6C0C-4E9B-9C2E-3B7A6E1D4F52}
AppName=iDevice Configurator
AppVersion={#Version}
AppVerName=iDevice Configurator {#Version}
AppPublisher=v1-p0
AppPublisherURL=https://github.com/v1-p0/idevice-configurator
VersionInfoVersion={#Version}
LicenseFile={#Source}\LICENSE.txt
SetupIconFile={#Source}\idevice-configurator.ico
UninstallDisplayIcon={app}\idevice-configurator.ico
OutputDir={#Output}
OutputBaseFilename=idevice-configurator-{#Version}-windows-x86_64-setup
PrivilegesRequired=lowest
DefaultDirName={userpf}\idevice-configurator
; An installation first deletes the old files, so the user must not choose a folder with other files.
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.17763
ChangesEnvironment=yes
WizardStyle=modern
Compression=lzma2/normal
SolidCompression=yes
LZMANumBlockThreads=4

[InstallDelete]
; Python would still load the modules that a new version no longer has.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\bin"
; The app had the name iPhone Supervisor before.
Type: files; Name: "{app}\iphone-supervisor.ico"
Type: files; Name: "{userprograms}\iPhone Supervisor.lnk"

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
; The name must be TASKBAR_NAME in windows_app.py. With it, a pinned app and its window share one button.
Name: "{userprograms}\iDevice Configurator"; Filename: "{app}\bin\idevice-configurator-gui.exe"; IconFilename: "{app}\idevice-configurator.ico"; AppUserModelID: "v1p0.idevice-configurator"

[Run]
Filename: "{app}\bin\idevice-configurator-gui.exe"; Description: "Open iDevice Configurator"; Flags: nowait postinstall skipifsilent

[Messages]
FinishedLabel=Setup installed [name]. Before you connect a device, install the app Apple Devices from the Microsoft Store, open it and accept its license.

[Code]
const
  Environment = 'Environment';
  { The UpgradeCode in idevice-configurator.wxs. }
  PackageForAllUsers = '{E3BD8510-A832-4587-B455-71E8E2084691}';

{ Both packages together would give two copies of the app and of its commands. }
function InitializeSetup(): Boolean;
begin
  Result := not IsMsiProductInstalled(PackageForAllUsers, 0);
  if not Result then
    SuppressibleMsgBox('iDevice Configurator is already installed for all users of this computer.', mbError, MB_OK, IDOK);
end;

function UserPath(): String;
begin
  if not RegQueryStringValue(HKEY_CURRENT_USER, Environment, 'Path', Result) then
    Result := '';
end;

{ The path without the folder of the commands. The semicolons at both ends make each entry look the same. }
function PathWithoutCommands(): String;
var
  Position: Integer;
  Entry: String;
begin
  Result := ';' + UserPath() + ';';
  Entry := ';' + ExpandConstant('{app}\bin') + ';';
  Position := Pos(Lowercase(Entry), Lowercase(Result));
  while Position > 0 do
  begin
    Delete(Result, Position, Length(Entry) - 1);
    Position := Pos(Lowercase(Entry), Lowercase(Result));
  end;
  Result := Copy(Result, 2, Length(Result) - 2);
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Path: String;
begin
  if CurStep = ssPostInstall then
  begin
    Path := PathWithoutCommands();
    if (Path <> '') and (Path[Length(Path)] <> ';') then
      Path := Path + ';';
    RegWriteExpandStringValue(HKEY_CURRENT_USER, Environment, 'Path', Path + ExpandConstant('{app}\bin'));
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Path: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    Path := PathWithoutCommands();
    if Path = '' then
      RegDeleteValue(HKEY_CURRENT_USER, Environment, 'Path')
    else if Path <> UserPath() then
      RegWriteExpandStringValue(HKEY_CURRENT_USER, Environment, 'Path', Path);
  end;
end;
