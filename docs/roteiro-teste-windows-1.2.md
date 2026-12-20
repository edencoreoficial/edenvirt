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

O firmware que você já testou (pasta `C:\evtest` com `OVMF_CODE_4M.fd` e `OVMF_VARS_4M.fd`):

```powershell
$env:EDENVIRT_FIRMWARE_DIR = "C:\evtest"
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

## 9. Outro usuário não entra (opcional, mas importante)

Crie um usuário comum de teste (`net user teste Senha-Teste-1 /add`, em terminal de administrador) e, com ele
(`runas /user:teste powershell`), tente entrar na pasta de runtime e abrir o socket do QMP de uma VM ligada:

```powershell
Get-ChildItem "C:\Users\SEU_USUARIO\AppData\Local\edenvirt\run"
```

```powershell
[System.IO.File]::Open("C:\Users\SEU_USUARIO\AppData\Local\edenvirt\run\t1\qmp.sock", "Open", "ReadWrite")
```

Esperado: acesso negado. Se abrir, é falha de segurança: não publique a 1.2.0; avise. Depois
remova o usuário (`net user teste /delete`, administrador).

## 10. GUI

```powershell
.venv\Scripts\edenvirt-gui
```

Esperado: status `edenvirtd 1.2.0.dev0 (aceleração whpx)`; o assistente abre; criar e iniciar
uma VM abre a janela do QEMU; o botão de console serial mostra a mensagem de que a janela ainda não
existe no Windows e manda usar `edenvirt console NOME --serial`; o botão de console gráfico mostra a
explicação.

## 11. Instalador

Prepare o firmware (o par testado) e as somas:

```powershell
Copy-Item C:\evtest\OVMF_CODE_4M.fd, C:\evtest\OVMF_VARS_4M.fd packaging\windows\firmware\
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

Esperado: `dist\EdenVirt-1.2.0.dev0-setup.exe` e a soma. Instale (sem administrador), abra um
terminal novo e repita as seções 2, 3, 5 e 10 com o `edenvirt` instalado (nesta vez sem
`EDENVIRT_FIRMWARE_DIR`: feche o PowerShell e abra outro). Desinstale pelo Windows e confirme que
`%LOCALAPPDATA%\edenvirt` (suas VMs) **permanece**.

## Critério de aceite

Todas as seções passam, sem avisos de segurança, e o resultado foi repetido em um build estável do
Windows. Falhas viram Causa Raiz, Ação Corretiva e Prevenção no CHANGELOG antes da release.
