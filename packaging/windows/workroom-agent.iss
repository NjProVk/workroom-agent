; Workroom Agent for Windows: a per-user installer (no administrator rights asked).
; Built by packaging/build_bundle.py, which passes the defines below:
;   ISCC /DAppVersion=0.4.0 /DSource=<built folder> /DOutDir=<dist> /DOutName=<file name> /DIcon=<icon.ico> workroom-agent.iss
; Chats, settings and keys live in the app's data folder, not here: updating or uninstalling keeps them.

#define AppName "Workroom Agent"

[Setup]
AppId={{6B1E5D2A-8F43-4C7E-9B0A-2D5C8E1F7A34}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher={#AppName}
AppPublisherURL=https://github.com/NjProVk/workroom-agent
AppSupportURL=https://github.com/NjProVk/workroom-agent/issues
AppUpdatesURL=https://github.com/NjProVk/workroom-agent/releases
DefaultDirName={localappdata}\Programs\{#AppName}
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
OutputDir={#OutDir}
OutputBaseFilename={#OutName}
SetupIconFile={#Icon}
UninstallDisplayIcon={app}\icon.ico
UninstallDisplayName={#AppName}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
; An open app is asked to close, so its files can be replaced.
CloseApplications=yes
RestartApplications=no
; Each install writes a fresh uninstall log: the previous version's files are removed before it
; ([InstallDelete]), and the logs of versions up to 0.7.0 asked to delete the whole install folder.
UninstallLogMode=overwrite
; A folder that holds other files is refused on the folder page ([Code] NextButtonClick); an empty
; one needs no question.
DirExistsWarning=no

[Languages]
Name: "en"; MessagesFile: "compiler:Default.isl"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "uk"; MessagesFile: "compiler:Languages\Ukrainian.isl"
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "es"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "fr"; MessagesFile: "compiler:Languages\French.isl"
Name: "pl"; MessagesFile: "compiler:Languages\Polish.isl"
Name: "pt"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[CustomMessages]
FolderHoldsOtherFiles=This folder already holds other files. Choose an empty or new folder for {#AppName}.

[InstallDelete]
; The previous version's files go first, so nothing of it lingers beside the new one: only in the
; folder this app was installed in before, never in a folder of someone else's files.
Type: filesandordirs; Name: "{app}\runtime"; Check: InstalledHereBefore
Type: filesandordirs; Name: "{app}\app"; Check: InstalledHereBefore

[Files]
Source: "{#Source}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\app\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; AppUserModelID: "WorkroomAgent"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\app\main.py"""; WorkingDir: "{app}"; IconFilename: "{app}\icon.ico"; AppUserModelID: "WorkroomAgent"; Tasks: desktopicon

[Registry]
; The name and logo Windows shows on the app's notifications (sim_gui/win_identity.py writes the
; same key when the app starts); removed with the app.
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\WorkroomAgent"; ValueType: string; ValueName: "DisplayName"; ValueData: "{#AppName}"; Flags: uninsdeletekey
Root: HKCU; Subkey: "Software\Classes\AppUserModelId\WorkroomAgent"; ValueType: string; ValueName: "IconUri"; ValueData: "{app}\icon.png"

[Run]
Filename: "{app}\runtime\python\pythonw.exe"; Parameters: """{app}\app\main.py"""; WorkingDir: "{app}"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; What Python wrote beside the app (its caches) is in the two folders the app owns; the data folder
; stays. Never the whole install folder: it could be one the user keeps other things in.
Type: filesandordirs; Name: "{app}\app"
Type: filesandordirs; Name: "{app}\runtime"
Type: dirifempty; Name: "{app}"

[Code]
const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6B1E5D2A-8F43-4C7E-9B0A-2D5C8E1F7A34}_is1';

// Where this app was installed before (its uninstaller's entry), or '' if it never was.
function PreviousAppFolder: String;
var
  Folder: String;
begin
  Result := '';
  if RegQueryStringValue(HKA, UninstallKey, 'Inno Setup: App Path', Folder) then
    Result := Folder;
end;

function IsPreviousAppFolder(const Folder: String): Boolean;
var
  Previous: String;
begin
  Previous := PreviousAppFolder;
  Result := (Previous <> '') and (CompareText(RemoveBackslashUnlessRoot(Previous), RemoveBackslashUnlessRoot(Folder)) = 0);
end;

function InstalledHereBefore: Boolean;
begin
  Result := IsPreviousAppFolder(ExpandConstant('{app}'));
end;

function FolderHoldsFiles(const Folder: String): Boolean;
var
  Found: TFindRec;
begin
  Result := False;
  if FindFirst(AddBackslash(Folder) + '*', Found) then
  begin
    try
      repeat
        if (Found.Name <> '.') and (Found.Name <> '..') then
          Result := True;
      until Result or not FindNext(Found);
    finally
      FindClose(Found);
    end;
  end;
end;

// The app's own folders are replaced on update and removed on uninstall, so it never goes into a
// folder that already holds other files (unless it is where this app was installed before).
function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if (CurPageID = wpSelectDir) and not IsPreviousAppFolder(WizardDirValue) and FolderHoldsFiles(WizardDirValue) then
  begin
    SuppressibleMsgBox(CustomMessage('FolderHoldsOtherFiles'), mbError, MB_OK, IDOK);
    Result := False;
  end;
end;
