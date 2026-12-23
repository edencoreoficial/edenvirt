# Arquitetura

## Visão geral

```
GUI (PySide6)  ─┐
                ├─►  edenvirtd (daemon, socket Unix 600)  ─►  backend  ─►  QEMU/KVM
CLI (edenvirt)   ─┘                                             │
                                                              └─►  QMP, qemu-img
```

A GUI e a CLI são clientes do mesmo daemon. O núcleo funciona sem tela, o que permite
testar e automatizar em servidor. Existem `core`, `backend`, o daemon `edenvirtd`, a CLI
`edenvirt` e, a partir da 0.3.0, a GUI `edenvirt-gui`.

## Módulos

| Módulo | Responsabilidade |
|---|---|
| `platforms/` | Tudo o que depende do sistema operacional (pastas, trava, autenticação do cliente, processos, QEMU, permissões). `base.py` define o contrato, `linux.py` implementa. |
| `core/validation.py` | Valida nome, caminho, MAC, interface, limites. Toda entrada passa por aqui. |
| `core/models.py` | `VMConfig`, `DiskConfig`, `NetworkConfig`. Objeto existente é objeto válido. |
| `core/store.py` | TOML em `~/.config/edenvirt/vms/`, gravação atômica, backup e rollback. |
| `core/log.py` | Log em `~/.local/state/edenvirt/`, modo 600, sem dados sensíveis. |
| `backend/qemu.py` | Monta a lista de argumentos do QEMU. Nunca usa shell. |
| `backend/qmp.py` | Cliente do QMP por socket Unix, com timeout. |
| `backend/disk.py` | `qemu-img`: criar disco e snapshots offline. |
| `backend/runtime.py` | Iniciar, consultar, pausar, retomar e desligar. Idempotente. |
| `backend/nettap.py` | Lista e confere os taps e as redes host-only do usuário em `/sys/class/net` (somente leitura) e escolhe o tap livre ao ligar uma VM host-only. |
| `backend/layout.py` | Caminhos de sockets, pidfile e variáveis UEFI de cada VM. |
| `daemon/protocol.py` | Formato das mensagens (JSON por linha), limites e códigos de erro. |
| `daemon/service.py` | Operações expostas (criar, iniciar, snapshots...), com validação e trava por VM. Sem código de socket. |
| `daemon/server.py` | Socket Unix modo 600, conferência do UID do cliente, limites de conexão, instância única. |
| `daemon/client.py` | Cliente usado pela CLI e pela GUI; inicia o daemon se preciso. |
| `cli/main.py` | Comandos `edenvirt`. Só formata entrada e saída; a lógica está no daemon. |
| `gui/logic.py` | Regras da GUI sem Qt: ações por estado, validação do formulário, URI do console. Testável sem tela. |
| `gui/backend.py` | Chamadas ao daemon em threads (QThreadPool), com resposta de volta na thread da interface. |
| `gui/models.py`, `gui/dialogs.py` | Modelo da tabela de VMs, diálogos "Editar" e "Apagar". |
| `backend/vmarchive.py` | Arquivo `.evm`: exportar e importar VMs (tar, manifesto, SHA-256, inspeção do disco). |
| `gui/wizard.py` | Assistente "Nova VM" (5 passos); perfis e avisos de host ficam em `gui/logic.py`. |
| `gui/main_window.py` | Janela principal: lista, barra de ações, detalhes e snapshots. |
| `gui/app.py` | Ponto de entrada `edenvirt-gui`: recusa root e falta de tela, importa o Qt só aqui. |

## Fluxo de início de uma VM

1. A config é validada e lida do TOML.
2. `runtime.start` confirma acesso a `/dev/kvm` e que a VM não está ligada.
3. `prepare` cria os diretórios (modo 700), copia as variáveis UEFI e cria o disco se faltar.
4. `build_command` gera a lista de argumentos.
5. O QEMU sobe em segundo plano, em sessão própria, com `-pidfile` e o log em
   `qemu.log` na pasta de runtime. Ele sobrevive ao processo que o iniciou.
6. O backend espera o QMP responder. Se o QEMU morrer antes, devolve o fim do log como
   erro e limpa pidfile e sockets velhos.

## Daemon e CLI

