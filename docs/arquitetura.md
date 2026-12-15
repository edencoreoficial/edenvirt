# Arquitetura

## Visão geral

```
GUI (PySide6)  ─┐
                ├─►  edenvmd (daemon, socket Unix 600)  ─►  backend  ─►  QEMU/KVM
CLI (edenvm)   ─┘                                             │
                                                              └─►  QMP, qemu-img
```

A GUI e a CLI são clientes do mesmo daemon. O núcleo funciona sem tela, o que permite
testar e automatizar em servidor. Nesta versão (0.1.0) existem `core` e `backend`.

## Módulos

| Módulo | Responsabilidade |
|---|---|
| `core/validation.py` | Valida nome, caminho, MAC, interface, limites. Toda entrada passa por aqui. |
| `core/models.py` | `VMConfig`, `DiskConfig`, `NetworkConfig`. Objeto existente é objeto válido. |
| `core/store.py` | TOML em `~/.config/edenvm-manager/vms/`, gravação atômica, backup e rollback. |
| `core/log.py` | Log em `~/.local/state/edenvm-manager/`, modo 600, sem dados sensíveis. |
| `backend/qemu.py` | Monta a lista de argumentos do QEMU. Nunca usa shell. |
| `backend/qmp.py` | Cliente do QMP por socket Unix, com timeout. |
| `backend/disk.py` | `qemu-img`: criar disco e snapshots offline. |
| `backend/runtime.py` | Iniciar, consultar, pausar, retomar e desligar. Idempotente. |
| `backend/layout.py` | Caminhos de sockets, pidfile e variáveis UEFI de cada VM. |

## Fluxo de início de uma VM

1. A config é validada e lida do TOML.
2. `runtime.start` confirma acesso a `/dev/kvm` e que a VM não está ligada.
3. `prepare` cria os diretórios (modo 700), copia as variáveis UEFI e cria o disco se faltar.
4. `build_command` gera a lista de argumentos.
5. O QEMU sobe em segundo plano, em sessão própria, com `-pidfile` e o log em
   `qemu.log` na pasta de runtime. Ele sobrevive ao processo que o iniciou.
6. O backend espera o QMP responder. Se o QEMU morrer antes, devolve o fim do log como
   erro e limpa pidfile e sockets velhos.

## Decisões

- **QEMU/KVM como motor.** Reescrever um hypervisor não compensa: o KVM já está no kernel.
- **Console no MVP:** botão "Mostrar" abre o `remote-viewer` no socket SPICE. Console
  embutido na janela fica para a 0.2.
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
