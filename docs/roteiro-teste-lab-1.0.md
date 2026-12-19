# Roteiro de teste em lab, EdenVirt 1.0.0 (pacote .deb)

Lab: Debian 13 com KVM real (a VM `vm-projetos-edencore`). Este roteiro troca a instalação por
`install.sh` pelo pacote `.deb`, para testar o pacote como um usuário comum o instalaria. As VMs
em `~/.local/share/edenvirt/vms` e as redes em `/etc/edenvirt/net.conf` ficam como estão; só o
programa muda de lugar.

Regras do lab: um comando por vez (o terminal não aceita colar várias linhas). Não cole texto no
console serial. A GUI só abre no terminal do XFCE dentro do `mstsc`.

## 1. Gerar o pacote

```bash
cd ~/edenvirt
```

```bash
git pull
```

```bash
.venv/bin/pip install -e ".[gui,dev]"
```

```bash
.venv/bin/python -m pytest -q
```

Esperado: testes verdes, incluindo `tests/test_packaging.py` (ele roda como usuário comum).

```bash
packaging/build-deb.sh
```

```bash
dpkg-deb -I dist/*.deb
```

Esperado: `Package: edenvirt`, `Architecture: all`, `Version: 1.0.0~dev0` (vira `1.0.0` na
release) e a linha `Depends` com `python3`, `qemu-system-x86`, `qemu-system-modules-spice`,
`qemu-utils`, `ovmf`, `socat` e `iproute2`. Se o `lintian` estiver instalado
(`sudo apt install lintian`), `lintian dist/*.deb` não deve mostrar erro nem aviso.

## 2. Tirar a instalação antiga (install.sh)

Pare o daemon (as VMs ligadas não são afetadas) e remova só o programa, nunca a pasta `vms`:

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

```bash
hash -r; command -v edenvirt edenvirt-net
```

Esperado: nenhuma linha. Confira que as suas VMs e o `net.conf` continuam lá:

```bash
ls ~/.local/share/edenvirt/vms
```

```bash
cat /etc/edenvirt/net.conf
```

## 3. Instalar o pacote

```bash
sudo apt install ./dist/edenvirt_1.0.0~dev0_all.deb
```

```bash
edenvirt --version
```

Esperado: `edenvirt 1.0.0.dev0`.

```bash
command -v edenvirt edenvirtd edenvirt-gui edenvirt-net
```

Esperado: `/usr/bin/edenvirt`, `/usr/bin/edenvirtd`, `/usr/bin/edenvirt-gui` e
`/usr/sbin/edenvirt-net`.

```bash
man -w edenvirt edenvirt-net
```

```bash
systemctl cat edenvirt-net.service | grep ExecStart
```

Esperado: os dois manuais encontrados e `ExecStart=/usr/sbin/edenvirt-net apply`.

```bash
systemctl is-enabled edenvirt-net.service
```

Esperado: `disabled`. O pacote não ativa nada sozinho.

## 4. CLI com KVM real

```bash
edenvirt create pkg-a --os other --memory 512 --cpus 1 --disk 1
```

```bash
edenvirt start pkg-a
```

```bash
edenvirt list
```

```bash
pgrep -af qemu-system | grep -c "spawn=deny"
```

Esperado: `pkg-a` ligada e `1` (sandbox completo). O console serial com a saída padrão nova,
sem variável de ambiente (`env | grep EDENVIRT` não deve mostrar nada):

```bash
edenvirt console pkg-a --serial
```

Esperado: "Para sair, aperte Ctrl+Q". Saia com `Ctrl+Q`, e a VM segue ligada:

```bash
edenvirt stop pkg-a --force
```

```bash
edenvirt snapshot create pkg-a s1
```

```bash
edenvirt export pkg-a ~/pkg-a.evm
```

```bash
edenvirt import ~/pkg-a.evm --name pkg-b
```

```bash
edenvirt start pkg-b
```

```bash
edenvirt stop pkg-b --force
```

## 5. GUI

