# Migração do edenvm-manager para o EdenVirt (0.5.0)

Na 0.5.0 o projeto passou a se chamar **EdenVirt**. Os comandos, os pacotes, as pastas e as
variáveis de ambiente mudaram de nome. Não há migração automática: o programa não mexe em dados
seus sem você pedir. Quem instalou a 0.4.0 ou anterior segue os passos abaixo uma vez.

## O que mudou

| Antes | Agora |
|---|---|
| `edenvm`, `edenvmd`, `edenvm-gui` | `edenvirt`, `edenvirtd`, `edenvirt-gui` |
| `edenvm-net` (`/usr/local/sbin`) e `edenvm-net.service` | `edenvirt-net` e `edenvirt-net.service` |
| `~/.config/edenvm-manager` | `~/.config/edenvirt` |
| `~/.local/share/edenvm-manager` (VMs e ambiente virtual) | `~/.local/share/edenvirt` |
| `~/.local/state/edenvm-manager` | `~/.local/state/edenvirt` |
| `/etc/edenvm-manager/net.conf` | `/etc/edenvirt/net.conf` |
| `EDENVM_ACCEL`, `EDENVM_ESCAPE`, `EDENVM_NO_AUTOSTART` | `EDENVIRT_ACCEL`, `EDENVIRT_ESCAPE`, `EDENVIRT_NO_AUTOSTART` |
| Repositório `edencoreoficial/edenvm-manager` | `edencoreoficial/edenvirt` (o GitHub redireciona o endereço antigo) |

## Segurança

- O arquivo `/etc/edenvirt/net.conf` continua do root, modo 644, e o `edenvirt-net` o recusa se
  não for assim. Por isso o passo da rede abaixo recria o arquivo com o próprio `edenvirt-net`, em
  vez de copiar o antigo.
- O disco de cada VM está gravado com caminho absoluto no TOML da VM. Mover só a pasta deixaria a
  VM apontando para o disco antigo. O passo 3 corrige o caminho e guarda uma cópia de segurança.

## Passo a passo

Faça com todas as VMs desligadas (`edenvm list` mostra `parada` em todas).

1. Pare o daemon antigo e a unidade systemd de usuário, se você usava:

```bash
systemctl --user disable --now edenvmd 2>/dev/null || true
pkill -f 'edenvm_manager.daemon|bin/edenvmd' || true
```

2. Apague só o ambiente virtual antigo (ele tem caminhos fixos e não funciona depois de movido; o
   `install.sh` cria outro) e mova as pastas de dados. Discos, snapshots e configurações ficam:

```bash
rm -rf ~/.local/share/edenvm-manager/venv
mv ~/.config/edenvm-manager ~/.config/edenvirt
mv ~/.local/share/edenvm-manager ~/.local/share/edenvirt
mv ~/.local/state/edenvm-manager ~/.local/state/edenvirt
```

3. Corrija o caminho do disco gravado em cada VM (a cópia fica em `~/edenvm-toml-backup`):

```bash
mkdir -p ~/edenvm-toml-backup && cp -a ~/.config/edenvirt/vms/. ~/edenvm-toml-backup/
sed -i 's#/edenvm-manager/#/edenvirt/#g' ~/.config/edenvirt/vms/*.toml ~/.config/edenvirt/vms/*.toml.bak 2>/dev/null || true
```

4. Remova os comandos antigos e instale os novos, na pasta do repositório atualizado:

```bash
rm -f ~/.local/bin/edenvm ~/.local/bin/edenvmd ~/.local/bin/edenvm-gui
git pull
./install.sh --gui
```

5. Se você usava a unidade systemd do daemon, recrie com o novo nome (exemplo em
   [uso-cli.md](uso-cli.md)) e apague a antiga:

```bash
rm -f ~/.config/systemd/user/edenvmd.service
systemctl --user daemon-reload
```

6. Se você usava a rede de laboratório (modo `tap`), troque o componente com root:

```bash
sudo systemctl disable --now edenvm-net.service
sudo edenvm-net remove --tap tap-eden
sudo edenvm-net remove --bridge br-eden
sudo rm -f /usr/local/sbin/edenvm-net /etc/systemd/system/edenvm-net.service
sudo rm -rf /etc/edenvm-manager
sudo systemctl daemon-reload
./install.sh --net
sudo edenvirt-net setup --ip 10.99.0.1/24
```

Ajuste os nomes do tap e da bridge se você usou outros. Para ver os que existem, rode
`sudo edenvm-net list` antes de remover.

7. Confira:

```bash
edenvirt --version
edenvirt list
```

Esperado: `edenvirt 0.5.0` e as suas VMs listadas como `parada`. Ligue uma delas para confirmar o
disco. Se algo falhar, os TOML originais estão em `~/edenvm-toml-backup`.

## Solução de problemas

**Sintoma:** `edenvirt list` mostra a VM mas `edenvirt start` diz que o disco não existe.
**Causa raiz:** o TOML ainda aponta para `~/.local/share/edenvm-manager`.
**Ação corretiva:** rode o `sed` do passo 3 de novo e confira com `edenvirt show NOME`.
**Prevenção:** faça o passo 3 logo depois de mover as pastas.

**Sintoma:** `edenvirt-net` recusa o arquivo de configuração.
**Causa raiz:** o `net.conf` foi copiado à mão e não pertence ao root ou outros podem gravar.
**Ação corretiva:** não copie; apague `/etc/edenvirt/net.conf` e rode `sudo edenvirt-net setup`.
**Prevenção:** deixe o `edenvirt-net` criar o arquivo.
