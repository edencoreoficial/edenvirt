# EdenVirt no Windows 10 e 11 (1.6.2)

O EdenVirt roda no Windows 10 e 11 de 64 bits usando o QEMU com a aceleração WHPX (Windows
Hypervisor Platform), a mesma que o Hyper-V usa. Esta página explica a instalação, o que
funciona, o que não funciona e como a segurança foi tratada sem o sandbox do Linux.

## Requisitos

- Windows 10 (versão 1809 ou mais nova) ou Windows 11, 64 bits, com virtualização ligada na BIOS.
- **QEMU** instalado. O EdenVirt não leva o QEMU junto (licença GPL e atualizações de segurança
  são do projeto QEMU). Em um terminal comum:

  ```powershell
  winget install --id SoftwareFreedomConservancy.QEMU -e
  ```

- **Plataforma do Hipervisor do Windows** ligada. Em um PowerShell **de administrador**, uma vez:

  ```powershell
  Enable-WindowsOptionalFeature -Online -FeatureName HypervisorPlatform -All
  ```

  Reinicie o computador. Sem isso o EdenVirt avisa e não inicia a VM (o `tcg`, sem aceleração, é
  lento demais para uso real).

## Instalação

Baixe `EdenVirt-X.Y.Z-setup.exe` e o `SHA256SUMS-windows` na página de releases, confira a soma
e execute o instalador. Ele instala só para o seu usuário (não pede administrador) e oferece
adicionar o comando `edenvirt` ao PATH. Para compilar você mesmo, veja `packaging/windows/build.ps1`.

```powershell
Get-FileHash .\EdenVirt-X.Y.Z-setup.exe -Algorithm SHA256
```

## Atualizar ou desinstalar

Desligue as VMs antes. Se alguma estiver usando arquivos do programa (VMs UEFI), o instalador
mostra quais são e pede para desligá-las. Há a opção de forçar, que equivale a tirar a VM da
tomada. Na instalação silenciosa ele não força: termina sem alterar nada.

## Onde ficam os arquivos

Tudo em `%LOCALAPPDATA%\edenvirt`: `config` (VMs e redes), `data` (discos), `state` (logs) e `run`
(pidfile, endpoint do daemon). Esta pasta recebe uma ACL só do seu usuário.

## O que funciona

| Recurso | Windows |
|---|---|
| VMs com WHPX, UEFI ou BIOS, rede NAT | sim |
| Snapshots, exportar e importar `.evm` | sim |
| Console serial no terminal | sim |
| Console serial dentro da janela da GUI | ainda não |
| Console gráfico | janela do próprio QEMU, aberta ao iniciar a VM |
| Modo ponte ([rede-ponte.md](rede-ponte.md)) | sim, na instalação para todos os usuários |
| Redes internas, tap, host-only | não |
| Sandbox seccomp, SPICE | não |

A janela gráfica não fecha (`window-close=off`), para um clique errado não derrubar a VM. Para
desligar use parar na GUI ou `edenvirt stop NOME`.

## Segurança sem seccomp

O Windows não tem o sandbox seccomp do QEMU. Em troca:

1. O EdenVirt **recusa rodar como administrador**. O QEMU roda com o token comum do usuário,
   então uma fuga do QEMU não ganha privilégio.
2. A pasta de runtime e o arquivo de endpoint do daemon têm ACL só do seu usuário. A ACL é
   aplicada antes de o token ser gravado.
3. O daemon escuta somente em `127.0.0.1` e exige um token aleatório de 256 bits (renovado a
   cada início), lido do arquivo acima. Outro usuário do mesmo computador consegue abrir a porta,
   mas não o token.
4. Os sockets do QMP e do console serial ficam dentro da pasta de runtime, que só o seu usuário
   acessa (ACL): outro usuário do computador não consegue nem entrar na pasta.
5. Mantenha o QEMU atualizado (`winget upgrade SoftwareFreedomConservancy.QEMU`).

Risco restante: um processo seu (mesmo usuário) pode controlar suas VMs, igual ao Linux.

## Solução de problemas

**Sintoma:** "a Plataforma do Hipervisor do Windows não está ligada".
**Causa raiz:** o recurso `HypervisorPlatform` está desligado.
**Ação corretiva:** ligar como na seção de requisitos e reiniciar.
**Prevenção:** conferir o recurso antes de instalar o EdenVirt.

**Sintoma:** mensagens `WHPX: Failed to set register` ou `Ignoring request for interrupt vector 0` no log da VM.
**Causa raiz:** avisos do QEMU com alguns processadores; aparecem mesmo com tudo funcionando.
**Ação corretiva:** nenhuma, desde que a VM inicie.
**Prevenção:** manter o QEMU atualizado.

