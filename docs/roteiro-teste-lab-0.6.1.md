# Roteiro de teste em lab, EdenVirt 0.6.1 (renomear VM)

Objetivo: provar, com KVM real, que `edenvirt rename` e o botão **Renomear** mudam o nome sem
perder o disco, os snapshots nem o firmware, recusam o que é perigoso e deixam tudo como estava
quando algo falha. O terminal SSH serve para os passos 1 a 7; o passo 8 (GUI) só funciona no
terminal XFCE dentro da sessão `mstsc`.

## 1. Atualizar e rodar os testes

```bash
cd ~/edenvirt
git pull
./install.sh --gui --net
systemctl --user restart edenvirtd
edenvirt --version
.venv/bin/python -m pytest -q
.venv/bin/ruff check . && .venv/bin/ruff format --check .
shellcheck install.sh scripts/*.sh scripts/edenvirt-net
```

Esperado: `edenvirt 0.6.1` (ou `0.6.1.dev0` antes da release), testes verdes, ruff e shellcheck sem
saída. Sem o `restart`, o daemon antigo continua em memória e não conhece `rename`.

## 2. Preparar uma VM com disco e firmware reais

```bash
edenvirt create lab-ren --memory 1024 --cpus 1 --disk 4
edenvirt start lab-ren
edenvirt stop lab-ren --force
edenvirt snapshot create lab-ren marco
ls -l ~/.local/share/edenvirt/vms/lab-ren/
edenvirt show lab-ren | grep -iE "disco|rede"
```

Esperado: a pasta tem `disk.qcow2` e `OVMF_VARS.fd`; anote o MAC do `show`.

## 3. Renomear com a VM ligada é recusado

```bash
edenvirt start lab-ren
edenvirt rename lab-ren lab-novo
edenvirt stop lab-ren --force
```

Esperado: erro `desligue a VM 'lab-ren' antes de renomeá-la`, e nada muda.

## 4. Renomear de verdade

```bash
edenvirt rename lab-ren lab-novo
edenvirt list
ls -l ~/.local/share/edenvirt/vms/
ls ~/.config/edenvirt/vms/
edenvirt show lab-novo
edenvirt snapshot list lab-novo
```

Esperado: `VM 'lab-ren' renomeada para 'lab-novo'.`; a lista só tem `lab-novo`; a pasta de dados
é `lab-novo` (com `disk.qcow2` e `OVMF_VARS.fd`) e a antiga sumiu; só existe `lab-novo.toml`
(sem `lab-ren.toml` nem `.bak` antigo); o `show` traz o disco em `.../vms/lab-novo/disk.qcow2`,
o mesmo MAC e o mesmo tamanho; o snapshot `marco` continua na lista.

## 4b. A VM renomeada liga e usa o firmware e o disco

```bash
edenvirt start lab-novo
edenvirt status lab-novo
edenvirt stop lab-novo --force
qemu-img check ~/.local/share/edenvirt/vms/lab-novo/disk.qcow2
```

Esperado: `ligada`, depois parada, e `No errors were found on the image`.

## 5. Recusas

```bash
edenvirt create lab-b --memory 512 --cpus 1 --disk 1
edenvirt rename lab-novo lab-b
edenvirt rename lab-novo lab-novo
edenvirt rename lab-novo Maiuscula
edenvirt rename lab-novo ../fora
edenvirt rename fantasma outra
mkdir ~/.local/share/edenvirt/vms/sobra
edenvirt rename lab-novo sobra
rmdir ~/.local/share/edenvirt/vms/sobra
edenvirt list
```

Esperado: cada comando termina com erro claro, respectivamente: nome já usado por outra VM, nome
igual ao atual, nome inválido, nome inválido, VM não encontrada, e pasta de dados já existente.
A lista continua com `lab-b` e `lab-novo`, sem alteração.

## 6. Rede e ISO sobrevivem ao renomear

```bash
edenvirt edit lab-novo --tap tap-eden
touch /tmp/ren.iso
edenvirt edit lab-novo --iso /tmp/ren.iso
edenvirt rename lab-novo lab-final
edenvirt show lab-final | grep -iE "rede|iso"
edenvirt edit lab-final --network nat --no-iso
```

Esperado: depois do rename, o `show` ainda mostra `tap (tap-eden)` e `/tmp/ren.iso`, com o mesmo
MAC.

## 7. Backup da edição fica no nome antigo (comportamento documentado)

```bash
edenvirt edit lab-final --memory 2048
edenvirt rename lab-final lab-z
edenvirt edit lab-z --undo
```

Esperado: o `--undo` é recusado (`não há backup da VM 'lab-z'`): o backup pertencia ao nome
antigo. Isso está documentado e é esperado.

## 8. GUI (terminal XFCE da sessão mstsc)

Lembrete: sem a sessão gráfica a GUI falha com "sem ambiente gráfico". Túnel no PowerShell:
`ssh -L 3390:localhost:3389 edencore@192.168.20.204`, depois `mstsc` em `localhost:3390`.

```bash
edenvirt-gui
```

Verificar, na ordem:

1. Com `lab-z` parada, **Renomear** está ativo. Ligue a VM: o botão fica desativado. Desligue.
2. **Renomear** pergunta o novo nome, preenchido com o atual. Digite o nome de outra VM (`lab-b`)
   e confirme: aparece um aviso de que já existe, e nada muda.
3. Digite `Inválido!`: aviso de nome inválido.
4. Cancele o diálogo: nada acontece.
5. Digite `lab-gui` e confirme: a tabela mostra `lab-gui`, a linha continua selecionada e os
   Detalhes mostram o nome novo, o disco em `.../vms/lab-gui/disk.qcow2` e o mesmo MAC.
6. Ligue e desligue a `lab-gui` para confirmar que o disco e o firmware seguem utilizáveis.

## 9. Limpeza

```bash
edenvirt delete lab-gui --disk --yes
edenvirt delete lab-b --disk --yes
edenvirt list
ls ~/.local/share/edenvirt/vms/ ~/.config/edenvirt/vms/
```

Esperado: lista vazia e as duas pastas sem sobras de `lab-ren`, `lab-novo`, `lab-final` ou
`lab-z`.

## Checklist de segurança da 0.6.1

- [ ] VM ligada recusa `rename` (passo 3) e a GUI desativa o botão (passo 8.1)
- [ ] Nome inválido, igual, já usado e pasta de dados existente são recusados sem alterar nada (passo 5)
- [ ] Nome com `../` é recusado (passo 5)
- [ ] Disco, firmware, snapshot e MAC sobrevivem ao renomear (passos 4, 4b e 6)
- [ ] `qemu-img check` limpo depois do renomear (passo 4b)
- [ ] Nenhum passo exigiu root
