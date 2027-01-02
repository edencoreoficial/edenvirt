# Uso da CLI

A CLI `edenvirt` fala com o daemon `edenvirtd`. Você não precisa iniciar o daemon: na primeira
chamada a CLI sobe o daemon em segundo plano. Os dois rodam como o seu usuário, sem root.

Analogia: o daemon é o gerente da recepção e a CLI é o balcão. Você pede no balcão, o
gerente faz. Se o gerente sair, as VMs continuam ligadas (cada uma é um processo próprio) e
um novo gerente assume na próxima chamada.

## Criar e ligar uma VM

```bash
edenvirt create debian13 --os linux --memory 2048 --cpus 2 --disk 20 --iso ~/isos/debian-13.iso
edenvirt start debian13
edenvirt console debian13
```

Padrões: Linux, 2048 MB, 2 CPUs, disco de 20 GB, UEFI, rede NAT. Use `--bios` para BIOS e
`--network tap --tap NOME` para rede de laboratório (veja [rede-tap.md](rede-tap.md); `edenvirt net`
lista os seus taps) e `--hostonly REDE` para uma rede só entre o computador e as VMs (veja
[rede-hostonly.md](rede-hostonly.md); `edenvirt net --hostonly` lista as suas redes).

O disco é criado na primeira vez que a VM liga, em
`~/.local/share/edenvirt/vms/<nome>/disk.qcow2`.

## Comandos

| Comando | O que faz |
|---|---|
| `edenvirt list [--json]` | Lista as VMs e o estado de cada uma. |
| `edenvirt show NOME [--json]` | Mostra a configuração completa. |
| `edenvirt create NOME [opções]` | Cria a VM (só a configuração; o disco nasce no primeiro `start`). |
| `edenvirt start NOME` | Liga. Se já estiver ligada, avisa e não faz nada. |
| `edenvirt stop NOME [--timeout S] [--force]` | Pede desligamento ao sistema (ACPI). Com `--force`, encerra o QEMU se o sistema não desligar no prazo. |
| `edenvirt pause NOME` / `resume NOME` | Pausa e retoma. |
| `edenvirt status NOME [--json]` | Mostra o estado. |
| `edenvirt rename NOME NOVO_NOME` | Renomeia uma VM desligada (move a pasta e o disco). |
| `edenvirt clone NOME NOVO_NOME` | Copia uma VM desligada para uma VM nova e independente. Veja [clonar.md](clonar.md). |
| `edenvirt export NOME ARQUIVO.evm [--force]` | Exporta uma VM desligada (configuração, disco e UEFI) para um arquivo. |
| `edenvirt import ARQUIVO.evm [--name NOME]` | Cria uma VM a partir de um arquivo `.evm`. Veja [exportar-importar.md](exportar-importar.md). |
| `edenvirt edit NOME [opções]` | Altera uma VM desligada (memória, CPUs, ISO, rede, aumento de disco). Veja "Editar uma VM". |
| `edenvirt snapshot list\|create\|apply\|delete NOME [SNAPSHOT]` | Snapshots, com a VM desligada. |
| `edenvirt net [--hostonly]` | Lista os seus taps, ou as suas redes host-only com `--hostonly`. |
| `edenvirt network list|create|delete [REDE]` | Redes internas, só entre VMs, sem root. Veja [redes-internas.md](redes-internas.md). |
| `edenvirt console NOME [--serial]` | Abre o console SPICE no `remote-viewer`, ou o serial no terminal. |
| `edenvirt delete NOME [--disk] [--yes]` | Apaga a VM. O disco só é apagado com `--disk`, e pede que você digite o nome da VM (ou use `--yes`). |

Códigos de saída: `0` sucesso, `1` erro (a mensagem vai para a saída de erro), `2` uso
incorreto dos argumentos. A opção `--json` existe para scripts.

## Editar uma VM

A VM precisa estar desligada. Só o que você informa muda; o resto fica como está.

```bash
edenvirt edit debian13 --memory 4096 --cpus 4
edenvirt edit debian13 --iso ~/isos/debian-13.iso      # monta ou troca a ISO
edenvirt edit debian13 --no-iso                        # ejeta
edenvirt edit debian13 --network tap --tap tap-lab     # --tap sozinho já implica o modo tap
edenvirt edit debian13 --hostonly lab                  # rede host-only (implica o modo hostonly)
edenvirt edit debian13 --network nat
edenvirt edit debian13 --internal lab1                 # segunda placa em uma rede interna
edenvirt edit debian13 --no-internal                   # remove a placa interna
edenvirt edit win10 --cpu-compat                       # CPU sem XSAVE (veja docs/windows.md)
edenvirt edit win10 --no-cpu-compat                    # volta à CPU padrão
edenvirt edit debian13 --disk-size 40                  # só aumenta; pede confirmação
edenvirt edit debian13 --undo                          # volta à configuração anterior
```

Saída de exemplo:

```text
VM 'debian13' atualizada:
  Memória: 2048 MB -> 4096 MB
  CPUs: 2 -> 4
```

Regras e cuidados:

- Repetir o mesmo valor não altera nada ("nada a alterar"), então o comando é idempotente.
- **Disco:** só aumenta, porque reduzir apagaria dados. Aumentar pergunta "Digite 'sim'"; em
  script, use `--yes`. Depois do aumento, estenda a partição e o sistema de arquivos dentro da VM.
  Com snapshots, o aumento funciona, mas restaurar um snapshot antigo devolve o disco ao tamanho
  de quando ele foi criado.
