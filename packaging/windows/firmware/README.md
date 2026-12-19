# Firmware UEFI do EdenVirt para Windows

O instalador do QEMU para Windows traz o código do firmware (`edk2-x86_64-code.fd`), mas
não o modelo de variáveis, e um arquivo de variáveis em branco deixa o UEFI sem iniciar a
tela. Por isso o EdenVirt leva o seu par, já validado com WHPX:

- `OVMF_CODE_4M.fd` (3653632 bytes)
- `OVMF_VARS_4M.fd` (540672 bytes)

Origem: pacote `ovmf` do Debian (edk2, licença BSD-2-Clause-Patent). Copie os dois arquivos
exatamente como foram testados, sem converter, e gere a soma:

    Get-FileHash OVMF_CODE_4M.fd, OVMF_VARS_4M.fd -Algorithm SHA256

Grave no arquivo `SHA256SUMS` desta pasta, uma linha por arquivo, no formato
`<soma>  <nome>`. O `build.ps1` recusa empacotar se a soma não bater.

Estes arquivos ficam fora de `src/edenvirt` de propósito: o pacote `.deb` do Linux não os
carrega e usa o `ovmf` do próprio Debian.
