[Setup]
AppName=KEYLOCGER (GDFO)
AppVersion=0.2.0
AppPublisher=BLACKVERSE
DefaultDirName={localappdata}\Programs\GDFO
PrivilegesRequired=lowest
DefaultGroupName=GDFO
OutputDir=Output
OutputBaseFilename=KEYLOCGER-Setup
SetupIconFile=assets\gdfo.ico
Compression=lzma
SolidCompression=yes
ArchitecturesInstallIn64BitMode=x64compatible

[Files]
Source: "dist\GDFO.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\GDFO"; Filename: "{app}\GDFO.exe"; IconFilename: "{app}\GDFO.exe"
Name: "{autodesktop}\GDFO"; Filename: "{app}\GDFO.exe"; IconFilename: "{app}\GDFO.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional icons:"

[Run]
Filename: "{app}\GDFO.exe"; Description: "Launch GDFO"; Flags: nowait postinstall skipifsilent