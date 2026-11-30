#define AppName "BDO 가공무역 수익 계산기"
#ifndef AppVer
  #define AppVer "1.1.10"
#endif

[Setup]
AppId={{6E0B4C1A-3F57-4B8C-9A7D-2C5E8B1F4D90}
AppName={#AppName}
AppVersion={#AppVer}
AppPublisher=리베스킨트
DefaultDirName={autopf}\BDOTradeCalc
DefaultGroupName={#AppName}
PrivilegesRequired=lowest
OutputDir=dist_installer
OutputBaseFilename=BDOTradeCalcSetup
SetupIconFile=app.ico
UninstallDisplayIcon={app}\BDOTradeCalc.exe
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
DisableProgramGroupPage=yes
CloseApplications=force
RestartApplications=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"
Name: "korean"; MessagesFile: "compiler:Languages\Korean.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "dist\BDOTradeCalc\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\BDOTradeCalc.exe"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\BDOTradeCalc.exe"; Tasks: desktopicon

[Run]
; 자동 업데이트(/SILENT) 로 설치한 뒤에는 앱을 다시 실행
Filename: "{app}\BDOTradeCalc.exe"; Description: "{cm:LaunchProgram,{#AppName}}"; Flags: nowait postinstall skipifsilent
Filename: "{app}\BDOTradeCalc.exe"; Flags: nowait; Check: WizardSilent
