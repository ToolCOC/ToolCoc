[Setup]
AppId=GameTool.ArtifactAdventure
AppName=GameTool
AppVersion=2.0.0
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

[Files]
Source: "..\dist\GameTool.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\GameTool"; Filename: "{app}\GameTool.exe"

[Run]
Filename: "{app}\GameTool.exe"; Description: "Mở GameTool"; Flags: nowait postinstall skipifsilent
