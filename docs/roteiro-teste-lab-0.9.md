# Roteiro de teste em lab, EdenVirt 0.9.0 (assistente "Nova VM")

Objetivo: provar, com KVM real, que o assistente cria VMs válidas com as sugestões de cada tipo,
bloqueia entradas inválidas, avisa quando a VM pede mais do que o computador tem e liga a VM
quando pedido. Tudo aqui usa a GUI: só funciona no terminal XFCE dentro da sessão `mstsc`
(túnel no PowerShell: `ssh -L 3390:localhost:3389 edencore@192.168.20.204`, mantido aberto, e
`mstsc` em `localhost:3390`). O passo 1 roda no SSH.

## 1. Atualizar e rodar os testes

```bash
cd ~/edenvirt
git pull
./install.sh --gui --net
systemctl --user restart edenvirtd
edenvirt --version
.venv/bin/pip install -e ".[gui,dev]"
.venv/bin/python -m pytest -q
.venv/bin/ruff check . && .venv/bin/ruff format --check .
shellcheck install.sh scripts/*.sh scripts/edenvirt-net
```

Esperado: `edenvirt 0.9.0.dev0`, testes verdes, ruff e shellcheck sem saída.

## 2. Assistente, caminho feliz (GUI)

Feche qualquer janela antiga do `edenvirt-gui` e abra de novo:

```bash
edenvirt-gui
```

1. **Nova VM** abre o assistente. Passo 1 mostra quatro tipos; "Linux servidor" vem marcado.
   Não há botão **Voltar** no primeiro passo.
2. **Avançar**. Passo 2: com o nome vazio, **Avançar** está desligado. Digite `Inválido!`: aparece
   "nome inválido". Digite o nome de uma VM que já existe: aparece "já existe". Digite `wiz-a`.
3. Em ISO, digite um caminho que não existe: aparece "ISO não encontrada". Apague o campo.
4. **Avançar**. Passo 3: 2048 MB, 2 CPUs, 20 GB, e a linha com a memória e as CPUs do lab.
5. **Avançar** duas vezes. Passo 5 (Resumo) lista nome, tipo, recursos, firmware, rede NAT,
   rede interna nenhuma e ISO nenhuma. Marque **Ligar a VM logo depois de criar** e clique **Criar**.
6. Esperado: `wiz-a` aparece na lista e passa a "ligada". Confira no SSH:

```bash
edenvirt list
```

## 3. Sugestões por tipo e avisos de host

1. **Nova VM**, tipo **Windows**, nome `wiz-win`, **Avançar**: 4096 MB, 2 CPUs, 64 GB. Mude a
   memória para 8192 MB, **Voltar**, **Avançar**: continua 8192 (não perdeu a edição).
2. **Voltar** até o passo 1 e escolha **Outro / genérico**, **Avançar** duas vezes: volta para
   1024 MB, 1 CPU, 10 GB (trocar o tipo reaplica as sugestões).
3. No passo 3 coloque memória acima de 75% do lab (veja o total na linha do computador): aparece
   o aviso de memória em destaque, e **Avançar** continua ligado. Acima do total, o aviso diz
   que a VM não vai ligar. Coloque CPUs acima das do lab: aparece o aviso de CPUs.
4. Cancele o assistente. Esperado: nenhuma VM `wiz-win` criada.

## 4. Rede e opções avançadas

1. **Nova VM**, nome `wiz-b`, avance até o passo 4. As opções avançadas começam fechadas.
2. Marque **Opções avançadas**: aparecem Rede, Tap, Rede interna e Firmware. Escolha "Nenhuma
   (só rede interna)" sem rede interna: aparece "sem rede principal, escolha uma rede interna"
   e **Avançar** desliga. Escolha "Rede de laboratório (tap)" sem tap: aparece a mensagem do tap.
3. Volte a NAT, clique em **Nova...** em Rede interna, digite `lab-wiz`, avance e crie. Esperado:
   a rede `lab-wiz` é criada junto com a VM:

```bash
edenvirt network list
```

4. Repita com **Nova...** digitando `r/r`: aparece "nome inválido" e nada é criado.
5. Desmarque **Opções avançadas**: volta para NAT, sem rede interna e UEFI.

## 5. Editar continua como antes

Com `wiz-b` selecionada e parada: **Editar** abre o formulário único (não o assistente). Mude
a memória, **Salvar**, e confira no painel Detalhes.

## 6. Limpeza

```bash
edenvirt stop wiz-a --force
edenvirt delete wiz-a --disk --yes
edenvirt delete wiz-b --disk --yes
edenvirt network delete lab-wiz
edenvirt list
edenvirt network list
```

## Checklist de segurança da 0.9.0

- [ ] Nenhum passo exigiu root
- [ ] Entradas inválidas (nome, ISO, tap, rede interna) bloqueiam o **Avançar**
- [ ] Avisos de memória e CPUs aparecem, mas não bloqueiam
- [ ] Cancelar o assistente não cria VM nem rede
- [ ] Rede interna nova só é criada se estiver escolhida ao criar a VM
