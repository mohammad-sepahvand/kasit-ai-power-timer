#define AppName "Kasit AI Power Timer"
#define AppVersion "1.1.1"

[Setup]
AppId={{E10D1C72-7432-4199-B79C-AD7096678F3C}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=Kasit AI
DefaultDirName={localappdata}\Programs\KasitAIPowerTimer
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=release\1.1.1
OutputBaseFilename=PowerTimer-Setup-v1.1.1
SetupIconFile=app.ico
UninstallDisplayIcon={app}\PowerTimer.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableWelcomePage=no
CloseApplications=yes
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Additional shortcuts:"; Flags: unchecked

[Files]
Source: "release\1.1.1\PowerTimer.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\PowerTimer.exe"
Name: "{group}\Uninstall {#AppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\PowerTimer.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\PowerTimer.exe"; Description: "Launch {#AppName}"; Flags: nowait postinstall skipifsilent unchecked
