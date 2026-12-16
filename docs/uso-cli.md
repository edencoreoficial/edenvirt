# Uso da CLI

A CLI `edenvm` fala com o daemon `edenvmd`. Você não precisa iniciar o daemon: na primeira
chamada a CLI sobe o daemon em segundo plano. Os dois rodam como o seu usuário, sem root.

Analogia: o daemon é o gerente da recepção e a CLI é o balcão. Você pede no balcão, o
gerente faz. Se o gerente sair, as VMs continuam ligadas (cada uma é um processo próprio) e
um novo gerente assume na próxima chamada.

## Criar e ligar uma VM

```bash
edenvm create debian13 --os linux --memory 2048 --cpus 2 --disk 20 --iso ~/isos/debian-13.iso
edenvm start debian13
edenvm console debian13
```

Padrões: Linux, 2048 MB, 2 CPUs, disco de 20 GB, UEFI, rede NAT. Use `--bios` para BIOS e
`--network tap --tap NOME` para rede de laboratório (veja [rede-tap.md](rede-tap.md); `edenvm net`
lista os seus taps).

O disco é criado na primeira vez que a VM liga, em
`~/.local/share/edenvm-manager/vms/<nome>/disk.qcow2`.

## Comandos

| Comando | O que faz |
|---|---|
| `edenvm list [--json]` | Lista as VMs e o estado de cada uma. |
| `edenvm show NOME [--json]` | Mostra a configuração completa. |
| `edenvm create NOME [opções]` | Cria a VM (só a configuração; o disco nasce no primeiro `start`). |
| `edenvm start NOME` | Liga. Se já estiver ligada, avisa e não faz nada. |
| `edenvm stop NOME [--timeout S] [--force]` | Pede desligamento ao sistema (ACPI). Com `--force`, encerra o QEMU se o sistema não desligar no prazo. |
| `edenvm pause NOME` / `resume NOME` | Pausa e retoma. |
| `edenvm status NOME [--json]` | Mostra o estado. |
| `edenvm snapshot list\|create\|apply\|delete NOME [SNAPSHOT]` | Snapshots, com a VM desligada. |
| `edenvm console NOME [--serial]` | Abre o console SPICE no `remote-viewer`, ou o serial no terminal. |
| `edenvm delete NOME [--disk] [--yes]` | Apaga a VM. O disco só é apagado com `--disk`, e pede que você digite o nome da VM (ou use `--yes`). |

Códigos de saída: `0` sucesso, `1` erro (a mensagem vai para a saída de erro), `2` uso
incorreto dos argumentos. A opção `--json` existe para scripts.

## Console

- **Gráfico:** `edenvm console NOME` abre o `remote-viewer` (pacote `virt-viewer`) e exige
  uma sessão com tela. Em servidor sem interface, a CLI avisa e sugere `--serial`.
- **Serial:** `edenvm console NOME --serial` usa o `socat` no próprio terminal. Para sair,
  aperte `Ctrl+]`. Só mostra algo se o sistema da VM escrever na porta serial (uma VM sem
  sistema instalado mostra o menu do firmware UEFI).
- **Outra tecla de saída:** em alguns teclados e terminais (por exemplo ABNT2 no Windows
  Terminal) o `Ctrl+]` não chega à VM. Escolha outra com `--escape`:
  `edenvm console NOME --serial --escape 'ctrl-\'`. Aceita `ctrl-]`, `ctrl-\`, `ctrl-^`,
  `ctrl-_` e `ctrl-<letra>`. Para fixar a escolha, defina `EDENVM_ESCAPE` no seu
  `~/.profile`. Evite letras que o sistema da VM usa (como `ctrl-c`).

## O daemon

```bash
edenvmd --help
```

- Sobe sozinho na primeira chamada da CLI. A saída de erro de uma inicialização que falhou
  fica em `~/.local/state/edenvm-manager/edenvmd.out`.
- Para desativar o início automático (por exemplo, com o daemon sob systemd), defina
  `EDENVM_NO_AUTOSTART=1`.
- Aceleração: padrão `kvm`. Em máquina sem KVM, `EDENVM_ACCEL=tcg` (muito lento, só para
  testes).
- Encerrar: `pkill -TERM -u "$USER" -f 'edenvm_manager.daemon|bin/edenvmd'`. As VMs seguem
  ligadas.

### Daemon sob systemd (opcional)

Por padrão o systemd encerra **todos** os processos do serviço ao pará-lo, e isso incluiria
os QEMU das suas VMs. Por isso o exemplo usa `KillMode=process`: só o daemon é encerrado e as
VMs seguem ligadas. Validado no lab (Debian 13, KVM real): com a VM ligada, `stop`, `start`,
`restart` e `kill -9` no daemon mantiveram o mesmo processo QEMU; o `Restart=on-failure` sobe um
daemon novo depois do `kill -9`.

Efeito esperado: com o serviço parado, o `systemctl --user status edenvmd` ainda lista os QEMU
em execução no grupo do serviço. É assim que o `KillMode=process` funciona, não é erro.

Arquivo `~/.config/systemd/user/edenvmd.service`:

```ini
[Unit]
Description=Daemon do edenvm-manager

[Service]
ExecStart=%h/.local/bin/edenvmd
Restart=on-failure
# Só o daemon é encerrado ao parar o serviço; as VMs (QEMU) continuam ligadas.
KillMode=process
# Com o systemd cuidando do daemon, a CLI não precisa iniciá-lo.
Environment=EDENVM_NO_AUTOSTART=1

[Install]
WantedBy=default.target
```

```bash
systemctl --user daemon-reload
systemctl --user enable --now edenvmd
```

Fora do serviço, a CLI não conhece o `EDENVM_NO_AUTOSTART` da unidade: com o serviço parado, um
`edenvm` digitado no terminal sobe um daemon próprio, fora do systemd. Para evitar, exporte
`EDENVM_NO_AUTOSTART=1` também no seu shell, ou deixe o serviço sempre ligado.

Aviso: ao encerrar a última sessão do usuário, o systemd de usuário para e leva junto os
processos dele, VMs incluídas. Para as VMs sobreviverem ao logout, use
`loginctl enable-linger "$USER"`. É uma decisão sua, porque mantém serviços do usuário
rodando sem sessão aberta.
