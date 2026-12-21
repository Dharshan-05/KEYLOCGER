; Optional Inno Setup 6 script for CI/CD environments with ISCC.exe
[Setup]
AppName=GDFO — Global Digital Forensics & Observation
AppVersion=0.3.1
AppPublisher=GDFO Forensics
DefaultDirName={autopf}\GDFO
DefaultGroupName=GDFO — Global Digital Forensics & Observation
OutputDir=.
OutputBaseFilename=GDFO_Setup
SetupIconFile=..\assets\gdfo.ico
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest

[Tasks]
Name: "desktopicon"; Description: "Create a &desktop shortcut"; GroupDescription: "Additional icons:"
Name: "startup"; Description: "Start GDFO automatically with Windows"; GroupDescription: "Windows Integration:"; Flags: unchecked

[Files]
Source: "..\dist\GDFO.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\GDFO — Global Digital Forensics & Observation"; Filename: "{app}\GDFO.exe"
Name: "{autodesktop}\GDFO — Global Digital Forensics & Observation"; Filename: "{app}\GDFO.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "GDFO"; ValueData: """{app}\GDFO.exe"" --minimized"; Flags: uninsdeletevalue; Tasks: startup

[Run]
Filename: "{app}\GDFO.exe"; Description: "Launch GDFO — Global Digital Forensics & Observation"; Flags: nowait postinstall skipifsilent