**Sintoma:** "'qemu-system-x86_64.exe' não encontrado".
**Causa raiz:** QEMU não instalado ou fora do `C:\Program Files\qemu`.
**Ação corretiva:** instalar com `winget` ou definir `EDENVIRT_QEMU` com o caminho do executável.
**Prevenção:** usar o instalador padrão do QEMU.

**Sintoma:** o daemon não inicia.
**Causa raiz:** rodando em terminal de administrador, ou outra cópia já em execução.
**Ação corretiva:** abrir um terminal comum; ler `%LOCALAPPDATA%\edenvirt\state\edenvirtd.out`.
**Prevenção:** nunca usar "executar como administrador" com o EdenVirt.

**Sintoma:** com WHPX, o Linux da VM entra em pânico no início do boot (por exemplo
`fpstate_reset` e `Attempted to kill the idle task`).
**Causa raiz:** o WHPX expõe a CPU ao guest de forma inconsistente em alguns processadores e builds
do Windows (visto em Ryzen, com o Windows aninhado em outra virtualização). O padrão do EdenVirt
com WHPX é `-cpu host`.
**Medido (Ryzen, Windows 11 build 26300 aninhado no KVM, Alpine 3.25 em BIOS):** `host` e `max`
dão pânico; `qemu64` e `host,-xsave` sobem até o `login:`.
**Medido (mesmo Ryzen, Windows 11 build 26300 direto no hardware, sem virtualização por baixo):**
o padrão `host` sobe até o `login:` em BIOS e em UEFI. O pânico é próprio do ambiente aninhado.
**Ação corretiva:** trocar o modelo de CPU antes de o daemon subir, por exemplo
`$env:EDENVIRT_CPU = "host,-xsave"` ou `"max"` ou `"qemu64"`, e reiniciar o daemon. A variável só
aceita um modelo do QEMU com opções (letras, números e `, = + - . _`, até 64 caracteres).
**Prevenção:** reportar o processador e a versão do Windows em que o padrão falha.

**Sintoma:** a VM com Windows (visto com Windows 10 em UEFI) para no logo do firmware com o círculo
girando, a janela do QEMU fica "(Not Responding)" e a lista do EdenVirt mostra o estado
`desconhecido`.
**Causa raiz:** o QEMU deixa de atender, inclusive o canal QMP. Com o WHPX e `-cpu host`, o
convidado enxerga o recurso XSAVE e trava (hipótese: usa estados do XSAVE que o WHPX não salva e
restaura nesse processador). O `qemu.log` só traz os avisos de sempre (`WHPX: Failed to set register`
e `Ignoring request for interrupt vector 0`), que também aparecem em VMs que funcionam.
**Medido (Ryzen 7 3800X, Windows 11 build 26300 físico, Windows 10 Enterprise LTSC 2021, UEFI,
NVMe, 2 CPUs):** `host` trava no logo; `host,-xsave` instala e chega ao primeiro acesso.
**Ação corretiva:** com a VM desligada, ligue **Compatibilidade de CPU (sem XSAVE)** em Editar, ou
rode `edenvirt edit NOME --cpu-compat`, e inicie de novo. Para voltar: `--no-cpu-compat`. Se a VM
já travou, encerre o QEMU dela (`Get-Process qemu-system-x86_64 | Stop-Process -Force`) antes.
**Prevenção:** a opção vem desligada porque o convidado perde AVX e AVX2 (programas que exigem
essas instruções deixam de rodar). Ligue só se a VM travar. A variável `EDENVIRT_CPU` continua
valendo para diagnóstico e vale para o daemon inteiro; a opção por VM é preferível.

**Sintoma:** com o ISO do Windows em UEFI, a VM cai no `UEFI Interactive Shell` em vez de
instalar.
**Causa raiz:** o DVD do Windows mostra "Press any key to boot from CD or DVD" por poucos
segundos; sem tecla, o firmware desiste do DVD.
**Ação corretiva:** reinicie a VM, clique dentro da janela do QEMU e aperte uma tecla (Enter) assim
que a mensagem aparecer. Ou, no shell, digite `FS0:` (letra F, S e o número zero), `cd efi\boot` e
`bootx64.efi`.
**Prevenção:** o EdenVirt não aperta a tecla por você; fique com a janela em foco ao ligar.

Para parar o daemon (as VMs continuam): `taskkill /IM edenvirtd.exe /F` (instalado) ou, rodando
do código-fonte, encerre o `python.exe` do `edenvirt.daemon` pelo Gerenciador de Tarefas.
