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
- **Ação corretiva:** leia o log do QEMU em `$XDG_RUNTIME_DIR/edenvirt/<vm>/qemu.log`,
  confira a memória livre com `free -h` e valide o disco com
  `qemu-img check ~/.local/share/edenvirt/vms/<vm>/disk.qcow2`.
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
  sudo edenvirt-net setup
  edenvirt net
  ```
  Para outra VM ao mesmo tempo: `sudo edenvirt-net add-tap --tap tap-vm2`.
- **Prevenção:** um tap por VM ligada. Veja [rede-tap.md](rede-tap.md).

## Rede interna: VM não inicia ou as VMs não se enxergam

- **Sintoma:** `a rede interna 'X' não existe`; `o switch da rede 'X' não iniciou`; ou as VMs
  ligam, mas o `ping` entre elas não responde.
- **Causa raiz:** a rede não foi criada (ou foi removida de `~/.config/edenvirt/networks`); o
  switch não conseguiu abrir o socket (caminho longo demais, pasta de runtime sem permissão); ou
  as VMs estão sem IP na mesma faixa (não há DHCP na rede interna).
- **Ação corretiva:**
  ```bash
  edenvirt network list
  edenvirt network create lab1
  cat $XDG_RUNTIME_DIR/edenvirt/.net/lab1/switch.log
  ```
  Dentro das VMs, dê IPs da mesma faixa (`ip addr add 10.10.0.1/24 dev INTERFACE`) e confira a
  interface com `ip link` (a placa interna é a segunda).
- **Prevenção:** veja [redes-internas.md](redes-internas.md). Use nomes de rede curtos.

## Rede interna: apagar recusado

- **Sintoma:** `a rede 'X' está em uso pelas VMs: ...`.
- **Causa raiz:** alguma VM ainda tem a placa nessa rede.
- **Ação corretiva:** `edenvirt edit NOME --no-internal` em cada VM listada, e repita o `delete`.
- **Prevenção:** `edenvirt network list` mostra quem usa cada rede.

## VM em modo bridge antigo não inicia

- **Sintoma:** `a VM usa o modo bridge antigo, que não funciona com o sandbox do QEMU`.
- **Causa raiz:** o modo bridge dependia do `qemu-bridge-helper`, que não ganha privilégio sob
  o sandbox (`failed to create tun device: Operation not permitted`).
- **Ação corretiva:** recrie a VM com `--network tap --tap NOME` (veja [rede-tap.md](rede-tap.md)).
- **Prevenção:** use sempre o modo tap para rede de laboratório.

## Editar VM recusado

- **Sintoma:** `desligue a VM 'x' antes de editá-la`.
- **Causa raiz:** memória, CPUs, rede e disco só valem no próximo início, e mexer na imagem com
  o QEMU rodando a corromperia.
- **Ação corretiva:** `edenvirt stop NOME` e repita o `edit`.
- **Prevenção:** na GUI o botão Editar só fica ativo com a VM parada.

## Aumento de disco recusado ou sem efeito dentro da VM

- **Sintoma:** `o disco tem X GB e só pode aumentar`, ou o disco cresceu mas o sistema da VM
  continua com o tamanho antigo.
- **Causa raiz:** reduzir apagaria dados, então a ferramenta nunca reduz. Já o espaço novo
  aparece como área livre no fim do disco; a partição ainda não a usa.
- **Ação corretiva:** para um disco menor, crie outra VM e copie os dados. Para usar o espaço
  novo, estenda a partição e o sistema de arquivos dentro da VM (por exemplo `growpart` e
  `resize2fs` num Debian com ext4).
- **Prevenção:** com snapshots, restaurar um criado antes do aumento devolve o tamanho antigo;
  crie um snapshot novo depois de aumentar e estender.

## Renomear VM recusado

- **Sintoma:** `a VM 'x' já existe`, `já existe <pasta>; remova-o ou escolha outro nome` ou
  `desligue a VM 'x' antes de renomeá-la`.
- **Causa raiz:** o nome novo já é de outra VM, sobrou uma pasta de dados com esse nome (de uma VM
  apagada sem `--disk`), ou a VM está ligada.
- **Ação corretiva:** escolha outro nome; se a pasta sobrou de uma VM antiga, confira o conteúdo e
  remova-a só se não precisar mais do disco; desligue a VM com `edenvirt stop NOME`.
- **Prevenção:** apague VMs com `--disk` quando o disco não for mais necessário.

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

- **Sintoma:** `não consegui iniciar o daemon; veja ...edenvirtd.out`, ou `o daemon edenvirtd não
  está em execução`.
- **Causa raiz:** o daemon morreu ao subir (sem `XDG_RUNTIME_DIR`, rodando como root, outro
  daemon já em uso) ou o início automático está desativado (`EDENVIRT_NO_AUTOSTART`).
- **Ação corretiva:** leia a causa em `~/.local/state/edenvirt/edenvirtd.out` e o log em
  `~/.local/state/edenvirt/edenvirt.log`. Para ver o erro direto, rode
  `edenvirtd` num terminal.
- **Prevenção:** entre por login normal (sem `su` ou `sudo -u`) e não rode como root.

## O socket não pertence ao seu usuário

- **Sintoma:** `... não pertence ao seu usuário; recusando`.
- **Causa raiz:** o `XDG_RUNTIME_DIR` aponta para um diretório compartilhado, ou há um socket
  de outro usuário no caminho.
- **Ação corretiva:** confira com `echo "$XDG_RUNTIME_DIR"` e `ls -l "$XDG_RUNTIME_DIR"/edenvirt`.
  O diretório deve ser seu, com modo `700`.
- **Prevenção:** use o `XDG_RUNTIME_DIR` criado pelo sistema (`/run/user/<uid>`).

## O edenvirtd já está em execução

- **Sintoma:** `o edenvirtd já está em execução para este usuário` ao rodar `edenvirtd` à mão.
- **Causa raiz:** há um daemon ativo (iniciado pela CLI ou pelo systemd). Só pode haver um
  por usuário.
- **Ação corretiva:** use a CLI normalmente, ou encerre o atual com
  `pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'`.
