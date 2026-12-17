# Roteiro de teste em lab, EdenVirt 0.6.0 (edição de VM existente)

Objetivo: provar, com KVM real e `qemu-img` real, que `edenvirt edit` e o botão **Editar** alteram
só o que foi pedido, recusam o que é perigoso e desfazem quando devem.
Lab: Debian 13 com KVM. O terminal SSH serve para os passos 1 a 8; o passo 9 (GUI) só funciona no
terminal XFCE dentro da sessão `mstsc`.

## 1. Atualizar e rodar os testes

```bash
cd ~/edenvm-manager
git pull
./install.sh --gui --net
systemctl --user restart edenvirtd
edenvirt --version
python -m pytest -q
ruff check . && ruff format --check .
shellcheck install.sh scripts/*.sh scripts/edenvirt-net
```

Esperado: `edenvirt 0.6.0` (ou `0.6.0.dev0` antes da release), testes verdes (o teste com
`qemu-img` real roda aqui, porque o pacote `qemu-utils` está instalado), ruff e shellcheck sem
saída. Sem o `restart`, o daemon antigo continua em memória e recusa `edit`.

## 2. Preparar uma VM de teste

```bash
edenvirt create lab-edit --memory 1024 --cpus 1 --disk 4
edenvirt start lab-edit
edenvirt edit lab-edit --memory 2048
```

Esperado: a VM sobe (cria o disco no primeiro `start`); a edição é **recusada** com
`desligue a VM 'lab-edit' antes de editá-la`. Depois:

```bash
edenvirt stop lab-edit --force
edenvirt status lab-edit
```

Esperado: `stopped`.

## 3. Memória, CPUs e idempotência

```bash
edenvirt edit lab-edit --memory 2048 --cpus 2
edenvirt edit lab-edit --memory 2048 --cpus 2
edenvirt show lab-edit
ls ~/.config/edenvirt/vms/ | grep lab-edit
```

Esperado: a primeira mostra só o que mudou (se a memória já foi alterada no passo 2, só `CPUs: 1 -> 2`); a segunda diz
`nada a alterar`; o `show` mostra os valores novos; existe `lab-edit.toml.bak`.

Entradas inválidas não podem mudar nada:

```bash
edenvirt edit lab-edit --cpus 0
edenvirt edit lab-edit --memory 64
edenvirt edit lab-edit
edenvirt show lab-edit
```

Esperado: as três primeiras terminam com erro (código 1) e mensagem clara; o `show` segue com
2048 MB e 2 CPUs.

## 4. ISO: montar, trocar, ejetar

```bash
cd ~
ls *.iso ~/isos/*.iso 2>/dev/null
edenvirt edit lab-edit --iso /caminho/da/sua.iso
edenvirt edit lab-edit --iso /caminho/que/nao/existe.iso
edenvirt edit lab-edit --iso relativa.iso   # relativa a pasta atual; só falha se o arquivo não existir
edenvirt edit lab-edit --no-iso
edenvirt show lab-edit | grep -i iso
```

Esperado: montar mostra `ISO: nenhuma -> /caminho/da/sua.iso`; os dois seguintes são recusados (o caminho relativo é convertido para absoluto a partir da pasta atual e só falha porque o arquivo não existe);
ejetar mostra `ISO: ... -> nenhuma`. Com a ISO montada, `edenvirt start lab-edit` e
`edenvirt console lab-edit` (XFCE) devem mostrar o instalador; depois `edenvirt stop lab-edit --force`.

## 5. Rede: nat, tap e recusas

```bash
sudo edenvirt-net setup           # só se ainda não existir tap (veja docs/rede-tap.md)
edenvirt net
edenvirt edit lab-edit --tap tap-eden
edenvirt show lab-edit | grep -i rede
edenvirt edit lab-edit --network nat
edenvirt edit lab-edit --network nat --tap tap-eden
edenvirt edit lab-edit --network tap
edenvirt edit lab-edit --tap tap-que-nao-existe
edenvirt edit lab-edit --network bridge
edenvirt show lab-edit | grep -i rede
```

Esperado: `--tap` sozinho muda para tap e o `show` mostra `tap (tap-eden)`; o MAC não muda ao
trocar de modo (compare o `show` antes e depois); voltar para nat funciona; as quatro últimas
recusas dizem, respectivamente: `--tap só vale com a rede em modo tap`, que falta o tap, que o
tap não existe (com a dica do `edenvirt-net setup`) e que bridge foi substituído por tap. O `show`
final continua em `nat`. Nenhum dos passos pede `sudo`, exceto o `setup` inicial.

## 6. Aumento de disco (qemu-img real)

