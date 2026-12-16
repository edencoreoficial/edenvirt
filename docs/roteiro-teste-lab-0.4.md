# Roteiro de teste em VM de lab: rede tap e edenvirt-net (0.4.0)

Nenhuma release sai sem este roteiro concluído. Os passos 1 a 8 rodam no **terminal SSH** da VM
de lab (Debian 13 com KVM). O passo 9 roda na sessão gráfica (XFCE por `xrdp`, como em
[uso-gui.md](uso-gui.md)). Anote qualquer saída diferente do "Esperado".

Já validado antes desta versão, no mesmo lab: a unidade systemd de usuário do daemon com
`KillMode=process` (a VM continuou ligada, com o mesmo processo QEMU, depois de `stop`, `start`,
`restart` e `kill -9` no daemon).

## 1. Atualizar, instalar e testar

```bash
cd ~/edenvirt
git pull
./install.sh --gui --net
~/.local/bin/edenvirt --version
. .venv/bin/activate
pip install -e ".[gui]"
pytest
ruff check .
shellcheck install.sh scripts/*.sh scripts/edenvirt-net
pkill -f 'edenvirt.daemon|bin/edenvirtd'
```

Esperado: "instalação concluída", `edenvirt 0.4.0.dev0`, `pytest` sem falhas, `ruff` e `shellcheck`
limpos. Se sobrou a bridge `br-lab` do teste anterior, limpe antes:

```bash
sudo ip link delete br-lab 2>/dev/null || true
sudo rm -f /etc/qemu/bridge.conf
sudo setcap -r /usr/lib/qemu/qemu-bridge-helper 2>/dev/null || true
```

## 2. O edenvirt-net foi instalado com segurança

```bash
ls -l /usr/local/sbin/edenvirt-net /etc/systemd/system/edenvirt-net.service
```

Esperado: os dois pertencem a `root root`; o script com modo `-rwxr-xr-x` e a unidade com
`-rw-r--r--`.

## 3. Criar a rede (e repetir)

```bash
sudo edenvirt-net setup --ip 10.99.0.1/24
sudo edenvirt-net setup --ip 10.99.0.1/24
sudo edenvirt-net list
ls -l /etc/edenvirt/net.conf
cat /etc/edenvirt/net.conf
ip -br link show master br-eden
ip -br addr show br-eden
systemctl is-enabled edenvirt-net.service
edenvirt net
```

Esperado: as duas execuções do `setup` terminam sem erro (a segunda não duplica nada), o
`net.conf` é `root root` modo `644` com uma linha `bridge` e uma `tap`, o `tap-eden` aparece como
membro de `br-eden`, a bridge tem `10.99.0.1/24`, `enabled`, e `edenvirt net` lista `tap-eden` na
bridge `br-eden`.

## 4. VM em modo tap, com sandbox completo

```bash
edenvirt create lab-tap --os linux --memory 1024 --cpus 1 --disk 5 --network tap --tap tap-eden
edenvirt show lab-tap | grep Rede
edenvirt start lab-tap
edenvirt status lab-tap
PID=$(pgrep -f 'qemu-system.*-name lab-tap')
ps -o user=,pid= -p "$PID"
tr '\0' ' ' < /proc/$PID/cmdline | grep -o '\-sandbox [^ ]*'
tr '\0' ' ' < /proc/$PID/cmdline | grep -o '\-netdev [^ ]*'
ip -br link show master br-eden
```

Esperado: `Rede: tap (tap-eden)`, `lab-tap: ligada`, dono do processo é o seu usuário (nunca
root), sandbox **com** `spawn=deny` e `elevateprivileges=deny`,
`-netdev tap,id=net0,ifname=tap-eden,script=no,downscript=no` e `tap-eden` com `LOWER_UP`.
Se a VM não ligar por causa do sandbox (por exemplo `Operation not permitted` ao abrir o tap),
anote a mensagem inteira: é o ponto mais importante deste roteiro.

## 5. Recusas

Com a `lab-tap` ainda ligada:

