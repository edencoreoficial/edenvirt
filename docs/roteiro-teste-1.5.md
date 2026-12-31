# Roteiro de teste da 1.5.0

Rode em VM de lab, com usuário comum. Um bloco por vez.

## A. Debian 13: atualização sem regressão

Comece com a 1.4.x instalada pelo `.deb`.

### A1. Criar uma VM antes de atualizar

```bash
edenvirt --version
```

```bash
mkdir -p $HOME/isos && cd $HOME/isos
```

```bash
curl -fLO https://dl-cdn.alpinelinux.org/alpine/v3.25/releases/x86_64/alpine-virt-3.25.1-x86_64.iso
```

```bash
edenvirt create teste15 --memory 1024 --cpus 1 --disk 4 --iso $HOME/isos/alpine-virt-3.25.1-x86_64.iso
```

Se o `curl` não existir: `sudo apt install curl`.

### A2. Gerar o pacote e atualizar

```bash
git clone https://github.com/edencoreoficial/edenvirt.git $HOME/edenvirt-150
```

```bash
$HOME/edenvirt-150/packaging/build-deb.sh
```

```bash
sudo apt install $HOME/edenvirt-150/dist/edenvirt_1.5.0_all.deb
```

```bash
pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'
```

```bash
edenvirt --version
```

```bash
edenvirt list
```

Esperado: versão 1.5.0 e a `teste15` na lista.

### A3. VM, console e NAT

```bash
edenvirt start teste15
```

```bash
edenvirt console teste15
```

No Alpine, como `root`:

```bash
ip link set eth0 up
```

```bash
udhcpc -i eth0
```

```bash
ping -c 3 1.1.1.1
```

```bash
poweroff
```

### A4. Ponte pela interface

```bash
edenvirt-gui
```

Edite a `teste15`, escolha **Ponte**, selecione a placa ligada à sua rede e ative. A senha de
administrador deve ser pedida. Ligue a VM e repita `ip link set eth0 up` e `udhcpc -i eth0`.
Numa VM de lab, se o IP não vier, ligue o modo promíscuo na placa do Debian (troque PLACA):

```bash
sudo ip link set PLACA promisc on
```

Desfaça depois do teste:

```bash
sudo ip link set PLACA promisc off
```

A VM fica exposta na sua rede e sem senha de `root`: desligue com `poweroff`.

### A5. Host-only depois do reinício

```bash
sudo edenvirt-net hostonly create lab15
```

```bash
sudo reboot
```

```bash
sudo edenvirt-net hostonly list
```

Esperado: `lab15` com IP e taps ativos.

### A6. Remover

```bash
edenvirt show teste15
```

Use o MAC mostrado no lugar de MAC_DA_VM:

```bash
sudo edenvirt-net bridged remove --mac MAC_DA_VM
```

```bash
sudo edenvirt-net hostonly delete lab15
```

```bash
sudo apt remove edenvirt
```

```bash
ls $HOME/.local/share/edenvirt/vms
```

Esperado: a pasta `teste15` continua lá.

## B. Arch: pacote final

Restaure o snapshot de sistema limpo, com a VM de lab desligada.

```bash
sudo pacman -Syu
```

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

```bash
edenvirt --version
```

```bash
edenvirt create teste15 --memory 1024 --cpus 1 --disk 4
```

```bash
edenvirt start teste15
```

```bash
edenvirt status teste15
```

```bash
edenvirt stop teste15 --force
```

Abra a interface uma vez e confira o rodapé:

```bash
edenvirt-gui
```

Anote qual agente do polkit está rodando:

```bash
pgrep -af polkit
```

```bash
sudo pacman -Rs edenvirt
```

Esperado: versão 1.5.0, a VM liga e desliga, a janela mostra `aceleração kvm` e a remoção
termina sem erro.
