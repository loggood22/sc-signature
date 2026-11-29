; Inno Setup 6 script for the SC Signature PC client.
;   * per user, no administrator: %LOCALAPPDATA%\Programs\SC Signature
;   * the person accepts the disclaimer (fan tool, no warranty, own decision)
;   * before completion: telemetry is default-selected
;   * the tablet connects to this PC (Bonjour/mDNS, LAN only); one inbound firewall rule makes that work at once:
;     program + port + remoteip=localsubnet, every profile. It is a task, ticked by default, and costs one
;     administrator prompt (netguard.run_elevated); unticked or declined, the PC connects to the tablet instead
;     (the fallback, outbound, no rule)
;   * optional: start with Windows (HKCU Run), desktop shortcut
;   * uninstall: removes exactly what setup added (the USER.cfg line, the firewall rules), then asks
;     whether to delete the settings and pairings in %LOCALAPPDATA%\SCSignature
; Built by build.ps1:  ISCC /DAppVersion=<version> /DSourceDir=...\dist\SCSignature /DIconFile=...\scsig.ico SCSignature.iss
; Silent test install (fake game folder only):  Setup.exe /VERYSILENT /SCGAME="D:\SCFake\StarCitizen\LIVE"

#define AppName "SC Signature"
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#ifndef SourceDir
  #define SourceDir "..\..\dist\SCSignature"
#endif

[Setup]
AppId={{6F1C6D2E-5B7A-4C1E-9C3B-2D1E5A0B7C41}
AppName={#AppName}
AppVersion={#AppVersion}
AppVerName={#AppName} {#AppVersion}
AppPublisher=SC Signature (community fan project)
VersionInfoVersion={#AppVersion}
VersionInfoDescription=SC Signature setup
DefaultDirName={localappdata}\Programs\SC Signature
DefaultGroupName=SC Signature
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
UsedUserAreasWarning=no
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
AppMutex=SCSignatureSingleInstance
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=yes
LanguageDetectionMethod=none
OutputBaseFilename=SCSignature-Setup-{#AppVersion}
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
UninstallDisplayIcon={app}\SCSignature.exe
UninstallDisplayName={#AppName}
#ifdef IconFile
SetupIconFile={#IconFile}
#endif

[Languages]
; English is first and therefore the default; Russian is an explicit choice on the first screen.
Name: "en"; MessagesFile: "compiler:Default.isl"; LicenseFile: "DISCLAIMER.txt"
Name: "ru"; MessagesFile: "compiler:Languages\Russian.isl"; LicenseFile: "DISCLAIMER_RU.txt"

[CustomMessages]
en.TaskAutostart=Start SC Signature when I sign in to Windows
ru.TaskAutostart=Запускать SC Signature при входе в Windows
en.TaskDesktop=Desktop shortcut
ru.TaskDesktop=Ярлык на рабочем столе
en.IconSetup=Set up game folders and telemetry
ru.IconSetup=Настроить папки игры и телеметрию
en.RunSetup=Configure game telemetry
ru.RunSetup=Настроить телеметрию игры
en.TaskFirewall=Allow tablets on this network to connect (administrator prompt)
ru.TaskFirewall=Разрешить планшетам в этой сети подключаться (запрос администратора)
en.RunFirewall=Allowing tablets on this network to connect
ru.RunFirewall=Разрешаю планшетам в этой сети подключаться
en.RunNow=Start SC Signature now
ru.RunNow=Запустить SC Signature сейчас
en.AskPurge=Also delete your SC Signature settings and paired devices?
ru.AskPurge=Удалить и настройки SC Signature, и сопряжённые устройства?

[Messages]
en.WinVersionTooLowError=SC Signature needs Windows 10 version 2004 (build 19041) or newer so its overlay can be excluded from screen capture.
ru.WinVersionTooLowError=Для SC Signature нужна Windows 10 версии 2004 (сборка 19041) или новее, чтобы оверлей можно было исключить из захвата экрана.

[Tasks]
Name: "firewall"; Description: "{cm:TaskFirewall}"
Name: "autostart"; Description: "{cm:TaskAutostart}"; Flags: unchecked
Name: "desktopicon"; Description: "{cm:TaskDesktop}"; Flags: unchecked

[Files]
Source: "{#SourceDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\SC Signature"; Filename: "{app}\SCSignature.exe"; AppUserModelID: "SCSignature"
Name: "{group}\{cm:IconSetup}"; Filename: "{app}\SCSignature.exe"; Parameters: "--setup"
Name: "{userdesktop}\SC Signature"; Filename: "{app}\SCSignature.exe"; Tasks: desktopicon; AppUserModelID: "SCSignature"

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "SC Signature"; ValueData: """{app}\SCSignature.exe"""; Tasks: autostart; Flags: uninsdeletevalue

[Run]
; Game telemetry setup needs no administrator rights.
Filename: "{app}\SCSignature.exe"; Parameters: "--setup"; StatusMsg: "{cm:RunSetup}"; Flags: waituntilterminated skipifsilent
; The tablet connects to the PC: one inbound rule (this program, its port, the local subnet only), one UAC prompt.
Filename: "{app}\SCSignature.exe"; Parameters: "--firewall add"; StatusMsg: "{cm:RunFirewall}"; Tasks: firewall; Flags: waituntilterminated skipifsilent
Filename: "{app}\SCSignature.exe"; Description: "{cm:RunNow}"; Flags: postinstall nowait skipifsilent

[UninstallRun]
; removes exactly the USER.cfg line(s) setup added and, if present, the firewall rules (one prompt)
Filename: "{app}\SCSignature.exe"; Parameters: "--uninstall-cleanup"; Flags: waituntilterminated; RunOnceId: "SCSigCleanup"

[Code]
procedure InitializeWizard;
begin
  WizardForm.LicenseMemo.Font.Size := 10;
end;

{ Silent installs never touch a game folder unless one is named: /SCGAME="<...>\StarCitizen\LIVE" }
procedure CurStepChanged(CurStep: TSetupStep);
var
  P: String;
  R: Integer;
begin
  if (CurStep = ssPostInstall) and WizardSilent then
  begin
    P := ExpandConstant('{param:SCGAME|}');
    if P <> '' then
      Exec(ExpandConstant('{app}\SCSignature.exe'), '--setup --silent --channel "' + P + '"', '',
           SW_HIDE, ewWaitUntilTerminated, R);
  end;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  D: String;
begin
  if CurUninstallStep = usPostUninstall then
  begin
    D := ExpandConstant('{localappdata}\SCSignature');
    if DirExists(D) then
    begin
      if UninstallSilent then
      begin
        if ExpandConstant('{param:PURGE|0}') = '1' then
          DelTree(D, True, True, True);
      end
      else if MsgBox(CustomMessage('AskPurge') + #13#10 + D,
                     mbConfirmation, MB_YESNO) = IDYES then
        DelTree(D, True, True, True);
    end;
  end;
end;