- **Prevenção:** se usa systemd, defina `EDENVIRT_NO_AUTOSTART=1` para a CLI não iniciar outro.

## Depois de atualizar, o comportamento antigo continua

- **Sintoma:** depois de `git pull`, o erro ou a tela são os da versão anterior.
- **Causa raiz:** o `edenvirt`, o daemon e a GUI rodam da cópia instalada pelo `install.sh`, não
  da pasta do repositório. Um daemon ou uma GUI já abertos também seguem com o código antigo.
- **Ação corretiva:** `./install.sh --gui --net`, depois
  `pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'` e `pkill -f edenvirt-gui`. As VMs
  ligadas não são afetadas. Use o padrão com os dois nomes: `pkill -f edenvirtd` não encontra o
  daemon que a CLI inicia sozinha (`python3 -P -m edenvirt.daemon`).
- **Prevenção:** rode essa sequência a cada atualização.

## A VM não desliga com o stop

- **Sintoma:** `a VM 'x' não desligou em 60s; ... Para forçar agora: edenvirt stop x --force`.
- **Causa raiz:** o `stop` envia um pedido ACPI e o sistema convidado o ignora (sem sistema
  instalado, sem serviço ACPI, travado ou ainda inicializando).
  Num Linux com ambiente gráfico, a área de trabalho assume o botão de energia e pode só abrir um
  aviso ou não fazer nada.
- **Ação corretiva:** desligue pelo próprio sistema da VM (`sudo poweroff`) e repita. Se não for
  possível, use `edenvirt stop x --force`, que encerra o QEMU e pode perder dados não gravados.
- **Prevenção:** instale `acpid` (ou equivalente) no sistema convidado. Se a VM não precisa de tela
  gráfica, deixe-a em modo texto, em que o `stop` funciona: `sudo systemctl set-default
  multi-user.target` e reinicie (para voltar: `graphical.target`).

## VM em erro depois de voltar para a 1.6.2

- **Sintoma:** `edenvirt list` mostra a VM com `erro: ... campos desconhecidos em VM: uuid`.
- **Causa raiz:** a VM foi criada, clonada ou importada na 1.7.0 ou mais nova, que grava o campo
  `uuid`. A 1.6.2 não conhece esse campo e recusa o arquivo. O disco está intacto.
- **Ação corretiva:** atualize de novo para a 1.7.0. Para ficar na 1.6.2, guarde uma cópia do arquivo
  e apague só a linha `uuid`:
  ```bash
  cd ~/.config/edenvirt/vms
  cp -a NOME.toml ~/NOME.toml.1.7
  sed -i '/^uuid = /d' NOME.toml
  ```
  Ao atualizar outra vez, devolva a linha `uuid` da cópia com a VM desligada: sem ela, o sistema
  convidado vê outro identificador de máquina, e um Windows pode pedir nova ativação.
- **Prevenção:** antes de voltar de versão, exporte as VMs importantes ou copie a pasta
  `~/.config/edenvirt/vms`.

## Console gráfico não abre

- **Sintoma:** `remote-viewer não encontrado` ou `sem ambiente gráfico nesta sessão`.
- **Causa raiz:** falta o pacote `virt-viewer`, ou a sessão (por exemplo SSH sem encaminhamento
  de tela) não tem `DISPLAY` nem `WAYLAND_DISPLAY`.