No terminal do XFCE (túnel `ssh -L 3390:localhost:3389 edencore@192.168.20.204` aberto, `mstsc`
em `localhost:3390`):

```bash
edenvirt-gui
```

1. A janela abre e mostra `pkg-a` e `pkg-b`. A barra de status mostra a versão do daemon
   (`edenvirtd 1.0.0.dev0`).
2. No menu de aplicativos do XFCE (Sistema), a entrada **EdenVirt** existe e abre a mesma janela.
3. **Nova VM** pelo assistente, tipo **Outro**, nome `pkg-g`, **Criar**. A VM aparece na lista.

## 6. Rede de laboratório pelo pacote

```bash
sudo edenvirt-net hostonly create lab
```

```bash
systemctl is-enabled edenvirt-net.service
```

Esperado: `enabled` (o primeiro uso do `edenvirt-net` ativa a unidade que o pacote instalou).

```bash
edenvirt create pkg-h --hostonly lab --os other --memory 512 --cpus 1 --disk 1
```

```bash
edenvirt start pkg-h
```

```bash
edenvirt net --hostonly
```

Esperado: `lab 8 7`. Desligue e reinicie o computador para ver a rede voltar:

```bash
edenvirt stop pkg-h --force
```

```bash
sudo reboot
```

Depois de reconectar:

```bash
ip -br addr show ho-lab
```

```bash
edenvirt net --hostonly
```

Esperado: `ho-lab` com `10.99.0.1/24` e `lab 8 8`.

## 7. Reinstalar e atualizar

```bash
sudo apt install --reinstall ./dist/edenvirt_1.0.0~dev0_all.deb
```

```bash
pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'
```

```bash
edenvirt list
```

Esperado: as VMs `pkg-a`, `pkg-b`, `pkg-g` e `pkg-h` continuam, sem recriar nada.

## 8. Remover

Apague a rede antes, porque o `edenvirt-net` sai junto com o pacote:

```bash
sudo edenvirt-net hostonly delete lab
```

```bash
sudo apt remove edenvirt
```

```bash
ls /usr/bin/edenvirt* /usr/sbin/edenvirt* /usr/lib/python3/dist-packages/edenvirt 2>&1
```

Esperado: "No such file or directory" para todos. As VMs e o `net.conf` seguem:

```bash
ls ~/.local/share/edenvirt/vms
```

```bash
cat /etc/edenvirt/net.conf
```

```bash
ls -l /etc/systemd/system/multi-user.target.wants/ | grep edenvirt
```

Esperado: as VMs `pkg-*` que já foram ligadas (a pasta de uma VM só nasce no primeiro `start`), o
`net.conf` com os registros que existiam e o último comando sem saída (nenhum link quebrado). Instale de novo para a
limpeza:

```bash
sudo apt install ./dist/edenvirt_1.0.0~dev0_all.deb
```

## 9. Limpeza

```bash
for v in pkg-a pkg-b pkg-g pkg-h; do edenvirt stop "$v" --force; edenvirt delete "$v" --disk --yes; done
```

```bash
rm -f ~/pkg-a.evm
```

```bash
edenvirt list
```

Esperado: lista vazia. Para voltar à instalação de desenvolvimento no lab:
`sudo apt remove edenvirt` e `./install.sh --gui --net`.

## Checklist de segurança da 1.0.0

- [ ] `apt remove` não deixou link quebrado da unidade em `multi-user.target.wants`

- [ ] O pacote instalou sem criar rede, sem ativar serviço e sem mexer em firewall
- [ ] `systemctl is-enabled edenvirt-net.service` deu `disabled` antes do primeiro uso do
      `edenvirt-net`
- [ ] Os arquivos do pacote são `root:root`, sem escrita para grupo ou outros
- [ ] Só o `edenvirt-net` pediu root; daemon, CLI, GUI e QEMU rodaram como usuário comum
- [ ] O QEMU manteve o sandbox completo (`spawn=deny`)
- [ ] `apt remove` não apagou VMs, configuração nem `net.conf`
- [ ] A saída padrão do console serial (`Ctrl+Q`) funcionou sem variável de ambiente
