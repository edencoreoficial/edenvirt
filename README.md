# edenvm-manager

Gerenciador de máquinas virtuais da EdenCore, sobre QEMU/KVM, com interface gráfica
no estilo do VirtualBox. Projeto open source (MIT) para operação real e para uso
didático.

> Este README foi escrito com auxílio de inteligência artificial.

## Estado do projeto

Versão **0.1.0**. Já existem o núcleo (modelos, validação e persistência) e o backend
(QEMU, QMP, discos e ciclo de vida). Ainda faltam o daemon `edenvmd`, a CLI `edenvm` e a
GUI, previstos para as próximas etapas.

Esta versão foi testada em VM de lab Debian 13 com KVM real. O roteiro está em
[docs/roteiro-teste-lab.md](docs/roteiro-teste-lab.md) e você pode repeti-lo no seu ambiente.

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

## Roadmap e onde ajudar

O projeto está no começo e há trabalho de vários tamanhos. Antes de começar, avise numa issue
qual item você quer pegar, para não duplicar esforço.

- **Teste em VM de lab:** rodar o [roteiro de teste](docs/roteiro-teste-lab.md) em Debian,
  Ubuntu ou outra distro e relatar o resultado numa issue. Não exige programar.
- **Daemon `edenvmd`:** API em socket Unix (modo 600) que usa o backend.
- **CLI `edenvm`:** cliente do daemon para criar, iniciar, parar e fazer snapshots.
- **GUI em PySide6:** janela principal, assistente "Nova VM" e tela de configurações.
- **Console embutido:** cliente SPICE ou VNC dentro da janela, no lugar do `remote-viewer`.
- **Snapshots a quente, exportar e importar VMs.**
- **Windows 11 como convidado:** TPM com `swtpm` e Secure Boot.
- **Windows e macOS como host** (WHPX e HVF).
- **Documentação:** revisão de texto, exemplos e traduções.

## Como contribuir

1. Veja as issues abertas ou abra uma descrevendo o que você quer fazer, principalmente em
   mudanças grandes.
2. Faça um fork, crie uma branch e rode `pytest` e `ruff check .` (comandos no
   [CONTRIBUTING.md](CONTRIBUTING.md)).
3. Abra o PR com commits no padrão Conventional Commits e atualize o `CHANGELOG.md`.

Regras que valem para todo código: nada roda como root, toda entrada é validada, nenhuma
credencial vai em exemplo, e todo módulo que mexe em arquivo, processo ou socket começa com o
bloco "Segurança por Design". Vulnerabilidade não vai em issue pública: veja
[SECURITY.md](SECURITY.md).

## Segurança

- Tudo roda como usuário comum. O único privilégio é o acesso a `/dev/kvm`.
- O socket QMP dá controle total da VM e fica em diretório `700`.
- Entradas são validadas antes de chegar ao QEMU. Vírgulas em caminhos são rejeitadas.
- Para reportar uma vulnerabilidade, veja [SECURITY.md](SECURITY.md).

## Solução de problemas

Veja [docs/solucao-de-problemas.md](docs/solucao-de-problemas.md).

## Licença

MIT. Veja [LICENSE](LICENSE).
