; Inno Setup script for IMPLAnT (Windows x64). Built by packaging/build.py:
;   iscc /DAppVersion=1.2.3 /DAppVersionLabel=1.2.3-4-gabc /DSourceDir=dist\IMPLAnT
;        /DOutputDir=dist /DIconFile=build\IMPLAnT.ico /DLicenseFile=LICENSE implant.iss
; Installs for the current user by default (no administrator rights needed);
; the setup offers an all-users install to administrators.

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef AppVersionLabel
  #define AppVersionLabel AppVersion
#endif

[Setup]
AppId={{6C1C1F2E-3B0A-4C5B-9C2E-1F6D9A7E4B21}
AppName=IMPLAnT
AppVersion={#AppVersionLabel}
VersionInfoVersion={#AppVersion}
AppPublisher=Neurotechnology at ETH Zurich
AppPublisherURL=https://github.com/Neurotechnology-at-ETH-Zurich/IMPLAnT
DefaultDirName={autopf}\IMPLAnT
DefaultGroupName=IMPLAnT
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
LicenseFile={#LicenseFile}
SetupIconFile={#IconFile}
UninstallDisplayIcon={app}\IMPLAnT.exe
OutputDir={#OutputDir}
OutputBaseFilename=IMPLAnT-{#AppVersionLabel}-windows-x64-setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\IMPLAnT"; Filename: "{app}\IMPLAnT.exe"
Name: "{autodesktop}\IMPLAnT"; Filename: "{app}\IMPLAnT.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\IMPLAnT.exe"; Description: "{cm:LaunchProgram,IMPLAnT}"; Flags: nowait postinstall skipifsilent

; Settings, logs and downloaded atlases live in %LOCALAPPDATA%\IMPLAnT and the
; subject database in %USERPROFILE%\.implant: they are kept on uninstall.
