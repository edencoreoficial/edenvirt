# Firmware UEFI do EdenVirt para Windows

O instalador do QEMU para Windows traz o código do firmware (`edk2-x86_64-code.fd`), mas
não o modelo de variáveis, e um arquivo de variáveis em branco deixa o UEFI sem iniciar a
tela. Por isso o EdenVirt leva o seu par, já validado com WHPX:

- `OVMF_CODE_4M.fd` (3653632 bytes)
- `OVMF_VARS_4M.fd` (540672 bytes)

Origem: pacote `ovmf` do Debian (edk2, licença BSD-2-Clause-Patent). Os dois arquivos não vão
para o repositório (`*.fd` está no `.gitignore`), mas o `SHA256SUMS` desta pasta é versionado e
traz a soma do par validado:

    0d362a7daf354c9b16cf6b257f6853a3e4e10b274de414060652b33d4e8f3730  OVMF_CODE_4M.fd
    5d2ac383371b408398accee7ec27c8c09ea5b74a0de0ceea6513388b15be5d1e  OVMF_VARS_4M.fd

Copie os dois arquivos exatamente como foram testados, sem converter, para esta pasta e confira:

    Get-FileHash OVMF_CODE_4M.fd, OVMF_VARS_4M.fd -Algorithm SHA256

O `build.ps1` recusa empacotar se a soma não bater. Se um pacote `ovmf` mais novo trouxer
arquivos diferentes, a soma muda de propósito: teste o par novo (UEFI com WHPX até o `login:`)
antes de atualizar o `SHA256SUMS`.

Estes arquivos ficam fora de `src/edenvirt` de propósito: o pacote `.deb` do Linux não os
carrega e usa o `ovmf` do próprio Debian.
