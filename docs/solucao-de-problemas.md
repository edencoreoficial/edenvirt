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

## Rede em modo tap falha

- **Sintoma:** `o tap 'X' não existe`, `não é um tap` ou `não pertence ao seu usuário` ao ligar
  a VM; ou `Device or resource busy` do QEMU.
- **Causa raiz:** o tap não foi criado, é de outro usuário, ou já está em uso por outra VM
  (cada tap atende um QEMU por vez).
- **Ação corretiva:** crie a rede de laboratório e confira o tap do seu usuário:
  ```bash
  ./install.sh --net
  sudo edenvm-net setup
  edenvm net
  ```
  Para outra VM ao mesmo tempo: `sudo edenvm-net add-tap --tap tap-vm2`.
- **Prevenção:** um tap por VM ligada. Veja [rede-tap.md](rede-tap.md).

## VM em modo bridge antigo não inicia

- **Sintoma:** `a VM usa o modo bridge antigo, que não funciona com o sandbox do QEMU`.
- **Causa raiz:** o modo bridge dependia do `qemu-bridge-helper`, que não ganha privilégio sob
  o sandbox (`failed to create tun device: Operation not permitted`).
- **Ação corretiva:** recrie a VM com `--network tap --tap NOME` (veja [rede-tap.md](rede-tap.md)).
- **Prevenção:** use sempre o modo tap para rede de laboratório.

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

## O daemon não está em execução

- **Sintoma:** `não consegui iniciar o daemon; veja ...edenvmd.out`, ou `o daemon edenvmd não
  está em execução`.
- **Causa raiz:** o daemon morreu ao subir (sem `XDG_RUNTIME_DIR`, rodando como root, outro
  daemon já em uso) ou o início automático está desativado (`EDENVM_NO_AUTOSTART`).
- **Ação corretiva:** leia a causa em `~/.local/state/edenvm-manager/edenvmd.out` e o log em
  `~/.local/state/edenvm-manager/edenvm-manager.log`. Para ver o erro direto, rode
  `edenvmd` num terminal.
- **Prevenção:** entre por login normal (sem `su` ou `sudo -u`) e não rode como root.

## O socket não pertence ao seu usuário

- **Sintoma:** `... não pertence ao seu usuário; recusando`.
- **Causa raiz:** o `XDG_RUNTIME_DIR` aponta para um diretório compartilhado, ou há um socket
  de outro usuário no caminho.
- **Ação corretiva:** confira com `echo "$XDG_RUNTIME_DIR"` e `ls -l "$XDG_RUNTIME_DIR"/edenvm-manager`.
  O diretório deve ser seu, com modo `700`.
- **Prevenção:** use o `XDG_RUNTIME_DIR` criado pelo sistema (`/run/user/<uid>`).

## O edenvmd já está em execução

- **Sintoma:** `o edenvmd já está em execução para este usuário` ao rodar `edenvmd` à mão.
- **Causa raiz:** há um daemon ativo (iniciado pela CLI ou pelo systemd). Só pode haver um
  por usuário.
- **Ação corretiva:** use a CLI normalmente, ou encerre o atual com
  `pkill -TERM -u "$USER" -f 'edenvm_manager.daemon|bin/edenvmd'`.
- **Prevenção:** se usa systemd, defina `EDENVM_NO_AUTOSTART=1` para a CLI não iniciar outro.

## A VM não desliga com o stop

- **Sintoma:** `a VM 'x' não desligou em 60s; ... Para forçar agora: edenvm stop x --force`.
- **Causa raiz:** o `stop` envia um pedido ACPI e o sistema convidado o ignora (sem sistema
  instalado, sem serviço ACPI, travado ou ainda inicializando).
- **Ação corretiva:** desligue pelo próprio sistema da VM e repita. Se não for possível, use
  `edenvm stop x --force`, que encerra o QEMU e pode perder dados não gravados.
- **Prevenção:** instale `acpid` (ou equivalente) no sistema convidado.

## Console gráfico não abre

- **Sintoma:** `remote-viewer não encontrado` ou `sem ambiente gráfico nesta sessão`.
- **Causa raiz:** falta o pacote `virt-viewer`, ou a sessão (por exemplo SSH sem encaminhamento
  de tela) não tem `DISPLAY` nem `WAYLAND_DISPLAY`.
- **Ação corretiva:** `sudo apt-get install -y virt-viewer`, ou use o console serial:
  `edenvm console NOME --serial` (precisa do `socat`).
- **Prevenção:** o `install.sh` instala o `virt-viewer`.

## Ctrl+] não sai do console serial

- **Sintoma:** `edenvm console NOME --serial` não encerra ao apertar `Ctrl+]`.
- **Causa raiz:** o terminal ou o layout do teclado (comum no ABNT2 pelo Windows Terminal) não
  envia esse caractere de controle.
- **Ação corretiva:** de outra aba, pare a VM (`edenvm stop NOME --force`); o console se encerra
  sozinho. Depois use outra tecla: `edenvm console NOME --serial --escape 'ctrl-\'`.
- **Prevenção:** defina `EDENVM_ESCAPE='ctrl-\'` no `~/.profile`.

## Criar VM recusado: já existe um disco

- **Sintoma:** `já existe um disco em ...; remova-o ou escolha outro nome`.
- **Causa raiz:** uma VM com esse nome foi apagada sem `--disk`, e o disco antigo ficou.
  A criação recusa para não reaproveitar dados antigos sem você pedir.
- **Ação corretiva:** escolha outro nome, ou apague o disco antigo conferindo o caminho:
  `rm -r ~/.local/share/edenvm-manager/vms/<nome>`.
- **Prevenção:** use `edenvm delete NOME --disk` quando não precisar mais do disco.

## A GUI não abre: PySide6 ausente

- **Sintoma:** `edenvm-gui: PySide6 não está instalado`.
- **Causa raiz:** o `install.sh` foi rodado sem `--gui`, então o PySide6 não entrou no ambiente
  virtual.
- **Ação corretiva:** `./install.sh --gui`.
- **Prevenção:** use `--gui` em toda instalação que precise da interface gráfica.

## A GUI não abre: plugin xcb do Qt

- **Sintoma:** `Could not load the Qt platform plugin "xcb"` (ou `xcb-cursor0`) ao rodar
  `edenvm-gui`.
- **Causa raiz:** falta uma biblioteca do sistema que o Qt usa. A mais comum é `libxcb-cursor0`.
- **Ação corretiva:** `./install.sh --gui` instala a lista conhecida. Se a mensagem citar outro
  nome, instale o pacote correspondente com `sudo apt-get install` e relate numa issue.
- **Prevenção:** instale com `./install.sh --gui`.

## A GUI mostra "Daemon indisponível"

- **Sintoma:** a barra de status mostra "Daemon indisponível: ..." e a lista não atualiza.
- **Causa raiz:** o `edenvmd` parou ou não subiu (as VMs continuam ligadas).
- **Ação corretiva:** a GUI tenta subir o daemon de novo a cada poucos segundos. Se persistir,
  veja `~/.local/state/edenvm-manager/edenvmd.out` e a seção "O daemon não está em execução".
- **Prevenção:** não desative o início automático (`EDENVM_NO_AUTOSTART`) em quem usa a GUI.
