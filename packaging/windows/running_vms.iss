{ Segurança por Design: o QEMU de uma VM UEFI mantém o firmware aberto na pasta do programa e
  impede atualizar ou desinstalar. Só entram os processos cuja linha de comando cita essa pasta.
  Nada é encerrado sem a pessoa escolher; na instalação silenciosa a operação é recusada. }

type
  TPids = array of Integer;

{ Preenche Pids e Names com as VMs que usam arquivos de Dir e devolve quantas são. }
function FindVms(Dir: String; var Pids: TPids; var Names: String): Integer;
var
  Locator, Service, List, Item: Variant;
  Line: String;
  I, P: Integer;
begin
  Result := 0;
  SetArrayLength(Pids, 0);
  Names := '';
  try
    Locator := CreateOleObject('WbemScripting.SWbemLocator');
    Service := Locator.ConnectServer('.', 'root\cimv2');
    List := Service.ExecQuery(
      'SELECT ProcessId, CommandLine FROM Win32_Process WHERE Name LIKE "qemu-system-%"');
    for I := 0 to List.Count - 1 do
    begin
      Item := List.ItemIndex(I);
      if VarIsNull(Item.CommandLine) then
        continue;
      Line := Item.CommandLine;
      if Pos(Lowercase(AddBackslash(Dir)), Lowercase(Line)) = 0 then
        continue;
      SetArrayLength(Pids, Result + 1);
      Pids[Result] := Item.ProcessId;
      Result := Result + 1;
      P := Pos(' -name ', Line);
      if P > 0 then
      begin
        Delete(Line, 1, P + 6);
        P := Pos(' ', Line);
        if P > 0 then
          Line := Copy(Line, 1, P - 1);
      end
      else
        Line := 'sem nome';
      Names := Names + #13#10 + '  ' + Line;
    end;
  except
    { sem WMI: o instalador segue e o Inno mostra o erro de arquivo em uso, como antes }
    Log('Não consegui listar as VMs: ' + GetExceptionMessage);
  end;
end;

procedure ForceVmsOff(Pids: TPids);
var
  I, ResultCode: Integer;
begin
  for I := 0 to GetArrayLength(Pids) - 1 do
    Exec(ExpandConstant('{sys}\taskkill.exe'), '/F /PID ' + IntToStr(Pids[I]), '', SW_HIDE,
         ewWaitUntilTerminated, ResultCode);
  Sleep(2000);
end;

{ True quando não sobra VM usando a pasta. }
function CloseRunningVms(Dir: String; Silent: Boolean): Boolean;
var
  Pids: TPids;
  Names, Title: String;
  Answer: Integer;
begin
  Result := True;
  Title := 'Há VMs ligadas';
  while FindVms(Dir, Pids, Names) > 0 do
  begin
    if Silent then
    begin
      Result := False;
      exit;
    end;
    Answer := TaskDialogMsgBox(Title,
      'VMs:' + Names + #13#10 + #13#10 +
      'Desligue cada uma por dentro do sistema dela. Forçar o desligamento é como tirar da ' +
      'tomada: o que não foi salvo se perde e o disco da VM pode se corromper.',
      mbError, MB_YESNOCANCEL, ['Já desliguei, conferir de novo', 'Forçar o desligamento'], 0);
    Log('VMs ligadas, resposta: ' + IntToStr(Answer));
    Title := 'As VMs continuam ligadas';  { sem isso o aviso reabre igual e parece travado }
    case Answer of
      IDYES: ;
      IDNO:
        begin
          ForceVmsOff(Pids);
        end;
    else
      begin
        Result := False;
        exit;
      end;
    end;
  end;
end;
