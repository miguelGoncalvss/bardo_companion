; Bardo — Windows installer (Inno Setup 6).
; Built by:  python packaging/build.py --installer   (needs ISCC.exe on PATH or the default
; Inno Setup folder; install it with:  winget install JRSoftware.InnoSetup)
; Installs per user (no admin), adds Start menu and optional desktop/autostart shortcuts.

#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6D2B1C9E-5B7A-4E0B-9C4B-BA4D0B5A11C1}
AppName=Bardo
AppVersion={#AppVersion}
AppPublisher=Bardo
AppPublisherURL=https://github.com/miguelGoncalvss/bardo_companion
DefaultDirName={localappdata}\Programs\Bardo
DefaultGroupName=Bardo
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=Bardo-{#AppVersion}-setup
SetupIconFile=bardo.ico
UninstallDisplayIcon={app}\Bardo.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
Name: "autostart"; Description: "Abrir o Bardo quando o Windows iniciar"; GroupDescription: "Opções:"; Flags: unchecked

[Files]
Source: "..\dist\Bardo\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\Bardo"; Filename: "{app}\Bardo.exe"
Name: "{autodesktop}\Bardo"; Filename: "{app}\Bardo.exe"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "Bardo"; ValueData: """{app}\Bardo.exe"""; Tasks: autostart; Flags: uninsdeletevalue

[Run]
Filename: "{app}\Bardo.exe"; Description: "{cm:LaunchProgram,Bardo}"; Flags: nowait postinstall skipifsilent

; Your data (settings, memories, database) lives outside {app} and is kept on uninstall.
