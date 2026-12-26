# Instalação no Arch e derivados (1.5.0, em teste)

Vale para Arch, CachyOS, EndeavourOS e Manjaro. A versão ainda está em desenvolvimento:
use em máquina de teste.

## Antes

```bash
sudo pacman -Syu
```

No Arch não se instala pacote sobre um sistema desatualizado. Se o kernel for atualizado,
reinicie antes de continuar, porque os módulos do kernel antigo saem do disco e o KVM ou a
rede podem falhar.

## Opção 1: pacote (recomendada)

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

O código fica na pasta da versão atual do Python. Depois de uma atualização do Python (por
exemplo 3.14 para 3.15), o `pacman` acusa a dependência: remova o EdenVirt, atualize e
rode `makepkg -si` de novo.

## Opção 2: install.sh (só para o seu usuário)

```bash
./install.sh --gui --net
```

Não use as duas opções na mesma máquina.

## Solução de problemas

**Sintoma:** `firmware UEFI (OVMF) não encontrado`.
**Causa raiz:** falta o pacote `edk2-ovmf`.
**Ação corretiva:** `sudo pacman -S edk2-ovmf`.
**Prevenção:** instalar pelo pacote, que já traz a dependência.

**Sintoma:** o `pacman` responde `target not found`.
**Causa raiz:** base de pacotes desatualizada.
**Ação corretiva:** `sudo pacman -Syu` e repita.
**Prevenção:** atualizar o sistema antes de instalar.