```bash
edenvirt create lab-tap2 --os linux --memory 1024 --cpus 1 --disk 5 --network tap --tap tap-eden
edenvirt start lab-tap2
edenvirt create lab-semtap --os linux --memory 1024 --cpus 1 --disk 5 --network tap --tap nao-existe
edenvirt start lab-semtap
edenvirt create lab-lo --os linux --memory 1024 --cpus 1 --disk 5 --network tap --tap lo
edenvirt start lab-lo
sudo ip tuntap add dev tap-root mode tap user root
edenvirt create lab-root --os linux --memory 1024 --cpus 1 --disk 5 --network tap --tap tap-root
edenvirt start lab-root
edenvirt create lab-br --network bridge --bridge br0
edenvirt create lab-br --network nat --bridge br0
edenvirt create lab-x --network tap --tap 'a;b'
```

Esperado, na ordem: `lab-tap2` falha ao iniciar porque o tap já está em uso (anote a mensagem do
QEMU); `lab-semtap` diz que o tap não existe e cita `sudo edenvirt-net setup`; `lab-lo` diz que não
é um tap; `lab-root` diz que não pertence ao seu usuário; as três últimas criações são recusadas
(bridge com a orientação de usar tap, nome inválido). Nenhuma deixa processo QEMU:
`pgrep -af qemu-system` mostra só a `lab-tap`.

## 6. Entradas inválidas no edenvirt-net

```bash
sudo edenvirt-net setup --bridge 'br0;reboot'
sudo edenvirt-net setup --user root
sudo edenvirt-net setup --user naoexiste
sudo edenvirt-net setup --ip 127.0.0.1/8
sudo edenvirt-net setup --bridge lo --tap tap-novo
sudo edenvirt-net remove --tap lo
sudo edenvirt-net remove --bridge docker0 2>&1 | head -2
sudo edenvirt-net --conf /tmp/x list
```

Esperado: todos recusados com `ERRO` e mensagem clara, nada criado (`ip -br link` igual ao de
antes). O `--bridge lo` precisa ser recusado porque a interface existe e não foi criada pelo
`edenvirt-net` (qualquer interface existente que não seja dele serve, a placa física inclusive). O `--conf` sem `--dry-run` é recusado.

## 7. Reiniciar a máquina

```bash
edenvirt stop lab-tap --force --timeout 3
sudo reboot
```

Entre de novo por SSH e rode:

```bash
systemctl is-active edenvirt-net.service
ip -br link show master br-eden
edenvirt net
```

Esperado: `active`, `tap-eden` de volta na `br-eden` e listado em `edenvirt net`. A VM não liga
sozinha (isso é esperado).

## 8. Limpar

```bash
edenvirt delete lab-tap --disk --yes
sudo ip link delete tap-root
sudo edenvirt-net remove --tap tap-eden
sudo edenvirt-net remove --bridge br-eden
sudo edenvirt-net list
cat /etc/edenvirt/net.conf
```

Esperado: `edenvirt-net list` diz que nada está configurado e o `net.conf` só tem o comentário.
Se existirem as VMs de teste das recusas, apague-as (`edenvirt list`).

## 9. Interface gráfica e mouse (sessão XFCE por xrdp)

Antes, `sudo edenvirt-net setup` de novo (para ter um tap) e `pkill -f
'edenvirt.daemon|bin/edenvirtd'`. No terminal do XFCE:

```bash
edenvirt-gui
```

Em **Nova VM**, escolha "Rede de laboratório (tap)": o campo Tap mostra `tap-eden`; com o campo
vazio o botão Criar fica desligado. Crie `lab-gui-tap`, inicie, confira que fica ligada. Depois
clique em **Mostrar** (abre o `remote-viewer`) e mova o ponteiro para dentro e para fora da
janela: com o shell UEFI o ponteiro fica capturado e `Shift+F12` o solta (esperado, porque o
shell UEFI não usa o `usb-tablet`); com um sistema instalado ele deve entrar e sair livremente. Feche o
`remote-viewer`, confirme que a VM segue ligada, e então desligue e apague a VM e a rede:

```bash
edenvirt stop lab-gui-tap --force --timeout 3
edenvirt delete lab-gui-tap --disk --yes
sudo edenvirt-net remove --tap tap-eden
sudo edenvirt-net remove --bridge br-eden
```
