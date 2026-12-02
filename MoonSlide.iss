#define AppName "MoonSlide Monitor"
#define AppVersion "1.0.3"
#define InstalledIcon "{app}\_internal\assets\Moonslidemonitor.ico"
#define TaskbarAppId "MoonSlide.Monitor.Desktop"
#ifndef InstallId
#define InstallId "MoonSlide.Monitor"
#endif

[Setup]
AppId={#InstallId}
AppName={#AppName}
AppVersion={#AppVersion}
VersionInfoVersion={#AppVersion}.0
DefaultDirName={localappdata}\Programs\MoonSlide
UsePreviousAppDir=yes
UsePreviousTasks=yes
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
MinVersion=10.0.17763
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
SetupIconFile=assets\Moonslidemonitor.ico
UninstallDisplayIcon={#InstalledIcon}
OutputDir=dist\installer
OutputBaseFilename=MoonSlide_Setup
WizardStyle=modern dark includetitlebar
CloseApplications=yes
RestartApplications=no

[Files]
Source: "dist\MoonSlide\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "dist\MoonSlide\MoonSlide.exe"; DestDir: "{app}"; DestName: "Uninstall.exe"; Flags: ignoreversion
Source: ".build\tools\PawnIO_setup.exe"; Flags: dontcopy
Source: ".build\tools\NDP48-x86-x64-AllOS-ENU.exe"; Flags: dontcopy
Source: ".build\tools\bundle-files.txt"; DestDir: "{app}"; Flags: ignoreversion

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"
Name: "startmenu"; Description: "Create a Start menu shortcut"
Name: "autorun"; Description: "Start MoonSlide with Windows"; Flags: unchecked
Name: "pawnio"; Description: "Install or update the signed PawnIO driver for hardware sensors"; Flags: unchecked; Check: PawnIONeeded

[Icons]
Name: "{group}\{#AppName}"; Filename: "{app}\MoonSlide.exe"; WorkingDir: "{app}"; IconFilename: "{#InstalledIcon}"; AppUserModelID: "{#TaskbarAppId}"; Tasks: startmenu
Name: "{userdesktop}\{#AppName}"; Filename: "{app}\MoonSlide.exe"; WorkingDir: "{app}"; IconFilename: "{#InstalledIcon}"; AppUserModelID: "{#TaskbarAppId}"; Tasks: desktopicon

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "MoonSlide"; ValueData: """{app}\MoonSlide.exe"""; Flags: uninsdeletevalue; Tasks: autorun

[Code]
var
  ComponentNotes: String;
  OldFiles: TArrayOfString;

function GetFileAttributes(Name: String): Cardinal;
  external 'GetFileAttributesW@kernel32.dll stdcall';

function Net48Ready: Boolean;
var
  Release: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM32, 'SOFTWARE\Microsoft\NET Framework Setup\NDP\v4\Full', 'Release', Release) and (Release >= 528040);
end;

function PawnIOVersion(var MajorMinor: Cardinal): Boolean;
var
  Driver, Prefix: String;
  Rest: Cardinal;
begin
  Result := RegQueryStringValue(HKLM, 'SYSTEM\CurrentControlSet\Services\PawnIO', 'ImagePath', Driver);
  if not Result then Exit;
  Prefix := '\SystemRoot\';
  if CompareText(Copy(Driver, 1, Length(Prefix)), Prefix) = 0 then
    Driver := AddBackslash(ExpandConstant('{win}')) + Copy(Driver, Length(Prefix) + 1, MaxInt);
  Result := GetVersionNumbers(Driver, MajorMinor, Rest);
end;

function PawnIONeeded: Boolean;
var
  Version: Cardinal;
begin
  Result := not RegKeyExists(HKLM, 'SYSTEM\CurrentControlSet\Services\PawnIO');
  if (not Result) and PawnIOVersion(Version) then
    Result := Version < $00020002;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Code: Integer;
begin
  Result := '';
  LoadStringsFromFile(ExpandConstant('{app}\bundle-files.txt'), OldFiles);
  if Net48Ready then begin
    ComponentNotes := '.NET Framework 4.8 or newer is already installed.' + #13#10;
    Exit;
  end;
  if WizardSilent then begin
    Result := '.NET Framework 4.8 is missing. Run Setup interactively to approve its installation.';
    Exit;
  end;
  if MsgBox('MoonSlide needs .NET Framework 4.8 for hardware monitoring. Install the bundled Microsoft offline package?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) <> IDYES then begin
    Result := '.NET Framework installation was declined.';
    Exit;
  end;
  ExtractTemporaryFile('NDP48-x86-x64-AllOS-ENU.exe');
  if not ShellExec('runas', ExpandConstant('{tmp}\NDP48-x86-x64-AllOS-ENU.exe'), '/passive /norestart', '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code) then begin
    Result := Format('Could not launch the .NET Framework installer (Windows error %d).', [Code]);
    Exit;
  end;
  if (Code = 3010) or (Code = 1641) then begin
    NeedsRestart := True;
    Result := 'Restart Windows to complete .NET Framework installation, then run Setup again.';
    RegWriteStringValue(HKCU, 'Software\MoonSlide\Components', 'NetFramework', 'Installed by MoonSlide; reboot required');
  end else if (Code <> 0) or (not Net48Ready) then
    Result := Format('.NET Framework installation failed or could not be verified (exit %d).', [Code])
  else begin
    ComponentNotes := '.NET Framework 4.8 installed by MoonSlide.' + #13#10;
    RegWriteStringValue(HKCU, 'Software\MoonSlide\Components', 'NetFramework', 'Installed by MoonSlide');
  end;
end;

procedure FinishPawnIO;
var
  Code: Integer;
  Existing: Boolean;
  Version: Cardinal;
  Status: String;
begin
  Existing := RegKeyExists(HKLM, 'SYSTEM\CurrentControlSet\Services\PawnIO');
  if not PawnIONeeded then begin
    if PawnIOVersion(Version) then
      Status := 'PawnIO: a compatible driver is already installed.'
    else
      Status := 'PawnIO: a driver is registered; its version could not be verified. Setup left it in place.';
  end else if WizardSilent or not WizardIsTaskSelected('pawnio') then
    Status := 'PawnIO: eligible driver installation skipped. Some sensors can be unavailable.'
  else begin
    ExtractTemporaryFile('PawnIO_setup.exe');
    if not ShellExec('runas', ExpandConstant('{tmp}\PawnIO_setup.exe'), '', '', SW_SHOWNORMAL, ewWaitUntilTerminated, Code) then
      Status := Format('PawnIO: installer could not start or elevation was declined (Windows error %d).', [Code])
    else if (Code <> 0) or PawnIONeeded then
      Status := Format('PawnIO: installer returned %d and the installation did not complete successfully.', [Code])
    else begin
      Status := 'PawnIO: the official driver was installed or updated.';
      if not Existing then
        RegWriteDWordValue(HKCU, 'Software\MoonSlide\Components', 'PawnIOInstalledByMoonSlide', 1)
      else
        RegWriteDWordValue(HKCU, 'Software\MoonSlide\Components', 'PawnIOUpdatedByMoonSlide', 1);
    end;
  end;
  Log(Status);
  ComponentNotes := ComponentNotes + Status + #13#10;
end;

function SafeManagedFile(RelativeName: String): Boolean;
var
  Item, Parent: String;
  Attributes: Cardinal;
begin
  Result := False;
  if (Pos('_internal\', RelativeName) <> 1) or (Pos('..', RelativeName) <> 0) or
     (Pos(':', RelativeName) <> 0) or (Pos('/', RelativeName) <> 0) then Exit;
  Item := AddBackslash(ExpandConstant('{app}')) + RelativeName;
  while Item <> '' do begin
    Attributes := GetFileAttributes(Item);
    if (Attributes = $FFFFFFFF) or ((Attributes and $400) <> 0) then Exit;
    Parent := ExtractFileDir(Item);
    if Parent = Item then Break;
    Item := Parent;
  end;
  Result := True;
end;

procedure RemoveObsoleteFiles;
var
  NewFiles: TArrayOfString;
  I, J: Integer;
  Retained: Boolean;
  Candidate: String;
begin
  if not LoadStringsFromFile(ExpandConstant('{app}\bundle-files.txt'), NewFiles) then Exit;
  for I := 0 to GetArrayLength(OldFiles) - 1 do begin
    Candidate := OldFiles[I];
    Retained := False;
    for J := 0 to GetArrayLength(NewFiles) - 1 do
      if CompareText(Candidate, NewFiles[J]) = 0 then begin Retained := True; Break; end;
    if not Retained and SafeManagedFile(Candidate) then begin
      if DeleteFile(AddBackslash(ExpandConstant('{app}')) + Candidate) then
        Log('Removed obsolete MoonSlide file: ' + Candidate);
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Lines: TArrayOfString;
  Report, TempReport: String;
  ExitCode, I: Integer;
begin
  if CurStep <> ssPostInstall then Exit;
  RemoveObsoleteFiles;
  FinishPawnIO;
  TempReport := ExpandConstant('{tmp}\moonslide-components.txt');
  Report := ExpandConstant('{localappdata}\MoonSlide\logs\install-components.log');
  if Exec(ExpandConstant('{app}\MoonSlide.exe'), '--install-check "' + TempReport + '"', '', SW_HIDE, ewWaitUntilTerminated, ExitCode) and
     (ExitCode = 0) and LoadStringsFromFile(TempReport, Lines) then begin
    for I := 0 to GetArrayLength(Lines) - 1 do
      ComponentNotes := ComponentNotes + Lines[I] + #13#10;
  end else
    ComponentNotes := ComponentNotes + Format('Component check could not complete (code %d).', [ExitCode]) + #13#10;
  ForceDirectories(ExtractFileDir(Report));
  SaveStringToFile(Report, UTF8Encode(ComponentNotes), False);
  Log(ComponentNotes);
  if not WizardSilent then MsgBox(ComponentNotes, mbInformation, MB_OK);
end;

procedure CurUninstallStepChanged(Step: TUninstallStep);
var
  Code: Integer;
  OwnedDriver: Cardinal;
begin
  if Step = usAppMutexCheck then begin
    if FileExists(ExpandConstant('{app}\MoonSlide.exe')) and
       ((not Exec(ExpandConstant('{app}\MoonSlide.exe'), '--close-installed', '', SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0)) then begin
      Log('MoonSlide is still running or could not be closed safely.');
      if not UninstallSilent then
        MsgBox('MoonSlide could not close safely. Close the application and run Uninstall again.', mbError, MB_OK);
      Abort;
    end;
  end;
  if Step <> usUninstall then Exit;
  if RegQueryDWordValue(HKCU, 'Software\MoonSlide\Components', 'PawnIOInstalledByMoonSlide', OwnedDriver) then
    Log('PawnIO was installed by MoonSlide but is shared; it will be retained because independent use cannot be ruled out.');
  if not UninstallSilent and
     (MsgBox('Remove MoonSlide settings, overlay preferences, saved games list and logs from your Windows profile?', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES) then
    if not Exec(ExpandConstant('{app}\MoonSlide.exe'), '--purge-profile', '', SW_HIDE, ewWaitUntilTerminated, Code) or (Code <> 0) then
      Log('MoonSlide could not complete optional profile cleanup.');
end;