O `VMService` concentra as regras e não conhece sockets, o que o deixa testável direto. O
`DaemonServer` só recebe linhas JSON, chama o serviço e devolve a resposta. A API completa
está em [api-daemon.md](api-daemon.md) e o uso da CLI em [uso-cli.md](uso-cli.md).

O daemon não guarda estado de VM: o estado vem do pidfile e do QMP. Por isso reiniciar o
daemon não afeta as VMs, e a CLI pode subir um novo sem perder nada.

## GUI

A janela nunca chama o daemon na thread da interface: `Backend` roda cada chamada numa thread com
um `Client` novo e devolve o resultado por sinal. A lista é atualizada por um timer (3 s), com
uma chamada por vez, e a seleção é mantida pelo nome da VM. As ações liberadas vêm só do estado
informado pelo daemon (`gui/logic.py`). O daemon continua sendo quem valida e decide.

## Camada de plataforma

A partir da 1.1.0, o código não chama `fcntl`, `/proc`, `SO_PEERCRED`, `os.getuid`, `os.chmod`
nem `start_new_session` diretamente: usa `edenvirt.platforms.current()`. Só `platforms/linux.py`
pode fazer isso, e `tests/test_platforms_static.py` quebra se alguém violar a regra.

O contrato (`platforms/base.py`) tem uma regra de segurança: na dúvida, recusar.
`peer_is_self()` devolve falso quando não consegue identificar o cliente, e o servidor fecha a
conexão. Toda plataforma nova precisa passar em `tests/test_platforms_contract.py`.

Recursos que nem todo sistema tem (`sandbox`, `tap`, `hostonly`) são indicados por
`supports(CAP_...)`; o QEMU só recebe `-sandbox` quando a plataforma o oferece. Windows e macOS
entram nas versões 1.2.0 e 1.5.0, cada uma com a sua implementação.

## Decisões

- **Daemon por usuário, sem root.** Socket modo 600 em diretório 700, com conferência do UID
  do cliente (`SO_PEERCRED`) como terceira camada.
- **Uma instância por usuário**, garantida por `flock` num arquivo de trava; o socket velho
  só é removido depois de obter a trava.
- **Operações serializadas por VM.** Um `Lock` por nome de VM impede dois `start` simultâneos
  e um `delete` durante um `start`. Leituras (`list`, `status`) não esperam.
- **Erros internos não vazam.** O cliente recebe `internal`; o traceback fica no log.
- **Apagar disco é explícito.** `delete` mantém o disco por padrão; com `--disk` só atua no
  diretório fixo da VM e recusa link simbólico.

- **Redes internas por switch em espaço de usuário.** Um processo `edenvirt.backend.switch` por
  rede, separado do daemon (reiniciar o daemon não derruba a rede), sobe com a 1ª VM e sai com a
  última. As VMs conectam por `-netdev stream` num socket Unix 600. Sem root e sem tap; o acesso
  ao host continua sendo o modo tap. Veja [redes-internas.md](redes-internas.md).
- **QEMU/KVM como motor.** Reescrever um hypervisor não compensa: o KVM já está no kernel.
- **Console no MVP:** o comando `edenvirt console` (e, depois, o botão "Mostrar" da GUI) abre
  o `remote-viewer` no socket SPICE. Console embutido na janela fica para depois da GUI.
- **Sem `-daemonize`.** O fork dele é bloqueado pelo sandbox seccomp (`spawn=deny` e
  `elevateprivileges=deny`) e o QEMU morre com SIGSYS. Por isso o runtime inicia o QEMU
  em primeiro plano, numa sessão própria, e mantém o sandbox completo.
- **PID verificado.** O pidfile é conferido contra `/proc/<pid>/cmdline` para não agir
  sobre um PID reaproveitado por outro processo.
- **Snapshots offline.** Com a VM ligada o `qemu-img` falha pelo bloqueio de escrita,
  o que protege o disco. Snapshots a quente ficam para depois.
- **Logs no diretório do usuário**, e não em `/var/log`, porque nada roda como root.
- **Windows:** disco NVMe e placa e1000e para dispensar drivers extras. Windows 11
  exige TPM (swtpm) e Secure Boot, ainda não implementados.
