# Roteiro de teste em lab, EdenVirt 0.8.0 (console serial na GUI)

Objetivo: provar, com KVM real, que o botão **Console serial** mostra o firmware UEFI e um
sistema Linux, aceita teclado, colar e setas, avisa quando o console já está em uso e some limpo
quando a VM desliga. Tudo aqui exige a GUI: só funciona no terminal XFCE dentro da sessão `mstsc`
(túnel no PowerShell: `ssh -L 3390:localhost:3389 edencore@192.168.20.204`, mantido aberto, e
`mstsc` em `localhost:3390`). Passos 1 e 2 rodam no SSH.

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

Esperado: `edenvirt 0.8.0.dev0`, testes verdes, ruff e shellcheck sem saída. O `install.sh --gui`
instala o `pyte`; confira com `~/.local/share/edenvirt/venv/bin/pip show pyte`.

## 2. Preparar uma VM

```bash
edenvirt create ser-a --memory 1024 --cpus 1 --disk 4
edenvirt start ser-a
```

## 3. GUI: console serial do firmware (no terminal XFCE)

Feche qualquer janela antiga do `edenvirt-gui` e abra de novo:

```bash
edenvirt-gui
```

1. Com `ser-a` parada ou sem seleção, **Console serial** está desativado. Selecione `ser-a`
   ligada: o botão fica ativo.
2. Clique em **Console serial**: abre a janela "Console serial: ser-a". Em alguns segundos
   aparece o firmware (`UEFI Interactive Shell`, contagem "Press ESC in N seconds"). A barra
   diz "Conectado".
3. Aperte uma tecla para parar a contagem. Aparece `Shell>` e o cursor (bloco claro).
4. Digite `ifconfig -l` e `Enter`. A saída aparece legível (sem "3h" solto nem caracteres
   estranhos). Digite `help -b`, `Enter`, e role o histórico com o mouse.
5. Botão direito em um texto selecionado: **Copiar**. Digite `echo ` e use **Colar**. Também
   funciona `Ctrl+Shift+V`. Cole um texto de duas linhas: cada linha é executada, sem embaralhar.
6. Seta para cima repete o comando anterior (histórico do shell UEFI).
7. Clique em **Console serial** de novo com a janela aberta: a mesma janela vem para a frente
   (não abre outra).
8. Feche a janela: a VM continua ligada (confira com `edenvirt list`).

## 4. Um cliente por vez

No SSH:

```bash
edenvirt console ser-a --serial
```

Com isso aberto, clique em **Console serial** na GUI. Esperado: a janela abre, mas em ~3 s a
barra mostra "Sem resposta do console... feche-o". Saia do terminal com `Ctrl+]`, feche a janela
e abra de novo: agora responde.

## 5. VM desligando com a janela aberta

Com a janela do console aberta:

```bash
edenvirt stop ser-a --force
```

Esperado: a janela mostra "Desconectado: a VM foi desligada...", o teclado deixa de enviar e a
GUI não trava nem fecha.

## 6. Linux com console serial (opcional, o teste mais realista)

Com uma ISO do Debian ou Ubuntu: `edenvirt edit ser-a --iso ~/isos/ARQUIVO.iso`, ligue e abra o
**Console serial**. No menu do instalador, aperte `Tab`/`e` (GRUB) e acrescente
`console=ttyS0,115200` à linha do kernel. Esperado: o boot e o instalador em modo texto aparecem
na janela, `Tab` e as setas funcionam e `Ctrl+C` chega à VM.

## 7. Limpeza

```bash
edenvirt stop ser-a --force
edenvirt delete ser-a --disk --yes
edenvirt list
ls ~/.local/share/edenvirt/vms/
```

## Checklist de segurança da 0.8.0

- [ ] Nenhum passo exigiu root
- [ ] O console só abre para VM ligada e do seu usuário
- [ ] Fechar a janela não desliga a VM (passo 3.8)
- [ ] Segundo cliente serial gera aviso claro e não trava a GUI (passo 4)
- [ ] VM desligada com a janela aberta não derruba a GUI (passo 5)
- [ ] Texto colado com várias linhas não vira comando da GUI, só digitação na VM (passo 3.5)
