; Inno Setup script for JPHON Launcher (Windows 10/11, 64-bit).
; Built by build_windows.bat:  ISCC.exe /DAppVersion=1.0.0 installer\JPHONLauncher.iss
;
; Installs per user (no administrator rights needed), so the launcher can update itself silently.
; The output name "JPHON-Launcher-Setup-<version>.exe" matches the launcher's self-update asset
; pattern in the catalog ("JPHON*Launcher*Setup*.exe").

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppName "JPHON Launcher"
#define AppPublisher "JPHON Software"
#define AppExe "JPHON Launcher.exe"
#define BuildDir "..\dist\JPHON Launcher"

[Setup]
AppId={{2B37AAF1-70F5-4E49-A580-7A826AF2A938}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppPublisher}
AppPublisherURL=https://github.com/jijialbor/JPHONLauncher
AppSupportURL=https://github.com/jijialbor/JPHONLauncher/issues
AppUpdatesURL=https://github.com/jijialbor/JPHONLauncher/releases
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName=JPHON
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
OutputDir=..\dist\installer
OutputBaseFilename=JPHON-Launcher-Setup-{#AppVersion}
SetupIconFile=..\assets\icons\jphon_launcher.ico
UninstallDisplayIcon={app}\{#AppExe}
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
RestartApplications=no
VersionInfoVersion={#AppVersion}
VersionInfoCompany={#AppPublisher}
VersionInfoDescription={#AppName} Setup

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "{#BuildDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\JPHON\{#AppName}"; Filename: "{app}\{#AppExe}"
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\{#AppExe}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#AppExe}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; User data (%LOCALAPPDATA%\JPHON\Launcher) is intentionally kept so a reinstall keeps settings and history.
Type: filesandordirs; Name: "{app}"
