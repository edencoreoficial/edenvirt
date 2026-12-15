# Solução de problemas

Formato: Sintoma, Causa Raiz, Ação Corretiva, Prevenção.

## Sem acesso a /dev/kvm

- **Sintoma:** `sem acesso a /dev/kvm`.
- **Causa raiz:** o usuário não está no grupo `kvm`, ou a virtualização está desligada
  na BIOS, ou a VM de lab está sem virtualização aninhada.
- **Ação corretiva:**
  ```bash
  ls -l /dev/kvm
  sudo usermod -aG kvm "$USER"
  ```
  Saia da sessão e entre de novo. Se `/dev/kvm` não existir, ative VT-x/AMD-V na BIOS
  (ou a virtualização aninhada no host da VM de lab).
- **Prevenção:** o `install.sh` avisa quando o grupo falta.

## Opção 'spice' não existe

- **Sintoma:** `There is no option group 'spice'` no `qemu.log`.
- **Causa raiz:** o módulo SPICE do QEMU é um pacote separado e não está instalado.
- **Ação corretiva:** `sudo apt-get install -y qemu-system-modules-spice`.
- **Prevenção:** `./install.sh` instala o pacote.

## Firmware UEFI não encontrado

- **Sintoma:** `firmware UEFI (OVMF) não encontrado`.
- **Causa raiz:** pacote `ovmf` ausente.
- **Ação corretiva:** `sudo apt-get install -y ovmf`.
- **Prevenção:** `./install.sh` instala o pacote.

## Failed to get "write" lock ao criar snapshot

- **Sintoma:** `qemu-img falhou: ... Failed to get "write" lock`.
- **Causa raiz:** a VM está ligada e usa o disco. Os snapshots da 0.1.0 são offline.
- **Ação corretiva:** desligue a VM (`runtime.stop`) e repita.
- **Prevenção:** esse erro é intencional. Ele impede corromper o disco.

## O QMP não respondeu

- **Sintoma:** `QEMU encerrou ao iniciar (código N): ...` ou `a VM 'x' não respondeu no QMP`.
- **Causa raiz:** o QEMU caiu logo ao iniciar (disco inválido, ISO corrompida, memória
  acima do disponível, opção não suportada pela versão instalada).
- **Ação corretiva:** leia o log do QEMU em `$XDG_RUNTIME_DIR/edenvm-manager/<vm>/qemu.log`,
  confira a memória livre com `free -h` e valide o disco com
  `qemu-img check ~/.local/share/edenvm-manager/vms/<vm>/disk.qcow2`.
- **Prevenção:** não aloque mais memória que o host tem livre.

## Caminho de socket longo demais

- **Sintoma:** `caminho de socket longo demais`.
- **Causa raiz:** o kernel limita sockets Unix a 107 bytes e o `XDG_RUNTIME_DIR` ou o
  nome da VM deixaram o caminho maior.
- **Ação corretiva:** use um nome de VM mais curto, ou um `XDG_RUNTIME_DIR` curto.
- **Prevenção:** nomes de VM curtos (o limite é 32 caracteres).

## XDG_RUNTIME_DIR não definido

- **Sintoma:** `XDG_RUNTIME_DIR não definido`.
- **Causa raiz:** sessão sem systemd-logind (por exemplo `su` ou `sudo -u`).
- **Ação corretiva:** entre por login normal ou SSH direto como o usuário.
- **Prevenção:** não rode o gerenciador via `su`/`sudo -u`.

## Rede em bridge falha

- **Sintoma:** `bridge helper failed`, `failed to parse default acl file` ou "access denied by
  acl file" no erro de início.
- **Causa raiz:** o arquivo `/etc/qemu/bridge.conf` não existe, a bridge não está liberada
  nele, a bridge não existe ou o helper não tem as permissões necessárias.
- **Ação corretiva:** crie a bridge e libere só ela:
  ```bash
  echo 'allow br0' | sudo tee -a /etc/qemu/bridge.conf
  ```
  Confirme as permissões do helper com `ls -l /usr/lib/qemu/qemu-bridge-helper`.
- **Prevenção:** libere somente as bridges necessárias. Uma lista permissiva no
  `bridge.conf` deixa qualquer usuário do host plugar VMs nessa rede.

## Configuração da VM corrompida

- **Sintoma:** `configuração da VM 'x' corrompida`.
- **Causa raiz:** o arquivo `.toml` foi editado à mão com erro, ou o disco encheu durante
  a gravação.
- **Ação corretiva:** restaure a versão anterior com `VMStore.rollback("x")`, que valida o
  backup antes de aplicar.
- **Prevenção:** toda alteração gera `<vm>.toml.bak` automaticamente. Evite editar o TOML
  à mão.

## VM não desliga

- **Sintoma:** `a VM 'x' não desligou em 60s`.
- **Causa raiz:** o sistema convidado ignorou o pedido ACPI (sem `acpid`/`systemd-logind`,
  ou travado).
- **Ação corretiva:** desligue pelo sistema convidado. Se não houver jeito, repita com
  `force=True`, ciente de que dados não gravados no convidado são perdidos.
- **Prevenção:** no convidado Linux, mantenha o `acpid` ou o `systemd-logind` ativo.
