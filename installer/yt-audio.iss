; kompiluje installer\build.ps1 (Inno Setup 6)
#define AppVersion "1.3.0"
#define AppDate "2026-12-22"

[Setup]
AppId={{6C3B0E52-8C8E-4B7A-9C2E-3F1D5A7E9B41}
AppName=yt-audio
AppVersion={#AppVersion}
AppVerName=yt-audio {#AppVersion} ({#AppDate})
AppMutex=yt-audio-running
; instalacja tylko dla bieżącego użytkownika, bez administratora (i z prawem zapisu dla aktualizacji yt-dlp)
PrivilegesRequired=lowest
DefaultDirName={localappdata}\Programs\yt-audio
DisableDirPage=yes
DisableProgramGroupPage=yes
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=yt-audio-setup-{#AppVersion}-{#AppDate}
SetupIconFile=..\build\app\yt-audio.ico
UninstallDisplayIcon={app}\yt-audio.ico
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Languages]
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"

[Tasks]
Name: "autostart"; Description: "Uruchamiaj yt-audio po zalogowaniu do Windows"; Flags: unchecked

[Files]
Source: "..\build\app\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\yt-audio"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\tray.py"""; WorkingDir: "{app}"; IconFilename: "{app}\yt-audio.ico"
Name: "{userstartup}\yt-audio"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\tray.py"" --hidden"; WorkingDir: "{app}"; IconFilename: "{app}\yt-audio.ico"; Tasks: autostart

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\tray.py"""; WorkingDir: "{app}"; Description: "Uruchom yt-audio"; Flags: postinstall nowait skipifsilent

; stary Python z pakietami znika przed kopiowaniem, a data aktualizacji zeruje się,
; bo instalator może zawierać starszy yt-dlp niż ten pobrany później przez aplikację
[InstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\__pycache__"
Type: files; Name: "{localappdata}\yt-audio\update.json"

; aktualizacje yt-dlp dodają pliki, o których instalator nie wie;
; muzyka i dane w %LOCALAPPDATA%\yt-audio zostają
[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\__pycache__"
