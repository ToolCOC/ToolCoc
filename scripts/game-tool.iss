#ifndef AppVersion
  #error Pass AppVersion from package.json when compiling the installer
#endif

[Setup]
AppId=GameTool.ArtifactAdventure
AppName=GameTool
AppVersion={#AppVersion}
DefaultDirName={localappdata}\Programs\GameTool
DefaultGroupName=GameTool
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=GameToolSetup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
UninstallDisplayIcon={app}\GameTool.exe
SetupIconFile=..\assets\logo.ico

[Files]
Source: "..\dist\GameTool.exe"; DestDir: "{app}"; Flags: ignoreversion

[Tasks]
Name: desktopicon; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Icons]
Name: "{autoprograms}\GameTool"; Filename: "{app}\GameTool.exe"
Name: "{autodesktop}\GameTool"; Filename: "{app}\GameTool.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\GameTool.exe"; Description: "Mở GameTool"; Flags: nowait postinstall skipifsilent