```bash
DISK=$(edenvirt show lab-edit --json | python3 -c 'import json,sys; print(json.load(sys.stdin)["disk"]["path"])')
qemu-img info "$DISK" | grep "virtual size"
edenvirt edit lab-edit --disk-size 2
edenvirt edit lab-edit --disk-size 4
echo "exit=$?"
edenvirt edit lab-edit --disk-size 8 < /dev/null
edenvirt edit lab-edit --disk-size 8
qemu-img info "$DISK" | grep "virtual size"
qemu-img check "$DISK"
```

Esperado: `virtual size: 4 GiB` no começo; `--disk-size 2` recusado (`só pode aumentar`);
`--disk-size 4` responde `nada a alterar` com `exit=0`; o aumento sem terminal interativo é
recusado e manda usar `--yes`; o aumento com terminal pergunta `Digite 'sim'`: responda `nao`
(`Cancelado`, nada muda) e repita respondendo `sim`. O aviso final diz para estender a partição
dentro da VM. `virtual size: 8 GiB` e `qemu-img check` sem erros. Em script: `--disk-size 12 --yes`.

Com snapshot (o caso que decidimos permitir com aviso):

```bash
edenvirt snapshot create lab-edit antes
edenvirt edit lab-edit --disk-size 12 --yes
qemu-img info "$DISK" | grep "virtual size"
edenvirt snapshot apply lab-edit antes
qemu-img info "$DISK" | grep "virtual size"
qemu-img check "$DISK"
```

Esperado: o aumento mostra o aviso sobre snapshot; depois de restaurar `antes`, o tamanho volta
a 8 GiB (o de quando o snapshot foi criado) e `edenvirt show` passa a mostrar 8 GB também; `qemu-img check` sem erros. Esse é o comportamento
documentado, não um defeito.

## 7. Desfazer

```bash
edenvirt edit lab-edit --memory 3072
edenvirt edit lab-edit --undo
edenvirt edit lab-edit --undo --cpus 4
```

Esperado: o `--undo` mostra `restaurada para a configuração anterior` e
`Memória: 3072 MB -> 2048 MB`; o último é recusado (`desfazer não pode ser combinado com outras
alterações`). Depois de um aumento de disco, `--undo` restaura o resto, mas mantém o tamanho novo
do disco e avisa `O aumento do disco não é desfeito`.

## 8. Saída `--json` e daemon

```bash
edenvirt edit lab-edit --cpus 3 --json
edenvirt edit lab-edit --cpus 3 --json
```

Esperado: a primeira tem `"changed": true` e `"changes": {"cpus": [2, 3]}`; a segunda
`"changed": false`. As VMs ligadas durante os testes não podem ter sido afetadas por nenhuma
edição (nenhuma edição de VM ligada foi aceita).

## 9. GUI (terminal XFCE da sessão mstsc)

Lembrete: sem a sessão gráfica a GUI falha com "sem ambiente gráfico". Túnel no PowerShell:
`ssh -L 3390:localhost:3389 edencore@192.168.20.204`, depois `mstsc` em `localhost:3390`.

```bash
edenvirt-gui
```

Verificar, na ordem:

1. Com `lab-edit` parada, **Editar** está ativo. Ligue a VM: o botão fica desativado. Desligue.
2. Em **Editar**: nome, sistema e firmware estão travados; **Salvar** começa desligado com
   `Nenhuma alteração.`; o campo de disco não aceita valor menor que o atual.
3. Mude a memória e salve: o painel Detalhes mostra o valor novo sem reabrir a janela.
4. Aumente o disco: aparece a pergunta de confirmação; **Não** cancela sem mudar nada; **Sim**
   aumenta e mostra o aviso sobre estender a partição (e sobre snapshots, se houver).
5. Apague o campo da ISO e salve: a ISO é ejetada (`ISO: -` nos Detalhes).
6. Mude para a rede tap com um tap seu e salve; escolha um tap inexistente digitando o nome:
   a GUI mostra o erro do daemon e a VM continua em nat.

## 10. Limpeza

```bash
edenvirt delete lab-edit --disk --yes
edenvirt list
```

Esperado: lista vazia. Se criou tap só para o teste, remova com `sudo edenvirt-net remove --tap NOME` e `sudo edenvirt-net remove --bridge BR`.

## Checklist de segurança da 0.6.0

- [ ] VM ligada ou pausada recusa `edit` (passo 2) e a GUI desativa o botão (passo 9.1)
- [ ] Entrada inválida não grava nada nem mexe no disco (passo 3)
- [ ] ISO inexistente ou de caminho relativo recusada (passo 4)
- [ ] Tap inexistente e modo bridge recusados (passo 5)
- [ ] Disco nunca reduz; aumento pede confirmação e `--yes` só no script (passo 6)
- [ ] `qemu-img check` limpo depois de aumentar, com e sem snapshot (passo 6)
- [ ] `--undo` restaura pelo `.bak` e não combina com outras opções (passo 7)
- [ ] Nenhum passo da edição exigiu root
- [ ] `edenvirt-net` e o QEMU das VMs ligadas não foram tocados
