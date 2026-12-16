# edenvm-manager

Gerenciador de máquinas virtuais da EdenCore, sobre QEMU/KVM, com interface gráfica
no estilo do VirtualBox. Projeto open source (MIT) para operação real e para uso
didático.

> Este README foi escrito com auxílio de inteligência artificial.

## Estado do projeto

Versão **0.4.0** publicada: núcleo, backend, daemon `edenvmd`, CLI `edenvm` e interface gráfica
`edenvm-gui`, testados em VM de lab Debian 13 com KVM real. A rede de laboratório usa o modo `tap`
com o `edenvm-net`, que substitui o modo bridge (este nunca funcionou com o sandbox do QEMU). A
unidade systemd do daemon e a do `edenvm-net` foram validadas no lab, inclusive depois de reiniciar
a máquina.

Os roteiros de teste estão em [docs/roteiro-teste-lab.md](docs/roteiro-teste-lab.md) (0.1.0) e
[docs/roteiro-teste-lab-0.2.md](docs/roteiro-teste-lab-0.2.md) (0.2.0). O da GUI está em
[docs/roteiro-teste-lab-0.3.md](docs/roteiro-teste-lab-0.3.md) e o da rede tap em
[docs/roteiro-teste-lab-0.4.md](docs/roteiro-teste-lab-0.4.md). Você pode repeti-los no seu
ambiente.

## O que ele faz

- Cria e valida configurações de VM (nome, CPU, memória, disco qcow2, ISO, rede NAT ou tap para
  laboratório, veja [docs/rede-tap.md](docs/rede-tap.md)).
- Monta a linha de comando do QEMU com sandbox, sem shell e sem root.
- Inicia, pausa, retoma e desliga VMs, de forma idempotente.
- Controla o QEMU pelo QMP, em socket Unix.
- Cria disco qcow2 e faz snapshots offline.
- Guarda a configuração em TOML com backup automático e rollback.
- Interface gráfica `edenvm-gui`: lista de VMs, nova VM, iniciar, desligar,
  pausar, snapshots e botão para abrir o console.
- Daemon `edenvmd` por usuário (socket Unix modo 600) e CLI `edenvm` para criar, ligar,
  desligar, pausar, fazer snapshots e abrir o console. Parar o daemon não para as VMs.

## Requisitos

- Debian 12/13 ou Ubuntu 22.04+, com virtualização ativa (`/dev/kvm`).
- Python 3.11 ou superior.
- Pacotes: `qemu-system-x86`, `qemu-system-modules-spice`, `qemu-utils`, `ovmf`, `virt-viewer`
  (e `socat`, opcional, para o console serial).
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
duas vezes não duplica nada. Cria os comandos `edenvm` e `edenvmd` em `~/.local/bin`. Ele não
adiciona você ao grupo `kvm`: mostra o comando para você executar.

Para instalar também a interface gráfica, use `./install.sh --gui` (instala o PySide6 e as
bibliotecas do Qt) e abra com `edenvm-gui` numa sessão com tela. Veja
[docs/uso-gui.md](docs/uso-gui.md).

Para rede de laboratório (VMs conversando entre si e com o host), use `./install.sh --net` e
depois `sudo edenvm-net setup`. A rede padrão (NAT) não precisa de nada disso. Veja
[docs/rede-tap.md](docs/rede-tap.md).

## Uso

A CLI sobe o daemon sozinha na primeira chamada. Exemplo completo:

```bash
edenvm create debian13 --memory 2048 --cpus 2 --disk 20 --iso ~/isos/debian-13.iso
edenvm start debian13
edenvm console debian13      # abre o remote-viewer (precisa de sessão com tela)
edenvm list
edenvm snapshot create debian13 limpo   # com a VM desligada
edenvm stop debian13
edenvm delete debian13 --disk           # pede para digitar o nome da VM
```

Todos os comandos, opções e códigos de saída estão em [docs/uso-cli.md](docs/uso-cli.md). Quem
for escrever um cliente (como a GUI) encontra a API em [docs/api-daemon.md](docs/api-daemon.md).

Também dá para usar a biblioteca Python direto, sem o daemon:

```python
from edenvm_manager.backend import runtime
from edenvm_manager.backend.layout import VMRuntime
from edenvm_manager.backend.qemu import BackendSettings, find_ovmf
from edenvm_manager.core import paths
from edenvm_manager.core.models import VMConfig
from edenvm_manager.core.store import VMStore

settings = BackendSettings(accel="kvm", ovmf=find_ovmf())
vm = VMConfig.create(
    "debian13", "linux", 2048, 2, 20, data_root=paths.data_dir(), iso="/caminho/para/debian-13.iso"
)
VMStore(paths.config_dir()).save(vm)

rt = VMRuntime.for_vm(vm.name, runtime_root=paths.runtime_dir(), data_root=paths.data_dir())
runtime.start(vm, rt, settings)
print(runtime.status(rt))  # running
runtime.stop(rt)  # desligamento ACPI
```

## Estrutura

```
src/edenvm_manager/
├── core/      modelos, validação, TOML, store com backup, log
├── backend/   comando QEMU, cliente QMP, qemu-img, ciclo de vida
├── daemon/    edenvmd: protocolo, serviço de VMs, servidor em socket Unix, cliente
├── cli/       edenvm: comandos de linha de comando
└── gui/       edenvm-gui: interface PySide6 (janela, diálogos, ponte com o daemon)
scripts/       edenvm-net (único script que roda como root) e testes de fumaça de lab
packaging/     unidade systemd edenvm-net.service
```

Detalhes em [docs/arquitetura.md](docs/arquitetura.md).

## Testes e qualidade

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e ".[gui]"
pytest
ruff check .
```

## Roadmap e onde ajudar

O projeto está no começo e há trabalho de vários tamanhos. Antes de começar, avise numa issue
qual item você quer pegar, para não duplicar esforço.

- **Teste em VM de lab:** rodar o [roteiro de teste](docs/roteiro-teste-lab.md) em Debian,
  Ubuntu ou outra distro e relatar o resultado numa issue. Não exige programar.
- **Teste do daemon e da CLI em outras distros:** rodar o
  [roteiro da 0.2.0](docs/roteiro-teste-lab-0.2.md) e relatar numa issue.
- **Unidade systemd de usuário para o daemon:** validada no Debian 13; testar em outras
  distros ([docs/uso-cli.md](docs/uso-cli.md)).
- **Redes nomeadas:** além de NAT e tap, redes "host-only" e "interna" criadas e escolhidas
  pelo nome, como no VirtualBox ([docs/rede-tap.md](docs/rede-tap.md)).
- **GUI em PySide6:** assistente "Nova VM" passo a passo, edição de VM existente e tela de
  configurações (a janela principal já existe na 0.3.0).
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
- O socket do daemon tem modo `600`, fica em diretório `700` e o daemon confere o UID de
  quem conecta.
- Entradas são validadas antes de chegar ao QEMU. Vírgulas em caminhos são rejeitadas.
- Para reportar uma vulnerabilidade, veja [SECURITY.md](SECURITY.md).

## Solução de problemas

Veja [docs/solucao-de-problemas.md](docs/solucao-de-problemas.md).

## Licença

MIT. Veja [LICENSE](LICENSE).
