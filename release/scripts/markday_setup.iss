; Markday Windows Installer Script (Inno Setup 6)
#define MyAppName "Markday"
#define MyAppVersion "2.0.0"
#define MyAppExeName "Markday.exe"

[Setup]
AppId={{4B9C7A12-3E68-4F90-B2D1-9C4E8A71F305}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Markday
DefaultDirName={localappdata}\Programs\Markday
DisableDirPage=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..
OutputBaseFilename=Markday_Setup
SetupIconFile=..\..\assets\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
VersionInfoVersion=2.0.0
VersionInfoDescription=Markday Installer
VersionInfoProductName=Markday
Compression=lzma2
SolidCompression=no
WizardStyle=modern
CloseApplications=yes

[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\Markday\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\Открыть папку данных"; Filename: "{app}\Personal"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent

[Code]
function HasWebView2Runtime(): Boolean;
var
  Ver: String;
  ClientGuid: String;
begin
  ClientGuid := '{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}';
  Result :=
    (RegQueryStringValue(HKEY_LOCAL_MACHINE, 'SOFTWARE\WOW6432Node\Microsoft\EdgeUpdate\Clients\' + ClientGuid, 'pv', Ver) and (Ver <> '')) or
    (RegQueryStringValue(HKEY_LOCAL_MACHINE, 'SOFTWARE\Microsoft\EdgeUpdate\Clients\' + ClientGuid, 'pv', Ver) and (Ver <> '')) or
    (RegQueryStringValue(HKEY_CURRENT_USER, 'Software\Microsoft\EdgeUpdate\Clients\' + ClientGuid, 'pv', Ver) and (Ver <> ''));
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = wpReady then
  begin
    if not HasWebView2Runtime() then
    begin
      MsgBox('На этом ПК не обнаружен компонент Microsoft Edge WebView2 Runtime.' + #13#10 +
             'Установка продолжится, но для запуска окна приложения может понадобиться установить WebView2 Runtime с сайта Microsoft.',
             mbInformation, MB_OK);
    end;
  end;
end;