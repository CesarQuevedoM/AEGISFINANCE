[Setup]
AppName=AegisFinance
AppVersion=1.0
AppPublisher=Starqueen Data Operations
SetupIconFile=icono.ico
DefaultDirName={localappdata}\AegisFinance
DefaultGroupName=AegisFinance
PrivilegesRequired=lowest
OutputBaseFilename=Setup_AegisFinance_v1.0
Compression=lzma2/ultra
SolidCompression=yes

[Files]
Source: "dist\AegisFinance\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\AegisFinance"; Filename: "{app}\AegisFinance.exe"; WorkingDir: "{app}"; IconFilename: "{app}\AegisFinance.exe"
Name: "{group}\Desinstalar AegisFinance"; Filename: "{uninstallexe}"
Name: "{autodesktop}\AegisFinance"; Filename: "{app}\AegisFinance.exe"; WorkingDir: "{app}"; IconFilename: "{app}\AegisFinance.exe"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "Crear un acceso directo en el escritorio"; GroupDescription: "Accesos directos:"