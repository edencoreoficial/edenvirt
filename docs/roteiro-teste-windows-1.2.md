# Roteiro de teste, EdenVirt 1.2.0 (Windows 10 e 11)

Máquina: Windows 11 do Daniel (build 26300, AMD), QEMU já instalado, Plataforma do Hipervisor
ligada. A aceitação final deve ser repetida em um build estável do Windows e, se possível, em
um Windows 10 e em um processador Intel. Use um **PowerShell comum** (nunca como administrador),
exceto onde disser o contrário. Um comando por bloco.

Anote: `qemu-system-x86_64 --version`, versão do Windows (`winver`) e o processador.

## 1. Rodar do código-fonte

```powershell
cd "C:\Users\danielsf\Documents\EdenCore\Projetos Open-Source\edenvirt"
```

```powershell
git pull
```

```powershell
python -m venv .venv
```

```powershell
.venv\Scripts\pip install -e ".[gui]"
```

O firmware que você já testou (pasta `$HOME\evtest` com `OVMF_CODE_4M.fd` e `OVMF_VARS_4M.fd`):

```powershell
$env:EDENVIRT_FIRMWARE_DIR = "$HOME\evtest"
```

```powershell
.venv\Scripts\edenvirt --version
```

Esperado: `edenvirt 1.2.0.dev0`.

## 2. Daemon, token e ACL

```powershell
.venv\Scripts\edenvirt list
```

Esperado: lista vazia, sem erro (o daemon sobe sozinho).

```powershell
icacls "$env:LOCALAPPDATA\edenvirt\run\edenvirtd.endpoint"
```

Esperado: só o seu usuário com controle total, sem herança (sem `BUILTIN\Users`, sem `Everyone`).
Não cole o conteúdo do arquivo (tem o token).

```powershell
icacls "$env:LOCALAPPDATA\edenvirt\run"
```

Esperado: só o seu usuário.

## 3. VM com UEFI e ISO (WHPX)

```powershell
.venv\Scripts\edenvirt create t1 --os linux --memory 2048 --cpus 2 --disk 8 --iso C:\isos\debian-13.iso
```

```powershell
.venv\Scripts\edenvirt start t1
```

Esperado: abre a janela do QEMU e o instalador (ou o menu do UEFI) aparece. Anote se houve
avisos no log: `Get-Content "$env:LOCALAPPDATA\edenvirt\run\t1\qemu.log"`.

```powershell
.venv\Scripts\edenvirt list
```

Esperado: `t1` em execução, repetir o comando 5 vezes sem erro (o QMP reconecta no mesmo socket).

Feche a janela do QEMU com o X: **a VM deve continuar ligada** (`edenvirt list`).

## 4. Console serial

```powershell
.venv\Scripts\edenvirt console t1 --serial
```

Esperado: mensagem com `Ctrl+Q`; ao apertar `Ctrl+Q` volta ao prompt e a VM continua ligada.
Não cole texto no console.

```powershell
.venv\Scripts\edenvirt console t1
```

Esperado: erro explicando que o console gráfico é a janela do QEMU.

