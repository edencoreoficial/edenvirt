# Roteiro de teste em lab, EdenVirt 0.5.0 (renomeação)

Objetivo: provar que a troca de nome não quebrou nada e que a migração da 0.4.0 funciona.
Lab: Debian 13 com KVM real. O terminal SSH serve para tudo, menos a GUI (sessão XFCE por `mstsc`).

## 1. Instalação limpa

Numa cópia nova do repositório, sem nada da 0.4.0 instalada (ou depois do passo 4):

```bash
cd ~/edenvirt
./install.sh --gui --net
edenvirt --version
pytest -q
ruff check . && ruff format --check .
shellcheck install.sh scripts/*.sh scripts/edenvirt-net
```

Esperado: `edenvirt 0.5.0`, testes verdes, ruff e shellcheck sem saída.

## 2. Nada do nome antigo no sistema novo

```bash
grep -rIl --exclude-dir=.git --exclude-dir=.venv --exclude=CHANGELOG.md --exclude=migracao-edenvirt.md edenvm .
ls -l ~/.local/bin | grep -i edenv
ls -ld /usr/local/sbin/edenv* /etc/edenv* /etc/systemd/system/edenv*
```

Esperado: o `grep` lista só `README.md`, `install.sh` (o aviso do nome antigo) e este roteiro, que
citam o nome antigo de propósito; só `edenvirt`, `edenvirtd`, `edenvirt-gui`; `/usr/local/sbin/edenvirt-net`
(root:root, 755), `/etc/edenvirt` e `edenvirt-net.service`.

## 3. Ciclo da CLI

```bash
edenvirt create lab-nat --os linux --memory 1024 --cpus 1 --disk 5
edenvirt start lab-nat
edenvirt list
edenvirt stop lab-nat --force --timeout 3
edenvirt delete lab-nat --disk --yes
ls -ld "$XDG_RUNTIME_DIR/edenvirt" ~/.config/edenvirt ~/.local/state/edenvirt
```

Esperado: ciclo completo, `edenvirt list` sem erro, pastas novas com modo 700 e nenhuma pasta
`edenvm-manager` recriada.

## 4. Migração da 0.4.0 (o caso mais arriscado)

Só se o lab ainda tiver dados com o nome antigo. Crie antes, com a 0.4.0 instalada, uma VM
`lab-mig` (`--network nat`) e desligue-a. Depois siga `docs/migracao-edenvirt.md` do passo 1 ao 7.

Esperado: `edenvirt list` mostra `lab-mig` como `parada`, `edenvirt show lab-mig` mostra o disco em
`~/.local/share/edenvirt/vms/lab-mig/disk.qcow2`, `edenvirt start lab-mig` liga e
`edenvirt delete lab-mig --disk --yes` apaga.

## 5. Rede tap com o novo nome

```bash
sudo edenvirt-net setup --ip 10.99.0.1/24
sudo edenvirt-net setup --ip 10.99.0.1/24
cat /etc/edenvirt/net.conf; ls -l /etc/edenvirt/net.conf
systemctl is-enabled edenvirt-net.service
edenvirt net
edenvirt create lab-tap --os linux --network tap --tap tap-eden
edenvirt start lab-tap && edenvirt stop lab-tap --force --timeout 3
edenvirt delete lab-tap --disk --yes
```

Esperado: repetir o `setup` não muda nada, `net.conf` do root (644), unidade `enabled`, tap listado.
Limpe no fim:

```bash
sudo edenvirt-net remove --tap tap-eden
sudo edenvirt-net remove --bridge br-eden
sudo edenvirt-net list
```

## 6. Daemon sob systemd

Crie `~/.config/systemd/user/edenvirtd.service` conforme `docs/uso-cli.md`, depois:

```bash
systemctl --user daemon-reload
systemctl --user enable --now edenvirtd
edenvirt list
pgrep -af 'edenvirt.daemon|bin/edenvirtd'
```

Esperado: o daemon responde e o `pgrep` o encontra com o novo padrão.

## 7. GUI (sessão XFCE por mstsc)

```bash
edenvirt-gui
```

Esperado: título da janela "EdenVirt", barra de status `edenvirtd 0.5.0 (aceleração kvm)` sem aviso.
Crie, inicie, desligue e apague uma VM pela janela.

## Critério de aprovação

Todos os passos com o resultado esperado. A versão 0.5.0 só é publicada depois disso.
