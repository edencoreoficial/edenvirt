# edenvm-manager

Gerenciador de máquinas virtuais da EdenCore, sobre QEMU/KVM, com interface gráfica
no estilo do VirtualBox. Projeto open source (MIT) para operação real e para uso
didático com os alunos (Core Masters).

> Este README foi escrito com auxílio de inteligência artificial.

## Estado do projeto

Versão **0.1.0 em desenvolvimento**. Já existem o núcleo (modelos, validação e
persistência) e o backend (QEMU, QMP, discos e ciclo de vida). Ainda faltam o daemon
`edenvmd`, a CLI `edenvm` e a GUI, previstos para as próximas etapas.

Esta versão ainda **não passou por teste em VM de lab com KVM real**. Os testes
automatizados cobrem a lógica com um QEMU simulado. Siga o roteiro em
[docs/roteiro-teste-lab.md](docs/roteiro-teste-lab.md) antes de usar.

## O que ele faz

- Cria e valida configurações de VM (nome, CPU, memória, disco qcow2, ISO, rede NAT ou bridge).
- Monta a linha de comando do QEMU com sandbox, sem shell e sem root.
- Inicia, pausa, retoma e desliga VMs, de forma idempotente.
- Controla o QEMU pelo QMP, em socket Unix.
- Cria disco qcow2 e faz snapshots offline.
- Guarda a configuração em TOML com backup automático e rollback.

## Requisitos

- Debian 12/13 ou Ubuntu 22.04+, com virtualização ativa (`/dev/kvm`).
- Python 3.11 ou superior.
- Pacotes: `qemu-system-x86`, `qemu-system-modules-spice`, `qemu-utils`, `ovmf`, `virt-viewer`.
- Usuário no grupo `kvm`.

## Instalação

No terminal da máquina onde as VMs vão rodar:

```bash
git clone https://github.com/edencoreoficial/edenvm-manager.git
cd edenvm-manager
./install.sh
```

O `install.sh` instala os pacotes que faltam (pede `sudo` só para isso), cria um
ambiente virtual em `~/.local/share/edenvm-manager/venv` e instala o projeto nele. Rodar
duas vezes não duplica nada. Ele não adiciona você ao grupo `kvm`: mostra o comando para
você executar.

## Uso (núcleo e backend)

Enquanto a CLI e a GUI não existem, o uso é pela biblioteca Python:

```python
from edenvm_manager.backend import runtime
from edenvm_manager.backend.layout import VMRuntime
from edenvm_manager.backend.qemu import BackendSettings, find_ovmf
from edenvm_manager.core import paths
from edenvm_manager.core.models import VMConfig
from edenvm_manager.core.store import VMStore

settings = BackendSettings(accel="kvm", ovmf=find_ovmf())

vm = VMConfig.create(
    "debian13",
    "linux",
    2048,
    2,
    20,
    data_root=paths.data_dir(),
    iso="/caminho/para/debian-13.iso",
)
VMStore(paths.config_dir()).save(vm)

rt = VMRuntime.for_vm(vm.name, runtime_root=paths.runtime_dir(), data_root=paths.data_dir())
runtime.start(vm, rt, settings)
print(runtime.status(rt))  # running
runtime.stop(rt)  # desligamento ACPI
```

Para ver a tela da VM, abra o console SPICE no `remote-viewer`:

```bash
remote-viewer spice+unix://$XDG_RUNTIME_DIR/edenvm-manager/debian13/spice.sock
```

## Estrutura

```
src/edenvm_manager/
├── core/      modelos, validação, TOML, store com backup, log
├── backend/   comando QEMU, cliente QMP, qemu-img, ciclo de vida
├── daemon/    edenvmd (próxima etapa)
├── cli/       edenvm (próxima etapa)
└── gui/       interface PySide6 (próxima etapa)
```

Detalhes em [docs/arquitetura.md](docs/arquitetura.md).

## Testes e qualidade

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e .
pytest
ruff check .
```

## Segurança

- Tudo roda como usuário comum. O único privilégio é o acesso a `/dev/kvm`.
- O socket QMP dá controle total da VM e fica em diretório `700`.
- Entradas são validadas antes de chegar ao QEMU. Vírgulas em caminhos são rejeitadas.
- Para reportar uma vulnerabilidade, veja [SECURITY.md](SECURITY.md).

## Solução de problemas

Veja [docs/solucao-de-problemas.md](docs/solucao-de-problemas.md).

## Licença

MIT. Veja [LICENSE](LICENSE).
