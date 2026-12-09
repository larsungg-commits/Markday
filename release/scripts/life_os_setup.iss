; Life OS v2 Windows Installer Script (Inno Setup 6)
#define MyAppName "Life OS"
#define MyAppVersion "2.0.0"
#define MyAppExeName "Life OS.exe"

[Setup]
AppId={{8E5F2D41-7C39-4B12-9A63-18F4C92E5A02}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher=Life OS
DefaultDirName={localappdata}\Programs\Life OS
DisableDirPage=no
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..
OutputBaseFilename=Life_OS_Setup
SetupIconFile=..\..\assets\app_icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
VersionInfoVersion=2.0.0
VersionInfoDescription=Life OS Installer
VersionInfoProductName=Life OS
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
Source: "..\Life OS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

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
