# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e
versionamento [SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado] (alvo 0.1.0)

Ao lançar, renomeie esta seção para `[0.1.0] - AAAA-MM-DD` depois do teste em VM de lab.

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
