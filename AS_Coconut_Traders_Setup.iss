#define AppName "AS Coconut Traders Billing & Inventory"
#define AppVersion "82.6"
[Setup]
AppId={{A4F2B317-77CD-4F9D-8C7E-ACCC97A0B001}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=AS Coconut Traders
DefaultDirName={localappdata}\Programs\AS Coconut Traders Billing
DefaultGroupName=AS Coconut Traders
OutputDir=Installer_Output
OutputBaseFilename=AS_Coconut_Traders_Setup_V82.6
SetupIconFile=AS_Coconut_Traders.ico
Compression=lzma
SolidCompression=yes
PrivilegesRequired=lowest
WizardStyle=modern
UninstallDisplayIcon={app}\ASCT_AllInOne.exe
CloseApplications=yes
[Files]
Source: "dist\AS_Coconut_Traders_Billing\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
[InstallDelete]
; Only replace the earlier installer's entry point and shortcuts on upgrade.
Type: files; Name: "{autoprograms}\AS Coconut Traders Billing.lnk"; Check: IsPreviousVersion
Type: files; Name: "{autodesktop}\AS Coconut Traders Billing.lnk"; Check: IsPreviousVersion
Type: files; Name: "{app}\AS_Coconut_Traders_Billing.exe"; Check: IsPreviousVersion
[Icons]
Name: "{autoprograms}\ASCT All-in-One"; Filename: "{app}\ASCT_AllInOne.exe"
Name: "{autoprograms}\ASCT Sales"; Filename: "{app}\ASCT_Sales.exe"
Name: "{autoprograms}\ASCT Purchase & Stock"; Filename: "{app}\ASCT_Stock.exe"
Name: "{autoprograms}\ASCT Owner Dashboard"; Filename: "{app}\ASCT_Owner.exe"
Name: "{autodesktop}\ASCT All-in-One"; Filename: "{app}\ASCT_AllInOne.exe"; Tasks: desktopicon
Name: "{autodesktop}\ASCT Sales"; Filename: "{app}\ASCT_Sales.exe"; Tasks: desktopicon
Name: "{autodesktop}\ASCT Purchase & Stock"; Filename: "{app}\ASCT_Stock.exe"; Tasks: desktopicon
Name: "{autodesktop}\ASCT Owner Dashboard"; Filename: "{app}\ASCT_Owner.exe"; Tasks: desktopicon
[Tasks]
Name: "desktopicon"; Description: "Create desktop shortcuts for All-in-One, Sales, Purchase && Stock and Owner Dashboard"; GroupDescription: "Additional shortcuts:"
[Run]
Filename: "{app}\ASCT_AllInOne.exe"; Description: "Open ASCT All-in-One"; Flags: nowait postinstall skipifsilent
[Code]
function IsPreviousVersion: Boolean;
begin
  Result := FileExists(ExpandConstant('{app}\AS_Coconut_Traders_Billing.exe'));
end;