## 5. O daemon morre, a VM fica

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match "edenvirt.daemon" } | Select-Object ProcessId
```

```powershell
Stop-Process -Id NUMERO_DO_PID
```

```powershell
.venv\Scripts\edenvirt list
```

Esperado: o daemon sobe de novo e `t1` continua **em execução** (reconhecido pela linha de comando
do processo). Depois:

```powershell
.venv\Scripts\edenvirt stop t1 --force
```

```powershell
.venv\Scripts\edenvirt list
```

Esperado: parada, e sem `qemu-system-x86_64.exe` sobrando (`Get-Process qemu-system-x86_64`).

## 6. Snapshots, exportar e importar (VM parada)

```powershell
.venv\Scripts\edenvirt snapshot --help
```

Crie, liste, aplique e apague um snapshot de `t1` conforme a ajuda. Depois:

```powershell
.venv\Scripts\edenvirt export t1 "$env:TEMP\t1.evm"
```

```powershell
.venv\Scripts\edenvirt delete t1 --disk
```

```powershell
.venv\Scripts\edenvirt import "$env:TEMP\t1.evm"
```

Esperado: a VM volta, inicia e o disco está íntegro.

## 7. BIOS e SeaBIOS

```powershell
.venv\Scripts\edenvirt create t2 --bios --disk 4 --iso C:\isos\debian-13.iso
```

```powershell
.venv\Scripts\edenvirt start t2
```

Esperado: boot pela BIOS. Pare e apague (`stop t2 --force`, `delete t2 --disk`).

## 8. Recusa como administrador

A recusa fica no daemon e na GUI. A CLI, como no Linux, fala com um daemon que já esteja rodando.
Por isso o teste usa o daemon direto. Abra um PowerShell **de administrador** e rode:

```powershell
.venv\Scripts\python -c "import ctypes; print(ctypes.windll.shell32.IsUserAnAdmin())"
```

Esperado: `1`. Depois:

```powershell
.venv\Scripts\edenvirtd
```

Esperado: volta na hora com `edenvirtd: não rode como administrador. Use um usuário comum.` e sem
subir. Feche esse terminal.

## 9. Outro usuário não entra (importante para a segurança)

Com uma VM ligada (`create t3 --bios --disk 2 --iso ...` e `start t3`), crie um usuário comum de
teste em um terminal **de administrador**. O `*` faz o Windows pedir a senha no terminal, sem
deixá-la no histórico:

```powershell
net user teste1 * /add
```

Grave o script de teste. Ele conecta de verdade no socket do QMP por Winsock (AF_UNIX) e tenta
listar a pasta `run`; o resultado diz qual usuário executou. Troque `SEU_USUARIO` pelo dono das VMs:

```powershell
@'
Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class U {
  [DllImport("ws2_32.dll")] static extern int WSAStartup(ushort v, byte[] d);
  [DllImport("ws2_32.dll")] static extern UIntPtr socket(int af, int type, int proto);
  [DllImport("ws2_32.dll")] static extern int connect(UIntPtr s, byte[] addr, int len);
  [DllImport("ws2_32.dll")] static extern int WSAGetLastError();
  [DllImport("ws2_32.dll")] static extern int closesocket(UIntPtr s);
  public static string Try(string path) {
    WSAStartup(0x0202, new byte[512]);
    UIntPtr s = socket(1, 1, 0);
    byte[] a = new byte[110];
    a[0] = 1;
    byte[] p = System.Text.Encoding.ASCII.GetBytes(path);
    Array.Copy(p, 0, a, 2, p.Length);
    int rc = connect(s, a, 110);
    int e = WSAGetLastError();
    closesocket(s);
    return rc == 0 ? "CONECTOU" : "recusado, erro winsock " + e;
  }
}
"@
$r = @("usuario: " + (whoami))
$r += "socket qmp: " + [U]::Try("C:\Users\SEU_USUARIO\AppData\Local\edenvirt\run\t3\qmp.sock")
try { Get-ChildItem "C:\Users\SEU_USUARIO\AppData\Local\edenvirt\run" -ErrorAction Stop | Out-Null; $r += "listar run: ABRIU" }
catch { $r += "listar run: " + $_.Exception.GetBaseException().Message }
$r | Out-File $args[0]
'@ | Set-Content "C:\Users\Public\Documents\t10.ps1"
```

Rode primeiro como o próprio dono (controle, deve dar `CONECTOU` e `ABRIU`) e depois como o usuário
de teste (a janela pede a senha dele; `Start-Process` pode mostrar "Acesso negado" no fim, mas o
script roda). Confira a primeira linha do resultado: ela tem de ser o usuário certo.

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File "C:\Users\Public\Documents\t10.ps1" "C:\Users\Public\Documents\r10a.txt"
```

```powershell
Start-Process powershell -Credential (Get-Credential -UserName "$env:COMPUTERNAME\teste1" -Message "teste1") -WorkingDirectory "C:\Windows\System32" -WindowStyle Hidden -Wait -ArgumentList "-NoProfile","-ExecutionPolicy","Bypass","-File","C:\Users\Public\Documents\t10.ps1","C:\Users\Public\Documents\r10b.txt"
```

