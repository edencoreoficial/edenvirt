; Inno Setup. Compile pelo build.ps1.
; Duas opções na instalação:
;  - só para mim (padrão): sem administrador;
;  - para todos os usuários: em Program Files, pede administrador.
; O configurador da ponte e o driver TAP só vão na instalação para todos. O EdenVirt em si
; continua rodando sem administrador.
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
DefaultDirName={autopf}\EdenVirt
DefaultGroupName=EdenVirt
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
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
Source: "..\..\build\windows\dist\edenvirt\*"; DestDir: "{app}"; Excludes: "\edenvirt-bridge.exe,\tap"; Flags: recursesubdirs createallsubdirs ignoreversion
Source: "..\..\build\windows\dist\edenvirt\edenvirt-bridge.exe"; DestDir: "{app}"; Flags: ignoreversion; Check: IsAdminInstallMode
Source: "..\..\build\windows\dist\edenvirt\tap\*"; DestDir: "{app}\tap"; Flags: ignoreversion; Check: IsAdminInstallMode

[Icons]
Name: "{group}\EdenVirt"; Filename: "{app}\edenvirt-gui.exe"
Name: "{group}\Desinstalar EdenVirt"; Filename: "{uninstallexe}"

[Tasks]
Name: "addpath"; Description: "Adicionar o comando edenvirt ao PATH"

[Registry]
Root: HKCU; Subkey: "Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{code:PathWithApp|}"; Tasks: addpath; Check: (not IsAdminInstallMode) and NeedsPath(ExpandConstant('{app}'))
Root: HKLM; Subkey: "SYSTEM\CurrentControlSet\Control\Session Manager\Environment"; ValueType: expandsz; ValueName: "Path"; ValueData: "{code:PathWithApp|}"; Tasks: addpath; Check: IsAdminInstallMode and NeedsPath(ExpandConstant('{app}'))

[Code]
#include "running_vms.iss"

{ Segurança por Design: no PATH só mexe na entrada que este instalador adicionou. No modo
  "só para mim" nada exige administrador. No modo "para todos" os arquivos ficam em Program
  Files, onde um usuário comum não os troca, e uma instalação antiga na pasta do usuário nunca
  é executada com privilégio: o instalador pede que ela seja desinstalada antes. }

const
  UninstallKey = 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{6B0F4C1E-3E5B-4C0D-9A52-7B3E1D8A4F10}_is1';
  MachineEnv = 'SYSTEM\CurrentControlSet\Control\Session Manager\Environment';

function EnvRoot(): Integer;
begin
  if IsAdminInstallMode then Result := HKLM else Result := HKCU;
end;

function EnvKey(): string;
begin
  if IsAdminInstallMode then Result := MachineEnv else Result := 'Environment';
end;

function NeedsPath(Param: string): Boolean;
var
  Current: string;
begin
  if not RegQueryStringValue(EnvRoot(), EnvKey(), 'Path', Current) then
  begin
    Result := True;
    exit;
  end;
  Result := Pos(';' + Lowercase(Param) + ';', ';' + Lowercase(Current) + ';') = 0;
end;

function InitializeSetup(): Boolean;
begin
  Result := True;
  if IsAdminInstallMode and RegKeyExists(HKCU, UninstallKey) then
  begin
    MsgBox('Já existe um EdenVirt instalado só para o seu usuário.' + #13#10 + #13#10 +
           'Desinstale-o em Configurações > Aplicativos e rode este instalador de novo. ' +
           'Suas VMs e discos são mantidos.', mbError, MB_OK);
    Result := False;
  end;
  if (not IsAdminInstallMode) and RegKeyExists(HKLM, UninstallKey) then
  begin
    MsgBox('O EdenVirt já está instalado para todos os usuários. Para atualizar, rode o ' +
           'instalador e escolha "para todos os usuários".', mbError, MB_OK);
    Result := False;
  end;
end;

{ Para todos os usuários a pasta é sempre Program Files. }
function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := IsAdminInstallMode and (PageID = wpSelectDir);
end;

{ Valor novo do PATH: o antigo sem ';' sobrando no fim, mais a pasta do programa. }
function PathWithApp(Param: string): string;
var
  Current: string;
begin
  if not RegQueryStringValue(EnvRoot(), EnvKey(), 'Path', Current) then
    Current := '';
  while (Length(Current) > 0) and (Current[Length(Current)] = ';') do
    Delete(Current, Length(Current), 1);
  if Current = '' then
    Result := ExpandConstant('{app}')
  else
    Result := Current + ';' + ExpandConstant('{app}');
end;

{ Tira a pasta do programa do PATH e aproveita para descartar segmentos vazios. }
procedure RemoveFromPath(Dir: string);
var
  Current, Rest, Item, NewPath: string;
  P: Integer;
begin
  if not RegQueryStringValue(EnvRoot(), EnvKey(), 'Path', Current) then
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
    RegWriteExpandStringValue(EnvRoot(), EnvKey(), 'Path', NewPath);
end;

{ O daemon e a GUI podem estar abertos numa atualização ou desinstalação. O daemon não tem
  janela, então o Gerenciador de Reinicialização do Windows não consegue fechá-lo. Encerra os
  dois (no modo "para todos", os de todos os usuários). As VMs são tratadas à parte. }
procedure StopEdenVirt();
var
  ResultCode: Integer;
begin
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM edenvirt-gui.exe', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
  Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /IM edenvirtd.exe', '', SW_HIDE,
       ewWaitUntilTerminated, ResultCode);
end;

{ Antes de copiar: confere as VMs com o EdenVirt ainda aberto e só então o encerra. }
function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  Result := '';
  if CloseRunningVms(ExpandConstant('{app}'), WizardSilent) then
    StopEdenVirt()
  else
    Result := 'Há VMs ligadas. Desligue-as e rode o instalador de novo.';
end;

function InitializeUninstall(): Boolean;
begin
  Result := CloseRunningVms(ExpandConstant('{app}'), UninstallSilent);
end;

{ Na desinstalação para todos, desfaz a ponte (adaptadores EdenVirtTap e a ponte criada). }
procedure RemoveBridge();
var
  ResultCode: Integer;
begin
  if (not RegKeyExists(HKLM, 'SOFTWARE\EdenCore\EdenVirt\Bridge'))
     or (not FileExists(ExpandConstant('{app}\edenvirt-bridge.exe'))) then
    exit;
  if (not Exec(ExpandConstant('{app}\edenvirt-bridge.exe'), 'remove', '', SW_HIDE,
               ewWaitUntilTerminated, ResultCode)) or (ResultCode <> 0) then
    if not UninstallSilent then
      MsgBox('Não consegui remover a ponte por completo. Confira em Conexões de Rede os ' +
             'adaptadores EdenVirtTap e a Ponte de Rede.', mbInformation, MB_OK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if CurUninstallStep = usUninstall then
  begin
    StopEdenVirt();
    if IsAdminInstallMode then
      RemoveBridge();
  end;
  if CurUninstallStep = usPostUninstall then
  begin
    RemoveFromPath(RemoveBackslash(ExpandConstant('{app}')));
    if not UninstallSilent then
      MsgBox('O EdenVirt foi removido.' + #13#10 + #13#10 +
             'Suas VMs e discos foram mantidos em:' + #13#10 +
             '%LOCALAPPDATA%\edenvirt' + #13#10 + #13#10 +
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
