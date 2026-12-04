; Instalador de Parley para Windows 11 (por usuario, sin permisos de administrador).
; Compilar mediante empaquetado\windows\construir.ps1 -CompilarInstalador

#ifndef AppVersion
  #define AppVersion "0.2.0"
#endif

#ifndef StagingDir
  #define StagingDir "salida\staging"
#endif

#ifndef OutputDir
  #define OutputDir "salida"
#endif

[Setup]
AppId={{B5E7D2A9-4E31-4F8C-9A6D-2C8F1E3B7A41}
AppName=Parley
AppVersion={#AppVersion}
AppVerName=Parley {#AppVersion}
AppPublisher=Parley
DefaultDirName={localappdata}\Programs\Parley
DefaultGroupName=Parley
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#OutputDir}
OutputBaseFilename=Parley-Setup-{#AppVersion}
SetupIconFile={#StagingDir}\web\dist\favicon.ico
UninstallDisplayIcon={app}\web\dist\favicon.ico
UninstallDisplayName=Parley
Compression=lzma2/max
SolidCompression=yes
LicenseFile={#StagingDir}\LICENSE
WizardStyle=modern
CloseApplications=yes
ChangesEnvironment=yes

[Languages]
Name: "spanish"; MessagesFile: "compiler:Languages\Spanish.isl"
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "Crear acceso directo en el Escritorio"; GroupDescription: "Accesos directos:"; Flags: unchecked
Name: "addtopath"; Description: "Añadir el comando «parley» al PATH del usuario (PowerShell / Terminal)"; GroupDescription: "Opciones adicionales:"

[Files]
Source: "{#StagingDir}\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{userprograms}\Parley\Parley"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\parley.py"" iniciar"; WorkingDir: "{app}"; IconFilename: "{app}\web\dist\favicon.ico"; Comment: "Chat grupal local con tus IAs (Claude, Gemini, Codex)"
Name: "{userprograms}\Parley\Detener Parley"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\parley.py"" detener"; WorkingDir: "{app}"; IconFilename: "{app}\web\dist\favicon.ico"; Comment: "Apaga Parley y cualquier IA que esté respondiendo"
Name: "{userprograms}\Parley\Desinstalar Parley"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Parley"; Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\parley.py"" iniciar"; WorkingDir: "{app}"; IconFilename: "{app}\web\dist\favicon.ico"; Tasks: desktopicon

[Run]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\parley.py"" iniciar"; WorkingDir: "{app}"; Description: "Abrir Parley al finalizar"; Flags: nowait postinstall skipifsilent

[UninstallRun]
Filename: "{app}\python\pythonw.exe"; Parameters: """{app}\parley.py"" detener"; WorkingDir: "{app}"; Flags: runhidden; RunOnceId: "ParleyDetenerServidor"

[Code]
const
  EnvironmentKey = 'Environment';

function NormalizeDir(Dir: string): string;
begin
  Result := LowerCase(RemoveBackslashUnlessRoot(Trim(Dir)));
end;

procedure EnvAddPath(PathToAdd: string);
var
  CurrentPath, Entry, Remaining, Target: string;
  SepPos: Integer;
begin
  Target := NormalizeDir(PathToAdd);
  if Target = '' then
    Exit;

  if not RegQueryStringValue(HKEY_CURRENT_USER, EnvironmentKey, 'Path', CurrentPath) then
    CurrentPath := '';

  Remaining := CurrentPath;
  while Remaining <> '' do
  begin
    SepPos := Pos(';', Remaining);
    if SepPos > 0 then
    begin
      Entry := Copy(Remaining, 1, SepPos - 1);
      Delete(Remaining, 1, SepPos);
    end
    else
    begin
      Entry := Remaining;
      Remaining := '';
    end;
    if NormalizeDir(Entry) = Target then
      Exit;
  end;

  if (CurrentPath <> '') and (CurrentPath[Length(CurrentPath)] <> ';') then
    CurrentPath := CurrentPath + ';';
  CurrentPath := CurrentPath + PathToAdd;
  RegWriteExpandStringValue(HKEY_CURRENT_USER, EnvironmentKey, 'Path', CurrentPath);
end;

procedure EnvRemovePath(PathToRemove: string);
var
  CurrentPath, Entry, Remaining, NewPath, Target: string;
  SepPos: Integer;
begin
  Target := NormalizeDir(PathToRemove);
  if Target = '' then
    Exit;

  if not RegQueryStringValue(HKEY_CURRENT_USER, EnvironmentKey, 'Path', CurrentPath) then
    Exit;

  NewPath := '';
  Remaining := CurrentPath;
  while Remaining <> '' do
  begin
    SepPos := Pos(';', Remaining);
    if SepPos > 0 then
    begin
      Entry := Copy(Remaining, 1, SepPos - 1);
      Delete(Remaining, 1, SepPos);
    end
    else
    begin
      Entry := Remaining;
      Remaining := '';
    end;

    if (Trim(Entry) <> '') and (NormalizeDir(Entry) <> Target) then
    begin
      if NewPath <> '' then
        NewPath := NewPath + ';';
      NewPath := NewPath + Entry;
    end;
  end;

  RegWriteExpandStringValue(HKEY_CURRENT_USER, EnvironmentKey, 'Path', NewPath);
end;

function PrepareToInstall(var NeedsRestart: Boolean): string;
var
  PyW, ParleyPy: string;
  ResultCode: Integer;
begin
  Result := '';
  PyW := ExpandConstant('{app}\python\pythonw.exe');
  ParleyPy := ExpandConstant('{app}\parley.py');
  if FileExists(PyW) and FileExists(ParleyPy) then
    Exec(PyW, '"' + ParleyPy + '" detener', ExpandConstant('{app}'), SW_HIDE, ewWaitUntilTerminated, ResultCode);
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and WizardIsTaskSelected('addtopath') then
    EnvAddPath(ExpandConstant('{app}'));
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usPostUninstall then
    EnvRemovePath(ExpandConstant('{app}'));
end;