- **Rede:** o tap é conferido na hora (precisa existir e ser seu). `--tap` só vale no modo tap.
  O modo `bridge` é recusado; use `tap`. `--hostonly` precisa de uma rede existente com ao menos
  um tap seu (`sudo edenvirt-net hostonly create NOME`).
- **Rede interna:** a rede precisa existir (`edenvirt network create`). `--network none` só vale
  com uma rede interna. Veja [redes-internas.md](redes-internas.md).
- **Sistema e firmware** não mudam por aqui: crie outra VM.
- **Desfazer:** `--undo` restaura a configuração anterior (a edição guarda um backup). Não pode
  ser combinado com outras opções e não reduz um disco já aumentado.
- Sem nenhuma opção, o comando recusa e mostra a ajuda.

## Renomear uma VM

```bash
edenvirt rename debian13 debian13-lab
```

A VM precisa estar desligada. O comando move a pasta de dados
(`~/.local/share/edenvirt/vms/NOME` para `.../NOVO_NOME`, com o disco e o firmware UEFI) e
atualiza a configuração. O MAC, os snapshots e os demais campos continuam iguais.

- O nome novo segue a regra da criação (1 a 32 caracteres entre a-z, 0-9, `-` e `_`) e não pode
  ser de outra VM nem de uma pasta de dados que já exista.
- Se algo falhar no meio, a pasta volta ao lugar e nada é alterado.
- Disco em caminho personalizado (fora da pasta padrão) não é movido: a VM é renomeada e o disco
  continua onde está.
- `edenvirt edit NOME --undo` não acompanha o nome novo: o backup da edição é do nome antigo.

## Console

- **Gráfico:** `edenvirt console NOME` abre o `remote-viewer` (pacote `virt-viewer`) e exige
  uma sessão com tela. Em servidor sem interface, a CLI avisa e sugere `--serial`.
- **Serial:** `edenvirt console NOME --serial` usa o `socat` no próprio terminal. Para sair,
  aperte `Ctrl+Q`. Só mostra algo se o sistema da VM escrever na porta serial (uma VM sem
  sistema instalado mostra o menu do firmware UEFI).
- **Na GUI**, o botão **Console serial** faz o mesmo sem terminal e sem tecla de saída
  ([uso-gui.md](uso-gui.md)).
- **Outra tecla de saída:** o padrão é `Ctrl+Q`, uma letra que chega em qualquer layout de
  teclado. Se o seu sistema da VM usa `Ctrl+Q`, escolha outra com `--escape`:
  `edenvirt console NOME --serial --escape ctrl-o`. Aceita `ctrl-]`, `ctrl-\`, `ctrl-^`,
  `ctrl-_` e `ctrl-<letra>` (`ctrl-]` e `ctrl-\` não chegam no teclado ABNT2). Para fixar a
  escolha, defina `EDENVIRT_ESCAPE` no seu `~/.profile`. Evite letras que o sistema da VM usa
  (como `ctrl-c`).

## O daemon

```bash
edenvirtd --help
```

- Sobe sozinho na primeira chamada da CLI. A saída de erro de uma inicialização que falhou
  fica em `~/.local/state/edenvirt/edenvirtd.out`.
- Para desativar o início automático (por exemplo, com o daemon sob systemd), defina
  `EDENVIRT_NO_AUTOSTART=1`.
- Aceleração: padrão `kvm`. Em máquina sem KVM, `EDENVIRT_ACCEL=tcg` (muito lento, só para
  testes).
- Encerrar: `pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'`. As VMs seguem
  ligadas.

### Daemon sob systemd (opcional)

Por padrão o systemd encerra **todos** os processos do serviço ao pará-lo, e isso incluiria
os QEMU das suas VMs. Por isso o exemplo usa `KillMode=process`: só o daemon é encerrado e as
VMs seguem ligadas. Validado no lab (Debian 13, KVM real): com a VM ligada, `stop`, `start`,
`restart` e `kill -9` no daemon mantiveram o mesmo processo QEMU; o `Restart=on-failure` sobe um
daemon novo depois do `kill -9`.

Efeito esperado: com o serviço parado, o `systemctl --user status edenvirtd` ainda lista os QEMU
em execução no grupo do serviço. É assim que o `KillMode=process` funciona, não é erro.

Arquivo `~/.config/systemd/user/edenvirtd.service`:

```ini
[Unit]
Description=Daemon do edenvirt

[Service]
ExecStart=%h/.local/bin/edenvirtd
Restart=on-failure
# Só o daemon é encerrado ao parar o serviço; as VMs (QEMU) continuam ligadas.
KillMode=process
# Com o systemd cuidando do daemon, a CLI não precisa iniciá-lo.
Environment=EDENVIRT_NO_AUTOSTART=1

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now edenvirtd
```

Fora do serviço, a CLI não conhece o `EDENVIRT_NO_AUTOSTART` da unidade: com o serviço parado, um
`edenvirt` digitado no terminal sobe um daemon próprio, fora do systemd. Para evitar, exporte
`EDENVIRT_NO_AUTOSTART=1` também no seu shell, ou deixe o serviço sempre ligado.

Aviso: ao encerrar a última sessão do usuário, o systemd de usuário para e leva junto os
processos dele, VMs incluídas. Para as VMs sobreviverem ao logout, use
`loginctl enable-linger "$USER"`. É uma decisão sua, porque mantém serviços do usuário
rodando sem sessão aberta.
