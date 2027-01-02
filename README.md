<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/img/logo/edenvirt-logo-branca.svg">
    <img src="docs/img/logo/edenvirt-logo-preta.svg" alt="Logo do EdenVirt" width="140">
  </picture>
</p>

<h1 align="center">EdenVirt</h1>

<p align="center">
  <a href="https://github.com/edencoreoficial/edenvirt/releases/latest">
    <img src="https://img.shields.io/github/v/release/edencoreoficial/edenvirt?label=vers%C3%A3o" alt="Última versão">
  </a>
  <a href="https://github.com/edencoreoficial/edenvirt/releases">
    <img src="https://img.shields.io/github/downloads/edencoreoficial/edenvirt/total?label=downloads" alt="Total de downloads das releases">
  </a>
</p>

EdenVirt é o gerenciador de máquinas virtuais da EdenCore, sobre QEMU/KVM, com interface gráfica
para criar e operar VMs. Projeto open source (MIT) para operação real e para uso
didático.

> Este README foi escrito com auxílio de inteligência artificial.

![Arquitetura do EdenVirt](docs/img/edenvirt-arquitetura.gif)

## Estado do projeto

Versão **1.7.0** para Linux desktop: Debian e derivados, com pacote `.deb`
([instalação](docs/instalacao-deb.md)); Fedora, com pacote `.rpm`
([instalação no Fedora](docs/instalacao-fedora.md)); e Arch, com pacote pronto ou `PKGBUILD`
([instalação no Arch](docs/instalacao-arch.md)). Para **Windows 10 e 11** de 64 bits há o instalador
`EdenVirt-1.7.0-setup.exe`, com aceleração WHPX ([docs/windows.md](docs/windows.md)). Inclui VMs com QEMU, assistente
"Nova VM", snapshots, clone de VM, exportar e importar em arquivo `.evm`, console serial e redes NAT, internas,
tap e host-only (no Windows, só NAT e ponte). O instalador do Windows não é assinado, então o
SmartScreen avisa na primeira execução, e o QEMU precisa estar instalado (o EdenVirt não o leva
junto). O Windows foi testado no 11 (build 26300, em máquina física e virtual); Windows 10 e
processadores Intel ainda não foram testados. O projeto, antes chamado edenvm-manager, passou a se chamar
**EdenVirt**, com os comandos `edenvirt`, `edenvirtd`, `edenvirt-gui` e `edenvirt-net`. Quem usa a
0.4.0 ou anterior segue [docs/migracao-edenvirt.md](docs/migracao-edenvirt.md).

Núcleo, backend, daemon `edenvirtd`, CLI `edenvirt` e interface gráfica `edenvirt-gui` foram
testados em VM de lab Debian 13, Arch e Fedora 45 com KVM. A rede de laboratório usa o modo `tap` com o
`edenvirt-net`, que substitui o modo bridge (este nunca funcionou com o sandbox do QEMU). As
unidades systemd do daemon e do `edenvirt-net` foram validadas no lab, inclusive depois de
reiniciar a máquina.

Os roteiros de teste estão em [docs/roteiro-teste-lab.md](docs/roteiro-teste-lab.md) (0.1.0) e
[docs/roteiro-teste-lab-0.2.md](docs/roteiro-teste-lab-0.2.md) (0.2.0). O da GUI está em
[docs/roteiro-teste-lab-0.3.md](docs/roteiro-teste-lab-0.3.md) e o da rede tap em
[docs/roteiro-teste-lab-0.4.md](docs/roteiro-teste-lab-0.4.md). Você pode repeti-los no seu
ambiente.

## O que ele faz

- Cria e valida configurações de VM (nome, CPU, memória, disco qcow2, ISO, rede NAT ou tap para
  laboratório, veja [docs/rede-tap.md](docs/rede-tap.md)), mais uma segunda placa em rede
  interna nomeada, só entre VMs e sem root ([docs/redes-internas.md](docs/redes-internas.md)).
- Monta a linha de comando do QEMU com sandbox, sem shell e sem root.
- Inicia, pausa, retoma e desliga VMs, de forma idempotente.
- Controla o QEMU pelo QMP, em socket Unix.
- Cria disco qcow2 e faz snapshots offline.
- Modo ponte no Linux e no Windows, para a VM aparecer na rede local ([docs/rede-ponte.md](docs/rede-ponte.md)).
- Guarda a configuração em TOML com backup automático e rollback.
- Interface gráfica `edenvirt-gui`: lista de VMs, nova VM, iniciar, desligar,
  pausar, snapshots e botão para abrir o console.
- Daemon `edenvirtd` por usuário (socket Unix modo 600) e CLI `edenvirt` para criar, ligar,
  desligar, pausar, fazer snapshots e abrir o console. Parar o daemon não para as VMs.

## Requisitos

- Debian 12/13, Ubuntu 22.04+, Fedora 44/45 (o 44 ainda não foi testado em VM) ou Arch (os
  derivados do Arch ainda não foram testados), com virtualização ativa (`/dev/kvm`).
- Python 3.11 ou superior.
- Pacotes: `qemu-system-x86`, `qemu-system-modules-spice`, `qemu-utils`, `ovmf`, `virt-viewer`
  (e `socat`, opcional, para o console serial).
- Acesso ao `/dev/kvm` (no Debian e Ubuntu, usuário no grupo `kvm`).
- No Arch e no Fedora os nomes dos pacotes mudam: veja [docs/instalacao-arch.md](docs/instalacao-arch.md)
  e [docs/instalacao-fedora.md](docs/instalacao-fedora.md).

## Instalação

