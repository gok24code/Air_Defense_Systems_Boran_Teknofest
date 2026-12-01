; BORAN — Windows Kurulum Sihirbazi (Inno Setup 6+)
;
; Ozellikler:
; - Varsayilan kurulum yolu: C:\Users\<User>\AppData\Local\Programs\BORAN
; - Kullanici kurulum klasorunu ozgurce secebilir (DisableDirPage=no)
; - Masaustu ve Baslat Menusu kisayolu olusturur
; - Admin izni gerektirmez (kullanici bazli kurulum)
; - Model (.pt), kalibrasyon ve perflog verileri Documents\BORAN altinda saklanir

#define MyAppName "BORAN"
#define MyAppVersion "1.0.0"
#define MyAppPublisher "BORAN Teknofest Hava Savunma"
#define MyAppExeName "BORAN.exe"

[Setup]
AppId={{8F5E3A21-6C4A-4B2E-9C1D-3B0RAN100001}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={localappdata}\Programs\{#MyAppName}
DisableDirPage=no
DefaultGroupName={#MyAppName}
AllowNoIcons=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
OutputDir=output
OutputBaseFilename=BORAN-Windows-Setup
Compression=lzma2/fast
SolidCompression=yes
WizardStyle=modern
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible

[Languages]
Name: "turkish"; MessagesFile: "compiler:Languages\Turkish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"

[Files]
Source: "..\dist\BORAN\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{#MyAppName} Kaldir"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{#MyAppName} uygulamasini baslat"; Flags: nowait postinstall skipifsilent
