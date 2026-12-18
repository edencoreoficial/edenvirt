# Roteiro de teste em lab, EdenVirt 0.7.0 (redes internas)

Objetivo: provar, com KVM real e QEMU do Debian 13, que duas VMs ligadas à mesma rede interna
trocam quadros pelo switch, que o switch sobe e desce sozinho, que sobrevive a reiniciar o daemon
e que tudo o que é perigoso é recusado. Passos 1 a 8 rodam no terminal SSH; o passo 9 (GUI) só
funciona no terminal XFCE dentro da sessão `mstsc` (túnel: `ssh -L 3390:localhost:3389
edencore@192.168.20.204` no PowerShell, mantido aberto, e `mstsc` em `localhost:3390`).

As VMs deste roteiro não precisam de sistema instalado: o firmware UEFI tenta obter DHCP pela
rede ao iniciar, e o script de escuta mostra esses quadros. Isso prova que cada placa interna
chega ao switch e que o switch entrega o tráfego.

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

Esperado: `edenvirt 0.7.0.dev0` (ou `0.7.0` na release), testes verdes, ruff e shellcheck sem saída.

## 2. Criar a rede e as VMs

```bash
edenvirt network list
edenvirt network create lab1
edenvirt network create lab1
edenvirt network create ../fora
edenvirt create net-a --memory 512 --cpus 1 --disk 2 --internal lab1
edenvirt create net-b --memory 512 --cpus 1 --disk 2 --network none --internal lab1
edenvirt show net-a
edenvirt show net-b
edenvirt network list
```