No Linux, o jeito mais simples é o pacote da [página de releases](https://github.com/edencoreoficial/edenvirt/releases/latest):

| Sistema | Pacote | Guia |
|---|---|---|
| Debian e derivados | `.deb` | [instalação](docs/instalacao-deb.md) |
| Fedora 44 e 45 | `.rpm` | [instalação no Fedora](docs/instalacao-fedora.md) |
| Arch | `.pkg.tar.zst` | [instalação no Arch](docs/instalacao-arch.md) |

No Windows 10 e 11, use o instalador `.exe` ([guia](docs/windows.md)).

Para instalar a partir do código, no terminal da máquina onde as VMs vão rodar:

```bash
git clone https://github.com/edencoreoficial/edenvirt.git
cd edenvirt
./install.sh
```

O `install.sh` instala os pacotes que faltam (pede `sudo` só para isso), cria um
ambiente virtual em `~/.local/share/edenvirt/venv` e instala o projeto nele. Rodar
duas vezes não duplica nada. Cria os comandos `edenvirt` e `edenvirtd` em `~/.local/bin`. Ele não
adiciona você ao grupo `kvm`: mostra o comando para você executar.

Para instalar também a interface gráfica, use `./install.sh --gui` (instala o PySide6 e as
bibliotecas do Qt) e abra com `edenvirt-gui` numa sessão com tela. Veja
[docs/uso-gui.md](docs/uso-gui.md).

Para rede de laboratório (VMs conversando entre si e com o host), use `./install.sh --net` e
depois `sudo edenvirt-net setup`. A rede padrão (NAT) não precisa de nada disso. Veja
[docs/rede-tap.md](docs/rede-tap.md).

## Uso

A CLI sobe o daemon sozinha na primeira chamada. Exemplo completo:

```bash
edenvirt create debian13 --memory 2048 --cpus 2 --disk 20 --iso ~/isos/debian-13.iso
edenvirt start debian13
edenvirt console debian13      # abre o remote-viewer (precisa de sessão com tela)
edenvirt list
edenvirt snapshot create debian13 limpo   # com a VM desligada
edenvirt stop debian13
edenvirt clone debian13 debian13-b         # cópia independente (docs/clonar.md)
edenvirt delete debian13 --disk           # pede para digitar o nome da VM
```

Todos os comandos, opções e códigos de saída estão em [docs/uso-cli.md](docs/uso-cli.md). Quem
for escrever um cliente (como a GUI) encontra a API em [docs/api-daemon.md](docs/api-daemon.md).

Também dá para usar a biblioteca Python direto, sem o daemon:

```python
from edenvirt.backend import runtime
from edenvirt.backend.layout import VMRuntime
from edenvirt.backend.qemu import BackendSettings, find_ovmf
from edenvirt.core import paths
from edenvirt.core.models import VMConfig
from edenvirt.core.store import VMStore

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
src/edenvirt/
├── core/      modelos, validação, TOML, store com backup, log
├── backend/   comando QEMU, cliente QMP, qemu-img, ciclo de vida
├── daemon/    edenvirtd: protocolo, serviço de VMs, servidor em socket Unix, cliente
├── cli/       edenvirt: comandos de linha de comando
└── gui/       edenvirt-gui: interface PySide6 (janela, diálogos, ponte com o daemon)
scripts/       edenvirt-net (único script que roda como root) e testes de fumaça de lab
packaging/     pacotes (deb, rpm, Arch e Windows), unidade systemd e política do polkit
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
- **Console gráfico embutido:** cliente SPICE ou VNC dentro da janela, no lugar do `remote-viewer`.
- **Snapshots a quente**, com a VM ligada.
- **RHEL, AlmaLinux e Rocky 9 e 10:** previstos para a 1.8.0.
- **Windows 11 como convidado:** TPM com `swtpm` e Secure Boot.
- **Windows 10 e 11 como host** (WHPX): disponível na 1.2.0 ([docs/windows.md](docs/windows.md)).
  Falta testar o Windows 10 e processadores Intel, e levar ao Windows a rede interna, o tap, o
  host-only e o console serial dentro da janela.
- **macOS** em Apple Silicon (HVF, com VMs ARM64): previsto para a 1.9.0.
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

- VMs, daemon, CLI e interface rodam como usuário comum, com acesso ao `/dev/kvm`. A exceção é o
  `edenvirt-net`, que roda como root para criar as redes do Linux (tap, host-only e ponte).
- O socket QMP dá controle total da VM e fica em diretório `700`.
- O socket do daemon tem modo `600`, fica em diretório `700` e o daemon confere o UID de
  quem conecta.
- Entradas são validadas antes de chegar ao QEMU. Vírgulas em caminhos são rejeitadas.
- Para reportar uma vulnerabilidade, veja [SECURITY.md](SECURITY.md).

Agradecimento a **Marcos Silva Maia**, da
[RED HACKER CYBERSECURITY](https://www.linkedin.com/company/145592011/)
([github.com/sdmasmf](https://github.com/sdmasmf)), que revisou o código e reportou as falhas
corrigidas na 1.4.1. Veja [SECURITY.md](SECURITY.md).

## Assinatura de código e privacidade

Os instaladores ainda não são assinados. O EdenVirt não coleta nem envia dados. Veja a
[política de assinatura de código](docs/assinatura-de-codigo.md).

## Solução de problemas

Veja [docs/solucao-de-problemas.md](docs/solucao-de-problemas.md).

## Licença

MIT. Veja [LICENSE](LICENSE).

A licença MIT cobre o código. O nome e as logos da EdenCore e do EdenVirt pertencem à EdenCore e à Sagarys, empresa responsável, e não vêm com essa licença. O uso depende de autorização prévia por escrito.

A EdenCore é propriedade da Sagarys, inscrita no CNPJ 54.443.672/0001-09.
