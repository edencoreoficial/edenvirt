# Firmware UEFI do EdenVirt para Windows

O instalador do QEMU para Windows traz o código do firmware (`edk2-x86_64-code.fd`), mas
não o modelo de variáveis, e um arquivo de variáveis em branco deixa o UEFI sem iniciar a
tela. Por isso o EdenVirt leva o seu par, já validado com WHPX:

- `OVMF_CODE_4M.fd` (3653632 bytes)
- `OVMF_VARS_4M.fd` (540672 bytes)

Origem: pacote `ovmf` do Debian, versão `2025.02-8+deb13u1` (edk2, licença
BSD-2-Clause-Patent), baixado do espelho oficial:

    https://mirrors.edge.kernel.org/debian/pool/main/e/edk2/ovmf_2025.02-8+deb13u1_all.deb

Os arquivos saem de `/usr/share/OVMF/` dentro do `.deb`. No Windows, o `tar` do sistema extrai:
`tar -xf ovmf.deb`, depois `tar -xf data.tar.xz "*OVMF_CODE_4M.fd" "*OVMF_VARS_4M.fd"`. Não use o
7-Zip para isso, porque ele desce no `xz` aninhado e não acha os arquivos.

Os dois arquivos não vão para o repositório (`*.fd` está no `.gitignore`), mas o `SHA256SUMS`
desta pasta é versionado e traz a soma do par validado:

    624e06de18b4fa535e90db7160d00d3d07d206422b89999bf1e27d920264e4e0  OVMF_CODE_4M.fd
    5d2ac383371b408398accee7ec27c8c09ea5b74a0de0ceea6513388b15be5d1e  OVMF_VARS_4M.fd

Este par foi validado em PC físico (Ryzen 7 3800X, Windows 11 build 26300): VM UEFI com WHPX,
Alpine 3.25, até o `login:`. O `OVMF_VARS_4M.fd` é idêntico ao do par usado antes no Windows
aninhado; o `OVMF_CODE_4M.fd` mudou (revisão diferente do mesmo pacote).

Copie os dois arquivos exatamente como foram testados, sem converter, para esta pasta e confira:

    Get-FileHash OVMF_CODE_4M.fd, OVMF_VARS_4M.fd -Algorithm SHA256

O `build.ps1` recusa empacotar se a soma não bater. Se um pacote `ovmf` mais novo trouxer
arquivos diferentes, a soma muda de propósito: teste o par novo (UEFI com WHPX até o `login:`)
antes de atualizar o `SHA256SUMS`.

Estes arquivos ficam fora de `src/edenvirt` de propósito: o pacote `.deb` do Linux não os
carrega e usa o `ovmf` do próprio Debian.
