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
Filename: "{app}\Deadlock Brokerman.exe"; Flags: nowait

[UninstallDelete]
Type: filesandordirs; Name: "{app}\python"
Type: filesandordirs; Name: "{app}\app"

[Code]
procedure CloseHim();
var
  Code: Integer;
begin
  if FileExists(ExpandConstant('{app}\Deadlock Brokerman.exe')) then
    Exec(ExpandConstant('{app}\Deadlock Brokerman.exe'), '--close', '', SW_HIDE, ewWaitUntilTerminated, Code);
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  CloseHim();
  Result := '';
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
begin
  if Step = usUninstall then
    CloseHim();
end;