Esperado como `teste1`: `socket qmp: recusado, erro winsock 10013` e `listar run: Acesso negado`.
Se aparecer `CONECTOU` ou `ABRIU`, é falha de segurança: não publique a 1.2.0.

Não imprima o conteúdo do `edenvirtd.endpoint` (tem o token). Para provar a permissão do arquivo,
abra e feche sem ler, como o usuário de teste:
`[System.IO.File]::OpenRead("...\run\edenvirtd.endpoint").Close()` deve dar
`UnauthorizedAccessException`. Ao terminar, apague o script, os resultados e a conta
(`net user teste1 /delete`, administrador).

## 10. GUI

```powershell
.venv\Scripts\edenvirt-gui
```

Esperado: status `edenvirtd 1.2.0.dev0 (aceleração whpx)`; o assistente abre; criar e iniciar
uma VM abre a janela do QEMU; o botão de console serial mostra a mensagem de que a janela ainda não
existe no Windows e manda usar `edenvirt console NOME --serial`; o botão de console gráfico mostra a
explicação.

Repita com o Windows em tema **claro** e em tema **escuro** (Configurações, Personalização, Cores):
os textos do assistente "Nova VM" precisam ficar legíveis nos dois. Depois clique rápido, quatro
ou cinco vezes, em "Nova VM" e em "Editar" (com uma VM parada): deve abrir um formulário só.

## 11. Instalador

Prepare o firmware (o par testado) e as somas:

```powershell
Copy-Item $HOME\evtest\OVMF_CODE_4M.fd, $HOME\evtest\OVMF_VARS_4M.fd packaging\windows\firmware\
```

```powershell
cd packaging\windows\firmware
```

```powershell
Get-FileHash OVMF_CODE_4M.fd, OVMF_VARS_4M.fd -Algorithm SHA256 | ForEach-Object { "$($_.Hash.ToLower())  $(Split-Path $_.Path -Leaf)" } | Set-Content -Encoding ascii SHA256SUMS
```

```powershell
cd ..\..\..
```

```powershell
winget install --id JRSoftware.InnoSetup -e
```

```powershell
powershell -ExecutionPolicy Bypass -File packaging\windows\build.ps1
```

Esperado: `dist\EdenVirt-1.2.0.dev0-setup.exe` e a soma. Instale (sem administrador).

Cuidados antes de testar o instalado, aprendidos na primeira rodada:

- Um terminal já aberto, inclusive uma aba nova do Windows Terminal, não enxerga o `PATH` novo.
  Feche o Windows Terminal inteiro ou atualize a sessão:

```powershell
$env:Path = [Environment]::GetEnvironmentVariable("Path","User") + ";" + [Environment]::GetEnvironmentVariable("Path","Machine")
```

- Confirme que o `edenvirt` é o instalado, e não o do ambiente virtual:

```powershell
where.exe edenvirt
```

- Encerre qualquer daemon e GUI que tenham sobrado do teste a partir do código-fonte, senão o
  `edenvirt` instalado conversa com o daemon antigo e o teste fica contaminado:

```powershell
Get-Process edenvirtd, edenvirt-gui, python -ErrorAction SilentlyContinue | Select-Object Id, Name, Path
```

Sem `EDENVIRT_FIRMWARE_DIR` (abra um PowerShell novo), repita as seções 2, 3, 5 e 10 com o
`edenvirt` instalado. A VM UEFI deve achar o firmware que veio no instalador.

Desinstalação: feche a GUI, pare o daemon (`Stop-Process -Name edenvirtd`) e desinstale pelo
Windows. Confirme:

- a pasta `%LOCALAPPDATA%\Programs\EdenVirt` não existe mais;
- `%LOCALAPPDATA%\edenvirt\data\vms` **permanece** com suas VMs;
- a pasta do programa saiu do `PATH` do usuário, sem `;;` sobrando.

## Critério de aceite

Todas as seções passam, sem avisos de segurança, e o resultado foi repetido em um build estável do
Windows. Falhas viram Causa Raiz, Ação Corretiva e Prevenção no CHANGELOG antes da release.
