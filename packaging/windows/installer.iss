; Inno Setup: instalador por usuário (não pede administrador, de propósito: o EdenVirt
; recusa rodar como administrador). Compile pelo build.ps1.
#define AppName "EdenVirt"
#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif

[Setup]
AppId={{6B0F4C1E-3E5B-4C0D-9A52-7B3E1D8A4F10}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher=EdenCore
AppPublisherURL=https://github.com/edencoreoficial/edenvirt
DefaultDirName={localappdata}\Programs\EdenVirt
DefaultGroupName=EdenVirt
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\..\dist
OutputBaseFilename=EdenVirt-{#AppVersion}-setup
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\..\LICENSE
UninstallDisplayName={#AppName}
MinVersion=10.0.17763

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Files]
Source: "..\..\build\windows\dist\edenvirt\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\EdenVirt"; Filename: "{app}\edenvirt-gui.exe"
Name: "{group}\Desinstalar EdenVirt"; Filename: "{uninstallexe}"

[Tasks]
Name: "addpath"; Description: "Adicionar o comando edenvirt ao PATH do usuário"; Flags: checkedonce

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{olddata};{app}"; Tasks: addpath; Check: NeedsPath(ExpandConstant('{app}'))

[Code]
function NeedsPath(Param: string): Boolean;
var
  Current: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Current) then
  begin
    Result := True;
    exit;
  end;
  Result := Pos(';' + Lowercase(Param) + ';', ';' + Lowercase(Current) + ';') = 0;
end;

function QemuInstalled(): Boolean;
begin
  Result := FileExists(ExpandConstant('{commonpf64}\qemu\qemu-system-x86_64.exe'))
         or FileExists(ExpandConstant('{commonpf}\qemu\qemu-system-x86_64.exe'));
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if (CurStep = ssPostInstall) and (not QemuInstalled()) then
    MsgBox('O EdenVirt foi instalado, mas o QEMU não foi encontrado.' + #13#10 + #13#10 +
           'Instale com o comando abaixo (em um terminal comum):' + #13#10 +
           'winget install --id SoftwareFreedomConservancy.QEMU -e' + #13#10 + #13#10 +
           'Para as VMs ficarem rápidas, ligue também a Plataforma do Hipervisor do Windows ' +
           '(veja o guia de instalação no site do projeto).', mbInformation, MB_OK);
end;
