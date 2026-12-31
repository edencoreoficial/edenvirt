# Instalação no Arch e derivados

Testado no Arch Linux, em VM. CachyOS, EndeavourOS e Manjaro usam os mesmos pacotes, mas
ainda não foram testados: relate o resultado numa issue.

## Antes

```bash
sudo pacman -Syu
```

No Arch não se instala pacote sobre um sistema desatualizado. Se o kernel for atualizado,
reinicie antes de continuar, porque os módulos do kernel antigo saem do disco e o KVM ou a
rede podem falhar.

## Opção 1: pacote pronto (recomendada)

Baixe o pacote e a soma da [release](https://github.com/edencoreoficial/edenvirt/releases/latest):

```bash
curl -fLO https://github.com/edencoreoficial/edenvirt/releases/download/v1.6.2/edenvirt-1.6.2-1-any.pkg.tar.zst
```

```bash
curl -fLO https://github.com/edencoreoficial/edenvirt/releases/download/v1.6.2/SHA256SUMS-arch
```

Confira. Só continue se a resposta for `OK`, porque o pacote não é assinado:

```bash
sha256sum -c SHA256SUMS-arch
```

```bash
sudo pacman -U ./edenvirt-1.6.2-1-any.pkg.tar.zst
```

Para a interface gráfica e o console:

```bash
sudo pacman -S --needed pyside6 python-pyte virt-viewer
```

O `pacman -Syu` não atualiza o EdenVirt: para uma versão nova, baixe o pacote novo e repita o
`pacman -U`. Remoção: `sudo pacman -Rs edenvirt`.

## Opção 2: montar o pacote

```bash
sudo pacman -S --needed base-devel git pyside6 python-pyte virt-viewer
```

```bash
git clone https://github.com/edencoreoficial/edenvirt.git
```

```bash
cd edenvirt/packaging/arch
```

```bash
makepkg -si
```

Rode o `makepkg` como usuário comum. Remoção: `sudo pacman -Rs edenvirt`.

## Opção 3: install.sh (só para o seu usuário)

```bash
./install.sh --gui --net
```

Os comandos ficam em `~/.local/bin`, que o Arch não coloca no `PATH`. Adicione ao seu
`~/.profile` e entre de novo na sessão:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

Não misture o `install.sh` com o pacote na mesma máquina.

## Solução de problemas

**Sintoma:** `firmware UEFI (OVMF) não encontrado`.
**Causa raiz:** falta o pacote `edk2-ovmf`.
**Ação corretiva:** `sudo pacman -S edk2-ovmf`.
**Prevenção:** instalar pelo pacote, que já traz a dependência.

**Sintoma:** o `pacman` responde `target not found`.
**Causa raiz:** base de pacotes desatualizada.
**Ação corretiva:** `sudo pacman -Syu` e repita.
**Prevenção:** atualizar o sistema antes de instalar.
