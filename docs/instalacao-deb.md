# Instalação pelo pacote .deb

O pacote `.deb` é o jeito mais simples de instalar o EdenVirt em Debian e derivados. Ele usa o
Python do sistema (sem ambiente virtual) e deixa o apt cuidar das dependências.

## Requisitos

- Debian 13 (testado, com KVM real) ou outra distribuição baseada em Debian com Python 3.11 ou
  mais novo.
- Processador com virtualização ativa e acesso a `/dev/kvm`.
- Para a interface gráfica: os pacotes `python3-pyside6.*` e `python3-pyte`. O Debian 13 tem
  todos. Em distribuições sem eles (por exemplo Ubuntu 24.04), a linha de comando funciona e a
  GUI precisa de `./install.sh --gui` a partir do repositório.

## Instalar

Baixe o `.deb` e o `SHA256SUMS` da página de releases, confira e instale:

```bash
sha256sum -c SHA256SUMS
```

```bash
sudo apt install ./edenvirt_1.0.0_all.deb
```

O `apt install ./arquivo` resolve as dependências (QEMU, OVMF, `qemu-utils`, `socat`,
`iproute2`) e, por padrão, instala também a interface gráfica recomendada. Para instalar só a
linha de comando: `sudo apt install --no-install-recommends ./edenvirt_1.0.0_all.deb`.

Se o `apt` avisar `Download is performed unsandboxed as root ... couldn't be accessed by user
'_apt'`, o arquivo está dentro de uma pasta que só o seu usuário lê. O aviso é inofensivo, mas dá
para evitá-lo copiando o `.deb` para `/tmp` antes de instalar.

Depois, coloque o seu usuário no grupo `kvm` (uma vez) e abra uma sessão nova:

```bash
sudo usermod -aG kvm "$USER"
```

Se você vem do `install.sh` (cópia em `~/.local`), veja a seção
[Migrar do install.sh](#migrar-do-installsh) antes de instalar.

## Primeiros passos

```bash
edenvirt --version
```

```bash
edenvirt create teste --os linux --memory 2048 --cpus 2 --disk 20 --iso ~/debian.iso
```

```bash
edenvirt start teste
```

Ou abra o **EdenVirt** no menu de aplicativos (ou `edenvirt-gui`). Manuais: `man edenvirt`,
`man edenvirt-net`, e a documentação em `/usr/share/doc/edenvirt/docs/`.

## Rede de laboratório (opcional)

O pacote não cria rede nenhuma. Se quiser VMs conversando com o computador, rode você mesmo,
uma vez:

```bash
sudo edenvirt-net hostonly create lab
```

O `edenvirt-net` fica em `/usr/sbin`, que não está no PATH de usuário comum no Debian 13, e por
isso se roda sempre com `sudo` (o `sudo` encontra o programa). Detalhes em [rede-hostonly.md](rede-hostonly.md) e [rede-tap.md](rede-tap.md). A unidade
`edenvirt-net.service` recria o que você criou a cada boot; ela só é ativada pelo primeiro uso do
`edenvirt-net`.

## Atualizar

```bash
sudo apt install ./edenvirt_NOVA_VERSAO_all.deb
```

```bash
pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'
```

O segundo comando troca o daemon e não afeta as VMs ligadas. Feche e abra a GUI de novo, porque
uma janela aberta segue com o código antigo.

## Remover

```bash
sudo apt remove edenvirt
```

Isso tira o programa e não apaga nada seu: as VMs (`~/.local/share/edenvirt`), as configurações
(`~/.config/edenvirt`) e o registro de redes (`/etc/edenvirt/net.conf`) ficam. As bridges e taps
criados pelo `edenvirt-net` continuam até você removê-los com `sudo edenvirt-net hostonly delete
NOME` (antes de remover o pacote) ou reiniciar o computador, se a unidade nunca foi ativada. A
remoção desativa a `edenvirt-net.service`; se instalar de novo, o primeiro uso do `edenvirt-net`
ativa de novo.

## Migrar do install.sh

Pare o daemon, remova só o programa antigo e depois instale o pacote. As VMs e o `net.conf` não
são tocados:

```bash
pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'
```

```bash
sudo systemctl disable edenvirt-net.service
```

```bash
rm -f ~/.local/bin/edenvirt ~/.local/bin/edenvirtd ~/.local/bin/edenvirt-gui
```

```bash
rm -rf ~/.local/share/edenvirt/venv
```

```bash
sudo rm -f /usr/local/sbin/edenvirt-net /etc/systemd/system/edenvirt-net.service
```

```bash
sudo systemctl daemon-reload
```

Terminais que já estavam abertos guardam o caminho antigo e respondem `No such file or
directory`; rode `hash -r` neles (ou abra um terminal novo).

## Gerar o pacote a partir do código

```bash
packaging/build-deb.sh
```

Roda como usuário comum e grava `dist/edenvirt_VERSAO_all.deb` e `dist/SHA256SUMS`. A saída é
reproduzível: o mesmo código gera o mesmo arquivo.

## Solução de problemas

- **Sintoma:** `sem acesso a /dev/kvm`. **Causa raiz:** o usuário não está no grupo `kvm` ou a
  virtualização está desligada. **Ação corretiva:** `sudo usermod -aG kvm "$USER"` e uma sessão
  nova; confira a BIOS. **Prevenção:** faça isso logo depois de instalar.
- **Sintoma:** a GUI não abre e a CLI avisa que falta o PySide6. **Causa raiz:** instalou com
  `--no-install-recommends` ou a distribuição não tem os pacotes. **Ação corretiva:**
  `sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtnetwork python3-pyside6.qtgui
  python3-pyside6.qtcore python3-pyte`. **Prevenção:** instale com as recomendadas.
