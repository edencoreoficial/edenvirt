# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e
versionamento [SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

## [0.3.0] - 2026-12-15

Testada em VM de lab Debian 13 com KVM real, sessão XFCE por `xrdp` (detalhes em "Validado no lab").
Limites desta versão: console gráfico só pelo `remote-viewer`, sem console serial, sem edição de
VM existente. O exemplo de unidade systemd do daemon continua sem validação no lab.

### Adicionado
- Interface gráfica `edenvm-gui` (PySide6), cliente do mesmo daemon da CLI: lista de VMs
  atualizada sozinha, formulário único "Nova VM" com validação ao digitar, iniciar, desligar,
  forçar desligamento (com confirmação), pausar, retomar, apagar (disco só com confirmação digitando
  o nome), detalhes e snapshots (criar, restaurar, apagar, com a VM parada) e o botão "Mostrar", que
  abre o `remote-viewer`.
- `./install.sh --gui`: instala o PySide6 no ambiente virtual e as bibliotecas do sistema do Qt, e
  cria o comando `edenvm-gui`. Sem a opção, nada muda para quem usa só a CLI.
- Extra `gui` no `pyproject.toml` (`PySide6-Essentials`) e comando `edenvm-gui`, que avisa com
  clareza se o PySide6 não estiver instalado.
- Documentação: `docs/uso-gui.md` e `docs/roteiro-teste-lab-0.3.md`.
- A barra de status avisa quando o daemon em execução é de outra versão que a GUI (acontece
  depois de atualizar o código sem reiniciar o daemon) e mostra o comando para trocá-lo.
- `Ctrl+C` e `SIGTERM` no terminal fecham a janela de forma limpa (antes o `Ctrl+C` não fazia
  nada e o `Ctrl+Z` deixava a janela congelada).
- O aviso do portal GNOME do Qt, inofensivo em XFCE e outros desktops, deixou de poluir o terminal.
- O aviso de desligamento ignorado não repete mais a recomendação de forçar.

### Segurança
- A GUI roda sem root e se recusa a rodar como root ou sem ambiente gráfico.
- O `remote-viewer` só é aberto se o caminho do socket SPICE informado pelo daemon for absoluto,
  tiver só caracteres seguros e ficar dentro do diretório de runtime do usuário (links simbólicos
  são resolvidos antes de conferir).
- Erros inesperados nas chamadas ao daemon viram uma mensagem genérica na tela; o detalhe fica só
  no log da aplicação.

### Validado no lab
Debian 13 com KVM real, sessão XFCE por `xrdp`: instalação com `--gui` duas vezes, 249 testes,
`ruff` e `shellcheck` (254 testes após os ajustes da revisão); criar VM, detalhes, iniciar, pausar e retomar; console gráfico
(`edenvm console` e botão "Mostrar", com teclado e a VM seguindo ligada ao fechar o
`remote-viewer`); desligar com o shell do UEFI ignorando o ACPI (aviso e janela responsiva);
forçar desligamento (com a pergunta de confirmação); snapshots (criar, restaurar, apagar, e bloqueio com a VM ligada); daemon
morto com a VM em execução (o QEMU segue vivo e a janela segue funcionando); apagar sem e com
disco (o botão só habilita depois de digitar o nome); `Ctrl+C` fechando a janela sem erro, barra
de status sem aviso de versão e terminal sem a linha `qt.qpa.theme.gnome`.

## [0.2.1] - 2026-12-15

Testado em lab (Debian 13, KVM real): `--escape 'ctrl-\'` e `EDENVM_ESCAPE=ctrl-q` saem do console; `ctrl-[` é recusado.

### Adicionado
- `edenvm console --serial --escape TECLA` e variável `EDENVM_ESCAPE`: escolhem a tecla de saída
  do console serial (`ctrl-]` continua o padrão). Resolve terminais e teclados em que o `Ctrl+]`
  não chega à VM, como ABNT2 no Windows Terminal.
- Entrada em `docs/solucao-de-problemas.md` e passo 4.2 no roteiro de lab da 0.2.0.

## [0.2.0] - 2026-12-15

Testada em VM de lab Debian 13 com KVM real: instalação idempotente, 164 testes, ruff,
shellcheck, teste de fumaça da CLI, testes de falha (daemon morto com a VM ligada, segunda
instância, outro usuário no socket, mensagens malformadas, bridge inexistente, apagar VM ligada,
desligamento ignorado, daemon como root), permissões e console serial. Não validados no lab:
console gráfico no `remote-viewer` e o exemplo de unidade systemd.

### Adicionado
- Daemon `edenvmd`: API em socket Unix modo 600 (JSON por linha), com conferência do UID do
  cliente, limite de tamanho de mensagem e de conexões, instância única por usuário e
  encerramento limpo em SIGTERM e SIGINT. Parar o daemon não para as VMs.
- Serviço de VMs com trava por VM: criar, listar, mostrar, apagar (disco só com pedido
  explícito), iniciar, desligar, pausar, retomar, console e snapshots.
- Cliente do daemon, com início automático em segundo plano (desative com
  `EDENVM_NO_AUTOSTART=1`) e recusa de socket que não pertence ao usuário.
- CLI `edenvm`: `list`, `show`, `create`, `delete`, `start`, `stop`, `pause`, `resume`,
  `status`, `snapshot` e `console` (SPICE no `remote-viewer` ou serial com `socat`), com
  `--json` onde faz sentido.
- `install.sh` cria os links `edenvm` e `edenvmd` em `~/.local/bin` sem sobrescrever
  arquivos do usuário.
- Documentação: `docs/uso-cli.md`, `docs/api-daemon.md`, entradas novas em
  `docs/solucao-de-problemas.md` e roteiro `docs/roteiro-teste-lab-0.2.md`.
- `scripts/lab_cli_smoke.sh`: teste de fumaça da CLI com KVM real.
- Variável `EDENVM_ACCEL` para escolher a aceleração do daemon (`kvm` ou `tcg`).

## [0.1.0] - 2026-12-15

Testada em VM de lab Debian 13 com KVM real (instalação, 95 testes, ruff, shellcheck, smoke
completo, falhas e checklist de segurança).

### Adicionado
- Núcleo: modelos validados (`VMConfig`, `DiskConfig`, `NetworkConfig`), validação de
  nomes, caminhos, MAC, interfaces e limites de recursos.
- Persistência em TOML com gravação atômica, permissão 600, backup automático e rollback.
- Log em arquivo com permissão 600, sem dados sensíveis.
- Backend: montagem da linha de comando do QEMU (UEFI, virtio, NVMe e e1000e para
  Windows, NAT e bridge, SPICE e serial em socket Unix, sandbox seccomp).
- Cliente QMP com timeout e tratamento de eventos.
- Disco qcow2 e snapshots offline via `qemu-img`.
- Ciclo de vida idempotente: iniciar, consultar, pausar, retomar e desligar. O QEMU sobe
  em sessão própria, com log em arquivo e limpeza de pidfile e sockets após falha.
- `install.sh` idempotente para Debian e Ubuntu.
- Roteiro de teste em VM de lab e guia de solução de problemas.
- README: roadmap com áreas onde ajudar e seção "Como contribuir".
