# Roteiro de teste em lab, EdenVirt 0.11.0 (rede host-only)

Objetivo: provar, com KVM real, que `sudo edenvirt-net hostonly create` monta uma rede isolada,
que cada VM ligada pega um tap livre sozinha, que VM e computador se enxergam, que nada sai para a
LAN nem para a internet e que a rede volta depois de reiniciar. Os passos 1 a 7 rodam no SSH; o
passo 8 usa a GUI (só funciona no terminal XFCE dentro do `mstsc`; túnel no PowerShell:
`ssh -L 3390:localhost:3389 edencore@192.168.20.204`, mantido aberto, e `mstsc` em
`localhost:3390`).

As VMs deste roteiro não precisam de sistema instalado: o firmware UEFI tem `ifconfig` e `ping`,
usados pelo console serial. Regras do UEFI Shell: rode `connect -r` antes de `ifconfig -l`;
`ifconfig -s INTERFACE static IP MASCARA GATEWAY` exige um gateway (`0.0.0.0` é recusado); não
cole texto no console. Para sair do console, `Ctrl+]` não chega no teclado ABNT2: use
`edenvirt console NOME --serial --escape 'ctrl-\'` e saia com `Ctrl+\`.

## 1. Atualizar e rodar os testes

```bash
cd ~/edenvirt
git pull
./install.sh --gui --net
pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'
edenvirt --version
.venv/bin/pip install -e ".[gui,dev]"
.venv/bin/python -m pytest -q
.venv/bin/ruff check . && .venv/bin/ruff format --check .
shellcheck install.sh scripts/*.sh scripts/edenvirt-net
```

Esperado: `edenvirt 0.11.0`, testes verdes, ruff e shellcheck sem saída.

## 2. Estado inicial do computador (para comparar depois)

```bash
cat /proc/sys/net/ipv4/ip_forward
```

```bash
ip route
```

```bash
sudo nft list ruleset | wc -l
```

Anote os três resultados: nada disso pode mudar com a rede host-only.

## 3. Criar a rede

```bash
sudo edenvirt-net hostonly create lab --taps 2
```

```bash
sudo edenvirt-net hostonly list
```

```bash
ip -br addr show ho-lab
```

```bash
ip -br link | grep ht-lab
```

```bash
cat /etc/edenvirt/net.conf
```

```bash
edenvirt net --hostonly
```

Esperado: bridge `ho-lab` com `10.99.0.1/24` (ou o primeiro `10.99.N.1/24` livre), dois taps
`ht-lab-01` e `ht-lab-02`, a rede registrada no `net.conf` e `edenvirt net --hostonly` mostrando
2 taps e 2 livres. Repita o primeiro comando: deve ser idempotente (sem erro).

Confira que nada mudou no computador:

```bash
cat /proc/sys/net/ipv4/ip_forward
```

```bash
ip route
```

```bash
sudo nft list ruleset | wc -l
```

Esperado: iguais aos do passo 2, só com a linha nova de `ho-lab` na tabela de rotas.

## 4. Recusas na criação

Cada comando abaixo deve falhar com mensagem clara:

```bash
edenvirt create vm-x --hostonly fantasma --disk 1
```

```bash
edenvirt create vm-x --network hostonly --disk 1
```

```bash
sudo edenvirt-net hostonly create lab --ip 10.50.0.1/24
```

```bash
sudo edenvirt-net hostonly create 'Lab Grande'
```

```bash
sudo edenvirt-net hostonly delete naoexiste
```

## 5. Duas VMs em taps diferentes e a terceira recusada

```bash
edenvirt create ho-a --hostonly lab --os other --memory 512 --cpus 1 --disk 1
```

```bash
edenvirt create ho-b --hostonly lab --os other --memory 512 --cpus 1 --disk 1
```

```bash
edenvirt create ho-c --hostonly lab --os other --memory 512 --cpus 1 --disk 1
```

```bash
edenvirt show ho-a
```

Esperado: `Rede: hostonly (lab), MAC ...` (a configuração guarda só o nome da rede).

```bash
edenvirt start ho-a
```

```bash
edenvirt net --hostonly
```

```bash
edenvirt start ho-b
```

```bash
edenvirt net --hostonly
```

Esperado: depois da `ho-a`, 1 livre; depois da `ho-b`, 0 livres. A terceira recusa e não liga:

```bash
edenvirt start ho-c
```

Esperado: `todos os 2 taps da rede host-only 'lab' estão em uso` com o comando para aumentar. Desligue
uma e a `ho-c` passa a ligar:

```bash
edenvirt stop ho-a --force
```

```bash
edenvirt start ho-c
```

```bash
edenvirt net --hostonly
```

## 6. VM e computador se enxergam

Com `ho-b` e `ho-c` ligadas, abra o console da `ho-b`:

```bash
edenvirt console ho-b --serial --escape 'ctrl-\'
```

No `Shell>` (uma linha por vez, sem colar):

```
connect -r
ifconfig -l
ifconfig -s eth0 static 10.99.0.12 255.255.255.0 10.99.0.1
ping 10.99.0.1
```

Esperado: respostas do computador e `0% packet loss`. Saia com `Ctrl+\`. Agora do computador:

```bash
ping -c 3 10.99.0.12
```

Esperado: respostas. Repita no console da `ho-c` com `10.99.0.13` e `ping 10.99.0.12`: as duas VMs se
enxergam. Confira que as VMs **não** saem da rede: no `Shell>` da `ho-b`, `ping 8.8.8.8` fica sem
resposta (não há gateway).

Confira também que o QEMU segue com o sandbox completo:

```bash
pgrep -af qemu-system | grep -c "spawn=deny"
```

Esperado: 2 (uma linha por VM ligada).

## 7. Reiniciar o computador

Desligue as VMs, reinicie e confira que a rede voltou:

```bash
edenvirt stop ho-b --force
```

```bash
edenvirt stop ho-c --force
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

```bash
edenvirt start ho-a
```

Esperado: bridge e taps de volta sozinhos, e a VM liga sem recriar nada.

## 8. GUI

Feche qualquer janela antiga do `edenvirt-gui` e abra de novo:

```bash
edenvirt-gui
```

1. **Nova VM**, tipo **Outro**, nome `ho-g`, avance até **Rede**, marque **Opções avançadas** e
   escolha "Só com o computador (host-only)". A lista mostra `lab` e **Avançar** fica ligado. No
   **Resumo** aparece "Só com o computador (host-only) (lab)". **Criar**.
2. Selecione `ho-g`, **Editar**: o campo Rede host-only vem com `lab`. Troque para NAT e **Salvar**,
   depois **Editar** e volte para host-only.

## 9. Exportar, importar e apagar a rede

```bash
edenvirt stop ho-a --force
```

```bash
edenvirt export ho-a ~/ho-a.evm
```

```bash
tar -xOf ~/ho-a.evm manifest.toml | grep -E "version|hostonly"
```

Esperado: `version = 2` e `hostonly = "lab"`. Importe com outro nome (deve manter a rede):

```bash
edenvirt import ~/ho-a.evm --name ho-copia
```

```bash
edenvirt show ho-copia
```

Agora apague a rede. Com VM ligada ela recusa:

```bash
edenvirt start ho-copia
```

```bash
sudo edenvirt-net hostonly delete lab
```

Esperado: recusa citando o tap em uso. Desligue e apague:

```bash
edenvirt stop ho-copia --force
```

```bash
sudo edenvirt-net hostonly delete lab
```

```bash
ip -br link | grep -E "ho-lab|ht-lab"
```

```bash
cat /etc/edenvirt/net.conf
```

Esperado: nenhuma interface `ho-lab` ou `ht-lab-*`, e o `net.conf` sem as linhas da rede. Na GUI
(feche e abra de novo), **Editar** a `ho-g` mostra o campo host-only com `lab (não existe mais neste computador)`
e o **Salvar** desligado (sem alteração). Trocar a rede para outra lista o aviso "nenhuma: rode
'sudo edenvirt-net hostonly create NOME'". Importar
de novo sem a rede deve voltar para NAT com aviso:

```bash
edenvirt import ~/ho-a.evm --name ho-sem-rede
```

Esperado: aviso citando `sudo edenvirt-net hostonly create lab`, e `edenvirt show ho-sem-rede` com
`nat`.

## 10. Limpeza

```bash
for v in ho-a ho-b ho-c ho-g ho-copia ho-sem-rede; do edenvirt stop "$v" --force; edenvirt delete "$v" --disk --yes; done
```

```bash
rm -f ~/ho-a.evm
```

```bash
edenvirt list
```

## Checklist de segurança da 0.11.0

- [ ] Só o `edenvirt-net` pediu root; daemon, CLI, GUI e QEMU rodaram como usuário comum
- [ ] `ip_forward`, rotas e regras de firewall do computador não mudaram
- [ ] A SSH do computador continuou funcionando o tempo todo
- [ ] As VMs não alcançaram a internet nem a LAN pela rede host-only
- [ ] O QEMU manteve o sandbox completo (`spawn=deny`)
- [ ] A terceira VM foi recusada com a ação corretiva e ligou depois que uma desligou
- [ ] Apagar a rede com VM ligada foi recusado, e apagar a rede removeu bridge, taps e registro