- **Ação corretiva:** `sudo apt-get install -y virt-viewer`, ou use o console serial:
  `edenvirt console NOME --serial` (precisa do `socat`).
- **Prevenção:** o `install.sh` instala o `virt-viewer`.

## Teclado sem resposta no console gráfico

- **Sintoma:** a imagem da VM aparece e o mouse pode funcionar, mas nada do que você digita chega a
  ela.
- **Causa raiz:** provável, não confirmada: a janela do visualizador (`remote-viewer`) perdeu a
  captura do teclado. A VM continua funcionando.
- **Ação corretiva:** feche a janela e rode `edenvirt console NOME` de novo. Fechar a janela não
  desliga a VM.
- **Prevenção:** clique dentro da tela da VM antes de digitar.

## Instalação do Windows cai no UEFI Shell

- **Sintoma:** com a ISO do Windows, a VM abre o `UEFI Interactive Shell` em vez do instalador.
- **Causa raiz:** o DVD mostra "Press any key to boot from CD or DVD" por poucos segundos. Sem tecla,
  o firmware desiste do DVD.
- **Ação corretiva:** no shell, digite `exit`. No menu do firmware, entre em **Boot Manager**,
  escolha o **DVD-ROM** e aperte Enter várias vezes, até o instalador começar.
- **Prevenção:** abra o console logo após o `start`, clique na tela e aperte Enter quando a mensagem
  aparecer. No EdenVirt para Windows, veja também [windows.md](windows.md#solução-de-problemas).

## Console serial da GUI sem resposta

- **Sintoma:** a janela do **Console serial** diz "Sem resposta do console" ou "Desconectado".
- **Causa raiz:** o QEMU aceita um cliente serial por vez; `edenvirt console NOME --serial` (ou
  outra janela) pode estar conectado. A VM também pode simplesmente não escrever na serial
  (Linux sem `console=ttyS0`), ou ter desligado.
- **Ação corretiva:** feche o outro console (`Ctrl+]` no terminal), feche e abra a janela de
  novo. Para um Linux, acrescente `console=ttyS0,115200` à linha do kernel.
- **Prevenção:** use só um console serial por VM.

## A GUI avisa que falta o pacote pyte

- **Sintoma:** "o console serial da GUI precisa do pacote pyte".
- **Causa raiz:** a GUI foi instalada antes da 0.8.0 e o `pyte` não estava no ambiente virtual.
- **Ação corretiva:** `./install.sh --gui` de novo e reabra a GUI.
- **Prevenção:** depois de um `git pull`, rode o `install.sh` (veja [uso-gui.md](uso-gui.md)).

## O console serial não sai com a tecla de saída

- **Sintoma:** `edenvirt console NOME --serial` não encerra ao apertar a tecla de saída (`Ctrl+Q`
  por padrão; `Ctrl+]` e `Ctrl+\` nas versões anteriores à 1.0.0).
- **Causa raiz:** o terminal ou o layout do teclado não envia o caractere. `Ctrl+]` e `Ctrl+\`
  não chegam no teclado ABNT2 pelo Windows Terminal; letras chegam. Também pode ser a sua
  sessão estar com outra tecla definida em `EDENVIRT_ESCAPE`.
- **Ação corretiva:** de outra aba, encerre só o cliente do console
  (`pkill -f "socat.*serial.sock"`); a VM segue ligada. Depois use outra letra:
  `edenvirt console NOME --serial --escape ctrl-o`.
- **Prevenção:** defina `EDENVIRT_ESCAPE=ctrl-o` no `~/.profile` se `Ctrl+Q` conflitar.

## Criar VM recusado: já existe um disco

- **Sintoma:** `já existe um disco em ...; remova-o ou escolha outro nome`.
- **Causa raiz:** uma VM com esse nome foi apagada sem `--disk`, e o disco antigo ficou.
  A criação recusa para não reaproveitar dados antigos sem você pedir.
- **Ação corretiva:** escolha outro nome, ou apague o disco antigo conferindo o caminho:
  `rm -r ~/.local/share/edenvirt/vms/<nome>`.
- **Prevenção:** use `edenvirt delete NOME --disk` quando não precisar mais do disco.

## A GUI não abre: PySide6 ausente

- **Sintoma:** `edenvirt-gui: PySide6 não está instalado`.
- **Causa raiz:** o `install.sh` foi rodado sem `--gui`, então o PySide6 não entrou no ambiente
  virtual.
- **Ação corretiva:** `./install.sh --gui`.
- **Prevenção:** use `--gui` em toda instalação que precise da interface gráfica.

## A GUI não abre: plugin xcb do Qt

- **Sintoma:** `Could not load the Qt platform plugin "xcb"` (ou `xcb-cursor0`) ao rodar
  `edenvirt-gui`.
- **Causa raiz:** falta uma biblioteca do sistema que o Qt usa. A mais comum é `libxcb-cursor0`.
- **Ação corretiva:** `./install.sh --gui` instala a lista conhecida. Se a mensagem citar outro
  nome, instale o pacote correspondente com `sudo apt-get install` e relate numa issue.
- **Prevenção:** instale com `./install.sh --gui`.

## A GUI mostra "Daemon indisponível"

- **Sintoma:** a barra de status mostra "Daemon indisponível: ..." e a lista não atualiza.
- **Causa raiz:** o `edenvirtd` parou ou não subiu (as VMs continuam ligadas).
- **Ação corretiva:** a GUI tenta subir o daemon de novo a cada poucos segundos. Se persistir,
  veja `~/.local/state/edenvirt/edenvirtd.out` e a seção "O daemon não está em execução".
- **Prevenção:** não desative o início automático (`EDENVIRT_NO_AUTOSTART`) em quem usa a GUI.

## Importar: arquivo recusado

- **Sintoma:** `edenvirt import` responde "arquivo .evm inválido", "não confere com o manifesto",
  "depende de outro arquivo (backing)" ou "formato .evm versão N não suportado".
- **Causa raiz:** o arquivo está corrompido (download cortado), foi alterado, não foi gerado pelo
  EdenVirt, traz um disco que apontaria para outros arquivos do computador, ou vem de uma versão
  mais nova do formato.
- **Ação corretiva:** baixe ou copie o arquivo de novo e compare o tamanho com o original; para a
  versão do formato, atualize o EdenVirt. Um disco com backing ou arquivo de dados externo é
  recusado de propósito: peça ao autor para exportar de novo com `edenvirt export`.
- **Prevenção:** exporte sempre pelo `edenvirt export` e confira o tamanho do arquivo depois de
  copiar para outro computador.

## Exportar: sem espaço ou demora

- **Sintoma:** `edenvirt export` demora ou falha com erro do `qemu-img`.
- **Causa raiz:** a exportação copia e compacta o disco inteiro na pasta de destino, então precisa
  de espaço livre para o arquivo e de tempo proporcional ao disco.
- **Ação corretiva:** confira o espaço com `df -h PASTA`, escolha outra pasta e rode de novo. Se
  falhar, não sobra arquivo pela metade.
- **Prevenção:** exporte para um disco com espaço sobrando (pelo menos o tamanho usado pela VM).

## Rede host-only: a VM não liga

- **Sintoma:** `a rede host-only 'lab' não existe`, `não tem taps do seu usuário` ou
  `todos os N taps da rede host-only 'lab' estão em uso`.
- **Causa raiz:** a rede nunca foi criada neste computador (ou sumiu depois de reiniciar sem a
  `edenvirt-net.service`), foi criada para outro usuário, ou há mais VMs ligadas na rede do que
  taps reservados.
- **Ação corretiva:**
  ```bash
  sudo edenvirt-net hostonly list
  sudo edenvirt-net hostonly create lab
  sudo edenvirt-net hostonly create lab --taps 12
  ```
  O primeiro mostra o estado, o segundo cria a rede (use o seu usuário com `--user` se rodar como
  outro) e o terceiro aumenta a reserva de taps sem mexer no resto. Se a rede some após reiniciar:
  `sudo systemctl enable --now edenvirt-net.service`.
- **Prevenção:** crie a rede com `--taps` maior do que o número de VMs que ligam ao mesmo tempo
  e instale a unidade com `./install.sh --net`.

## Rede host-only: a VM não fala com o computador

- **Sintoma:** a VM liga, mas `ping` para o computador não responde.
- **Causa raiz:** não há DHCP, então a VM precisa de IP fixo na mesma sub-rede do computador na
  bridge. Outra causa comum é um firewall do computador bloqueando a bridge `ho-NOME`.
- **Ação corretiva:** veja o IP do computador com `ip -br addr show ho-lab`, configure um IP livre
  da mesma sub-rede dentro da VM (por exemplo `10.99.0.10/24`) e teste `ping 10.99.0.1` de dentro
  da VM. Se continuar sem resposta, libere a interface `ho-lab` no firewall do computador.
- **Prevenção:** anote a sub-rede de cada rede (`sudo edenvirt-net hostonly list`) e use uma por
  laboratório.

## A importação do .evm é recusada

- **Sintoma:** "item esparso não é aceito" ou "sem espaço livre para importar".
- **Causa raiz:** o arquivo foi refeito com `tar -S` (esparso), ou o conteúdo, mais 256 MiB de
  folga, não cabe no volume das VMs.
- **Ação corretiva:** exporte de novo pelo EdenVirt (`edenvirt export`) ou libere espaço.
- **Prevenção:** não remonte o `.evm` à mão e importe só arquivos de origem confiável.
