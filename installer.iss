; For this user only, so no administrator rights are needed.
#ifndef Version
  #define Version "0.0.0"
#endif
[Setup]
AppId={{7C1B6E0A-52B5-4E0B-9F0E-3B0C6B6B1F71}
AppName=Region Changer for LG TVs
AppVersion={#Version}
AppVerName=Region Changer for LG TVs {#Version}
AppPublisher=Region Changer for LG TVs contributors
VersionInfoVersion={#Version}
DefaultDirName={localappdata}\Programs\Region Changer for LG TVs
DisableProgramGroupPage=yes
DisableDirPage=yes
PrivilegesRequired=lowest
LicenseFile=LICENSE
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\Region Changer for LG TVs.exe
OutputDir=dist
OutputBaseFilename=Region-Changer-for-LG-TVs-Setup
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ar"; MessagesFile: "compiler:Languages\Arabic.isl"

[Tasks]
Name: desktop; Description: "{cm:CreateDesktopIcon}"

[InstallDelete]
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "build\program\Region Changer for LG TVs\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Region Changer for LG TVs"; Filename: "{app}\Region Changer for LG TVs.exe"
Name: "{autodesktop}\Region Changer for LG TVs"; Filename: "{app}\Region Changer for LG TVs.exe"; Tasks: desktop

[Run]
Filename: "{app}\Region Changer for LG TVs.exe"; Description: "{cm:LaunchProgram,Region Changer for LG TVs}"; Flags: nowait postinstall skipifsilent
