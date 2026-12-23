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
UninstallDisplayIcon={app}\edenvirt-gui.exe
SetupIconFile=..\icons\edenvirt.ico
MinVersion=10.0.17763
ChangesEnvironment=yes

[Languages]
Name: "brazilianportuguese"; MessagesFile: "compiler:Languages\BrazilianPortuguese.isl"

[Files]
Source: "..\..\build\windows\dist\edenvirt\*"; DestDir: "{app}"; Flags: recursesubdirs createallsubdirs ignoreversion

[Icons]
Name: "{group}\EdenVirt"; Filename: "{app}\edenvirt-gui.exe"
Name: "{group}\Desinstalar EdenVirt"; Filename: "{uninstallexe}"

[Tasks]
Name: "addpath"; Description: "Adicionar o comando edenvirt ao PATH do usuário"

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{code:PathWithApp|}"; Tasks: addpath; Check: NeedsPath(ExpandConstant('{app}'))

[Code]
{ Segurança por Design: só a chave HKCU\Environment do próprio usuário é tocada, e só a
  entrada que este instalador adicionou. Nada de administrador, nada na parte da máquina do registro. }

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

{ Valor novo do PATH: o antigo sem ';' sobrando no fim, mais a pasta do programa. }
function PathWithApp(Param: string): string;
var
  Current: string;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Current) then
    Current := '';
  while (Length(Current) > 0) and (Current[Length(Current)] = ';') do
    Delete(Current, Length(Current), 1);
  if Current = '' then
    Result := ExpandConstant('{app}')
  else
    Result := Current + ';' + ExpandConstant('{app}');
end;

{ Tira a pasta do programa do PATH do usuário e aproveita para descartar segmentos vazios. }
procedure RemoveFromPath(Dir: string);
var
  Current, Rest, Item, NewPath: string;
  P: Integer;
begin
  if not RegQueryStringValue(HKCU, 'Environment', 'Path', Current) then
    exit;
  Rest := Current;
  NewPath := '';
  while Rest <> '' do
  begin
    P := Pos(';', Rest);
    if P = 0 then
    begin
      Item := Rest;
      Rest := '';
    end
    else
    begin
      Item := Copy(Rest, 1, P - 1);
      Delete(Rest, 1, P);
    end;
    if (Item <> '') and (CompareText(RemoveBackslash(Item), Dir) <> 0) then
    begin
      if NewPath <> '' then
        NewPath := NewPath + ';';
      NewPath := NewPath + Item;
    end;
  end;
  if NewPath <> Current then
    RegWriteExpandStringValue(HKCU, 'Environment', 'Path', NewPath);
end;

{ O daemon e a GUI podem estar abertos numa atualização ou desinstalação. O daemon não tem
  janela, então o Gerenciador de Reinicialização do Windows não consegue fechá-lo. Encerra os
  dois, só os do próprio usuário (sem administrador). As VMs continuam: o QEMU é independente. }
procedure StopEdenVirt();
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM edenvirt-gui.exe', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM edenvirtd.exe', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  if CurPageID = wpReady then
    StopEdenVirt();
  Result := True;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
    StopEdenVirt();
  if CurUninstallStep = usPostUninstall then
  begin
    RemoveFromPath(RemoveBackslash(ExpandConstant('{app}')));
    if not UninstallSilent then
      MsgBox('O EdenVirt foi removido.' + #13#10 + #13#10 +
             'Suas VMs e discos foram mantidos em:' + #13#10 +
             ExpandConstant('{localappdata}\edenvirt') + #13#10 + #13#10 +
             'Apague essa pasta só se não precisar mais deles.', mbInformation, MB_OK);
  end;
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
