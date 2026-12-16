# Roteiro de teste em VM de lab: GUI (0.3.0)

Nenhuma release sai sem este roteiro concluído. Os passos 1 e 2 rodam no **terminal da VM de
lab** (Debian 13 com KVM). Os passos 3 em diante rodam **dentro de uma sessão gráfica** da mesma
VM (por exemplo XFCE via `xrdp`, como em [uso-cli.md](uso-cli.md)). Anote qualquer saída
diferente do "Esperado".

## 1. Atualizar e instalar com a GUI

```bash
cd ~/edenvm-manager
git pull
./install.sh --gui
./install.sh --gui
~/.local/bin/edenvm-gui --version
```

O `git pull` não atualiza o comando `edenvm-gui` do `~/.local/bin`: é o `install.sh --gui` que
troca a cópia instalada. Se o daemon já estava rodando, troque-o com
`pkill -f edenvm_manager.daemon` (as VMs não são afetadas).

Esperado: "instalação concluída" nas duas execuções e `edenvm-gui 0.3.0`. Se faltar alguma
biblioteca do Qt no passo 3 (erro "Could not load the Qt platform plugin xcb"), anote o nome
que a mensagem citar: a lista do `install.sh` precisa ser ajustada.

## 2. Testes e qualidade

```bash
. .venv/bin/activate
pip install -e ".[gui]"
pytest
ruff check .
shellcheck install.sh scripts/*.sh
```

Esperado: todos os testes passam (os da GUI rodam em modo offscreen, sem tela), `ruff` e
`shellcheck` sem avisos.

## 3. Abrir a GUI

No terminal **da sessão gráfica**:

```bash
edenvm-gui
```

Esperado: a janela abre; a barra de status mostra "edenvmd 0.3.0 (aceleração kvm)"; a lista está
vazia ou mostra as VMs que já existem; só **Nova VM** está ativo.

## 4. Criar, iniciar e desligar

1. Clique em **Nova VM**, digite `lab-gui` e confira que **Criar** só liga com nome válido
   (teste `Maiúscula` e um nome repetido: deve aparecer a mensagem de erro e o botão desligado).
2. Crie com os valores padrão. A VM aparece na lista como "parada".
3. Selecione `lab-gui`: a aba **Detalhes** mostra memória, disco e rede.
4. **Iniciar**: o estado muda para "ligada" em até 3 segundos e as ações mudam (Desligar,
   Forçar, Pausar, Mostrar).
5. **Pausar**, depois **Retomar**: estados "pausada" e "ligada".
6. Na CLI, em outro terminal: `edenvm status lab-gui`. Deve concordar com a GUI.

## 5. Console gráfico (Mostrar)

1. Com a VM ligada, clique em **Mostrar**. Esperado: abre o `remote-viewer` com o shell do UEFI.
2. Digite `help` e Enter dentro da janela: o shell responde. `Shift+F12` solta o mouse.
3. Feche a janela do `remote-viewer`. Esperado: a VM continua "ligada" na GUI.

## 6. Snapshots

1. **Desligar** (ou **Forçar desligamento** se o shell UEFI ignorar o pedido). Estado "parada".
2. Aba **Snapshots**, **Criar**, aceite o nome sugerido. Esperado: o snapshot aparece na lista.
3. Selecione-o e **Restaurar**: aparece a confirmação; confirme. Esperado: mensagem de sucesso.
4. **Apagar** o snapshot, com confirmação: some da lista.
5. Inicie a VM e abra a aba Snapshots: deve mostrar que é preciso desligar a VM, com os
   botões desativados.

## 7. Falhas

1. Com a VM ligada, **Desligar**. O shell UEFI ignora o ACPI: Esperado, aviso com a dica de
   **Forçar desligamento**, e a janela volta a responder.
2. **Forçar desligamento**: pede confirmação; cancele (a VM segue ligada) e depois confirme.
3. No terminal: `pkill -f edenvm_manager.daemon`. Esperado: a barra de status mostra
   "Daemon indisponível" e a janela não trava nem abre diálogos repetidos. A VM continua ligada
   (`pgrep -af qemu-system`). Depois de alguns segundos a GUI sobe o daemon de novo e a lista
   volta.
4. Apague pela CLI (`edenvm delete lab-gui --yes` com a VM parada) enquanto a GUI está aberta:
   a linha some da lista sozinha.

## 8. Apagar e limpeza

1. Selecione `lab-gui` (parada) e **Apagar**. Sem marcar o disco: a VM some e o arquivo
   `~/.local/share/edenvm-manager/vms/lab-gui/disk.qcow2` continua existindo (`ls`).
2. Crie `lab-gui` de novo: a GUI/daemon recusa por já existir um disco. Isso é esperado.
3. Apague o disco à mão: `rm -rf ~/.local/share/edenvm-manager/vms/lab-gui`.
4. Teste também: crie `lab-gui2`, **Apagar** com "Apagar também o disco": o botão só liga ao
   digitar o nome da VM. Confirme e verifique que a pasta não existe mais.

## 8.1 Ajustes da revisão (rodar depois do passo 8)

1. O aviso de daemon de outra versão é coberto por teste automatizado (não há como simular
   um daemon antigo sem instalar outra versão); confira só que, com tudo na mesma versão, a barra
   mostra `edenvmd 0.3.0 (aceleração kvm)` sem aviso.
2. Com a GUI aberta, pelo terminal de onde foi iniciada, aperte `Ctrl+C`. Esperado: a janela
   fecha e o terminal volta ao prompt, sem mensagem de erro.
3. Abra a GUI de novo: o terminal não deve mostrar a linha `qt.qpa.theme.gnome ... portal`.
4. Com a VM ligada que ignora o ACPI (shell do UEFI), **Desligar**: o aviso aparece uma vez só,
   com "Use 'Forçar desligamento' para cortar agora", sem repetir "repita com encerramento forçado".

## 9. Recusas do comando

```bash
edenvm-gui   # num terminal SSH, sem tela
sudo -u root edenvm-gui 2>&1 | head -2
```

Esperado: a primeira diz "sem ambiente gráfico"; a segunda (se o `sudo` rodar), "não rode como
root".