Esperado: a lista vazia no começo ("Nenhuma rede interna"); o segundo `create` recusa ("já
existe"); `../fora` recusa nome inválido; `show net-a` mostra a rede NAT e `Rede int.: lab1` com um
MAC; `show net-b` mostra `Rede: nenhuma` e a rede interna; `network list` mostra `lab1` parada
com as duas VMs.

## 3. Recusas de configuração

```bash
edenvirt create net-c --disk 2 --internal fantasma
edenvirt create net-c --disk 2 --network none
edenvirt edit net-a --internal fantasma
edenvirt network delete lab1
edenvirt list
```

Esperado: "a rede interna 'fantasma' não existe" (com o comando para criar); "sem rede principal,
a VM precisa de uma rede interna"; `delete` recusa ("em uso pelas VMs: net-a, net-b"); nenhuma
VM `net-c` criada.

## 4. Ligar as duas VMs e escutar a rede

Terminal A (fica escutando por 90 s):

```bash
python3 ~/edenvirt/scripts/lab_sniff_internal.py lab1 90
```

Se aparecer "sem switch ativo", é normal antes de ligar a primeira VM: ligue a `net-a` primeiro
(terminal B) e repita o comando do terminal A em seguida.

Terminal B:

```bash
edenvirt start net-a
edenvirt network list
ls -l $XDG_RUNTIME_DIR/edenvirt/.net/lab1/
pgrep -af "edenvirt.backend.switch"
edenvirt start net-b
```

Esperado: depois do `start net-a`, `network list` mostra `lab1` **ativa**; o socket
`switch.sock` tem modo `srw-------` e a pasta é `drwx------`; existe um processo
`python -m edenvirt.backend.switch --socket .../lab1/switch.sock`. No terminal A aparecem linhas
`origem ... destino ff:ff:ff:ff:ff:ff tipo 0x...` com o MAC da placa interna de **cada** VM (compare
com `edenvirt show net-a` e `show net-b`) e, no fim, `2 origens`. O sniffer recebe porque
broadcast vai a todos os clientes do switch.

## 5. Isolamento entre redes

```bash
edenvirt network create lab2
edenvirt create net-d --memory 512 --cpus 1 --disk 2 --network none --internal lab2
edenvirt start net-d
python3 ~/edenvirt/scripts/lab_sniff_internal.py lab2 40
pgrep -af "edenvirt.backend.switch"
```

Esperado: o sniffer da `lab2` mostra só o MAC da `net-d` (nenhum MAC de `net-a` ou `net-b`); há
dois processos switch, um por rede.

## 6. Reiniciar o daemon não derruba a rede

```bash
systemctl --user restart edenvirtd
edenvirt list
edenvirt network list
pgrep -af "edenvirt.backend.switch"
python3 ~/edenvirt/scripts/lab_sniff_internal.py lab1 15
```

Esperado: as VMs seguem `running`, as redes seguem ativas com os mesmos processos, e o sniffer
ainda conecta.

## 7. O switch some sozinho

```bash
edenvirt stop net-d --force
edenvirt stop net-a --force
edenvirt stop net-b --force
sleep 6
edenvirt network list
pgrep -af "edenvirt.backend.switch" || echo "nenhum switch"
ls $XDG_RUNTIME_DIR/edenvirt/.net/lab1/
```

Esperado: as duas redes aparecem **paradas**, "nenhum switch" e a pasta `lab1` sem
`switch.sock` (só o `switch.log`).

## 8. Editar, desfazer e apagar

```bash
edenvirt edit net-a --internal lab2
edenvirt edit net-a --internal lab2
edenvirt edit net-a --undo
edenvirt edit net-a --no-internal
edenvirt show net-a
edenvirt edit net-b --network nat
edenvirt show net-b
edenvirt network delete lab2
edenvirt network list
```

Esperado: a 1ª edição mostra `Rede interna: lab1 -> lab2`; a repetida diz "nada a alterar"; o
`--undo` volta para `lab1`; `--no-internal` remove a placa (`show` sem `Rede int.`); `net-b` com
`--network nat` mantém a rede interna e ganha NAT; `net-d` ainda usa a `lab2`, então o
`delete lab2` é recusado (apague a `net-d` antes, ou tire a rede dela).

```bash
edenvirt delete net-d
edenvirt network delete lab2
edenvirt network list
```

Esperado: depois de apagar a `net-d`, a `lab2` é apagada e a lista mostra só a `lab1`.

## 9. GUI (no terminal XFCE da sessão `mstsc`)

Feche qualquer janela antiga do `edenvirt-gui` e abra de novo (janela aberta mantém o código
antigo):

```bash
edenvirt-gui
```

1. **Nova VM**: o campo **Rede interna** aparece com "Nenhuma" e `lab1`. Escolha `lab1`, nome
   `net-gui`, e crie. Detalhes mostram `Rede int.: lab1`.
2. **Editar** a `net-gui`: o campo vem com `lab1`. Clique em **Nova...**, digite `lab3` e salve:
   a rede `lab3` é criada (confira com `edenvirt network list`) e a VM passa a usá-la.
3. **Nova...** com `Inválido!`: mensagem de nome inválido, nada é criado.
4. Em **Editar**, escolha "Nenhuma" e salve: a VM perde a placa interna.
5. Mude **Rede** para "Nenhuma (só rede interna)" sem escolher rede interna: o botão Salvar
   desliga e a mensagem pede uma rede interna.

## 10. Limpeza

```bash
edenvirt delete net-gui --disk --yes
edenvirt delete net-a --disk --yes
edenvirt delete net-b --disk --yes
edenvirt network delete lab1
edenvirt network delete lab3
edenvirt network list
edenvirt list
```

Esperado: tudo vazio e `ls ~/.config/edenvirt/networks/` sem arquivos.

## Checklist de segurança da 0.7.0

- [ ] Nenhum passo exigiu root
- [ ] Socket do switch `600` e pasta `700` (passo 4)
- [ ] Redes diferentes não se enxergam (passo 5)
- [ ] Reiniciar o daemon não derruba VMs nem rede (passo 6)
- [ ] O switch sai sozinho e remove o socket (passo 7)
- [ ] Nome com `../`, rede inexistente, rede em uso e `none` sem rede interna são recusados (passos 2, 3 e 8)
- [ ] VMs sem rede interna continuam iguais (`show` sem a linha `Rede int.`)
