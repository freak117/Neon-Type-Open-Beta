; Neon Type first test installer, no neural models bundled.
[Setup]
AppId={{4582A283-19D9-4784-9E09-26B848228E06}
AppName=Neon Type 0.1.0 Open Beta
AppVersion=0.1.0
AppPublisher=Neon Anime
DefaultDirName={localappdata}\Programs\Neon Type 0.1.0 Open Beta
DefaultGroupName=Neon Type 0.1.0 Open Beta
PrivilegesRequired=lowest
Uninstallable=not PortableMode
CreateUninstallRegKey=not PortableMode
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0
DisableWelcomePage=no
DisableProgramGroupPage=yes
AllowNoIcons=yes
OutputDir=..\..\final_setup
OutputBaseFilename=NeonType_Setup_0.1.0
SetupIconFile=..\app\app.ico
UninstallDisplayIcon={app}\NeonType.exe
UninstallDisplayName=Neon Type 0.1.0 Open Beta
WizardStyle=modern
Compression=lzma2/fast
SolidCompression=yes
CloseApplications=no
RestartApplications=no
UsePreviousAppDir=yes
VersionInfoCompany=Neon Anime
VersionInfoDescription=Neon Type Setup
VersionInfoProductName=Neon Type 0.1.0 Open Beta
VersionInfoVersion=0.1.0.0
VersionInfoProductVersion=0.1.0.0
VersionInfoOriginalFileName=NeonType_Setup_0.1.0.exe
[Languages]
Name: "russian"; MessagesFile: "compiler:Languages\Russian.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"
[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked
[Dirs]
Name: "{app}\Data"; Flags: uninsneveruninstall
[InstallDelete]
; Upgrades only: remove known original 0.1.0 DLLs; preserve unknown/custom files and Data.
Type: files; Name: "{app}\_internal\PySide6\plugins\platforminputcontexts\qtvirtualkeyboardplugin.dll"; Check: StockVirtualKeyboardFile('plugins\platforminputcontexts\qtvirtualkeyboardplugin.dll', 'bbf479e6380061699e734a32f4fe0b6fc8bc2de007ae53b0206e6e36abf1e3e2')
Type: files; Name: "{app}\_internal\PySide6\Qt6VirtualKeyboard.dll"; Check: StockVirtualKeyboardFile('Qt6VirtualKeyboard.dll', '973369caa6d13fa08f6b1cd57004dcf4f137f8ef98ec6876ad07ba690ee0b9a3')
[Files]
Source: "..\..\dist\NeonType\NeonType.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "..\..\dist\NeonType\_internal\*"; DestDir: "{app}\_internal"; Flags: ignoreversion recursesubdirs createallsubdirs; Excludes: "*.onnx,*.pt,*.pth,*.safetensors,*.gguf,*.tflite"
Source: "..\..\dist\NeonType\ThirdParty\*"; DestDir: "{app}\ThirdParty"; Flags: ignoreversion recursesubdirs createallsubdirs
[Icons]
Name: "{autoprograms}\Neon Type 0.1.0 Open Beta"; Filename: "{app}\NeonType.exe"; Check: not PortableMode
Name: "{autodesktop}\Neon Type 0.1.0 Open Beta"; Filename: "{app}\NeonType.exe"; Tasks: desktopicon; Check: not PortableMode
[Run]
Filename: "{app}\NeonType.exe"; Description: "{cm:LaunchProgram,Neon Type}"; Flags: nowait postinstall skipifsilent; Check: not PortableMode


; Long-path guard for this payload (longest relative entry: 116 UTF-16 units).
; Update MaxPayloadRel from the final dist for a changed packaging manifest.
#ifndef MaxPayloadRel
  #define MaxPayloadRel 116
#endif
[Code]
function StockVirtualKeyboardFile(const RelativeName, ExpectedSHA256: String): Boolean;
var FileName: String;
begin
  Result := False;
  FileName := ExpandConstant('{app}\_internal\PySide6\') + RelativeName;
  if not FileExists(FileName) then Exit;
  try
    Result := CompareText(GetSHA256OfFile(FileName), ExpectedSHA256) = 0;
  except
    Log('Could not verify old Qt keyboard file; preserving it: ' + RelativeName);
  end;
  if not Result then Log('Keeping non-stock Qt keyboard file: ' + RelativeName);
end;

function PortableMode: Boolean;
begin
  Result := ExpandConstant('{param:PORTABLE|0}') = '1';
end;

function LongDestinationMessage: String;
var
  Target, ExistingVersion: String;
begin
  Target := RemoveBackslashUnlessRoot(ExpandConstant('{app}'));
  if FileExists(AddBackslash(Target) + 'NeonType.exe') and
     (not GetVersionNumbersString(AddBackslash(Target) + 'NeonType.exe', ExistingVersion) or ((ExistingVersion <> '0.1.0') and (ExistingVersion <> '0.1.0.0'))) then
    Result := 'В этой папке уже есть другая версия Neon Type. Выберите отдельную папку для беты 0.1.0.'
  else if Length(Target) + 1 + {#MaxPayloadRel} > 259 then
    Result := 'Слишком длинный путь установки. Выберите более короткую папку, например D:\Neon Type. Программа и данные не изменены.'
  else
    Result := '';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var Msg: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then begin
    Msg := LongDestinationMessage;
    if Msg <> '' then begin
      SuppressibleMsgBox(Msg, mbError, MB_OK, IDOK);
      Result := False;
    end;
  end;
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := LongDestinationMessage;
  if Result <> '' then Log('NEON_PATH_LIMIT: ' + Result);
end;
