; One file to open: puts him in the player's own folder, without an administrator, and opens his window. One click: Install.
; iscc /DVersion=1.6.0 /DFrom=FOLDER /DTo=OUT packaging\program\installer.iss
[Setup]
AppId={{6E0B9C55-2C0D-4B0E-9C7E-4D1B2A7F31C8}
AppName=Deadlock Brokerman
AppVersion={#Version}
AppPublisher=Hicks Industries
AppPublisherURL=https://hicksindustries1-source.github.io/deadlock-brokerman/
AppSupportURL=https://discord.gg/caRtw6j7mM
DefaultDirName={localappdata}\Programs\Deadlock Brokerman
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableWelcomePage=yes
DisableDirPage=yes
DisableProgramGroupPage=yes
DisableReadyMemo=yes
DisableFinishedPage=yes
CloseApplications=no
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
SetupIconFile={#From}\app\assets\logo\brokerman.ico
UninstallDisplayIcon={app}\Deadlock Brokerman.exe
OutputDir={#To}
OutputBaseFilename=Deadlock-Brokerman-Setup

[Messages]
WizardReady=He is at your door
ReadyLabel1=Press Install, and he opens by himself in about a minute.
ReadyLabel2a=He goes into your own user folder and puts an icon on your desktop. No administrator needed.
ReadyLabel2b=He goes into your own user folder and puts an icon on your desktop. No administrator needed.
WizardInstalling=Opening the shop
InstallingLabel=One minute. He opens by himself when he is ready.

[InstallDelete]
; His old Python goes, so nothing of an older version stays behind. What he remembers is in app and stays.
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app\__pycache__"

[Files]
Source: "{#From}\*"; DestDir: "{app}"; Excludes: "\If the program does not open.bat"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{autoprograms}\Deadlock Brokerman"; Filename: "{app}\Deadlock Brokerman.exe"; AppUserModelID: "DeadlockBrokerman.Overlay"
Name: "{autodesktop}\Deadlock Brokerman"; Filename: "{app}\Deadlock Brokerman.exe"; AppUserModelID: "DeadlockBrokerman.Overlay"

[Run]
; Somebody who had him from the zip keeps what he remembers, his pictures and his language model. Copied, never moved,
; and only files that are not here yet, so nothing of this version is replaced by an older one.
Filename: "{sys}\robocopy.exe"; Parameters: """{code:Older}"" ""{app}\app"" broker_*.json match_history.jsonl steam_profile.json *_cache.json /XC /XN /XO /R:1 /W:1"; Check: HasOlder; StatusMsg: "Bringing over what he remembers"; Flags: runhidden
Filename: "{sys}\robocopy.exe"; Parameters: """{code:Older}\assets\heroes"" ""{app}\app\assets\heroes"" /E /XC /XN /XO /R:1 /W:1"; Check: HasOlder; StatusMsg: "Bringing over his pictures"; Flags: runhidden
Filename: "{sys}\robocopy.exe"; Parameters: """{code:Older}\assets\items"" ""{app}\app\assets\items"" /E /XC /XN /XO /R:1 /W:1"; Check: HasOlder; StatusMsg: "Bringing over his pictures"; Flags: runhidden
Filename: "{sys}\robocopy.exe"; Parameters: """{code:Older}\model"" ""{app}\app\model"" /E /XC /XN /XO /R:1 /W:1"; Check: HasOlder; StatusMsg: "Bringing over his own words"; Flags: runhidden
Filename: "{app}\Deadlock Brokerman.exe"; Flags: nowait

[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app"

[Code]
var
  OlderApp: String;

function Older(Param: String): String;
begin
  Result := OlderApp;
end;

function HasOlder(): Boolean;
begin
  Result := OlderApp <> '';
end;

{ The desktop icon of the zip says where that copy is. Read before this installer puts its own icon in its place. }
procedure FindOlder();
var
  Shell, Link: Variant;
  Words, Target: String;
  Start, Stop: Integer;
begin
  OlderApp := '';
  if DirExists(ExpandConstant('{app}\app')) or not FileExists(ExpandConstant('{autodesktop}\Deadlock Brokerman.lnk')) then
    exit;
  try
    Shell := CreateOleObject('WScript.Shell');
    Link := Shell.CreateShortcut(ExpandConstant('{autodesktop}\Deadlock Brokerman.lnk'));
    Target := Link.TargetPath;
    Words := Link.Arguments;
    Stop := Pos('\launcher.py', Words);
    if Stop > 0 then begin
      Words := Copy(Words, 1, Stop - 1);
      Start := Pos(':\', Words) - 1;
      if Start > 0 then
        OlderApp := Copy(Words, Start, Length(Words));
    end else
      OlderApp := ExtractFilePath(Target) + 'app';
    if not FileExists(OlderApp + '\launcher.py') then
      OlderApp := '';
  except
    OlderApp := '';
  end;
end;

procedure CloseHim();
var
  Code: Integer;
begin
  if FileExists(ExpandConstant('{app}\Deadlock Brokerman.exe')) then
    Exec(ExpandConstant('{app}\Deadlock Brokerman.exe'), '--close', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

{ The older copy is asked to close, so he saves first. His button on the taskbar carries this name. }
procedure CloseOlder();
var
  Button: HWND;
  Turn: Integer;
begin
  Button := FindWindowByWindowName('Deadlock Brokerman');
  if Button = 0 then
    exit;
  PostMessage(Button, 16, 0, 0);
  for Turn := 1 to 30 do
    if FindWindowByWindowName('Deadlock Brokerman') <> 0 then
      Sleep(100);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  FindOlder();
  CloseHim();
  if HasOlder() then
    CloseOlder();
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then
    CloseHim();
end;
