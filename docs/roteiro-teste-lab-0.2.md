# Roteiro de teste em VM de lab: daemon e CLI (0.2.0)

Nenhuma release sai sem este roteiro concluído. Todos os blocos rodam no **terminal da VM de
lab** (Debian 13 com KVM, a mesma do [roteiro da 0.1.0](roteiro-teste-lab.md)), como usuário
comum, dentro da pasta do projeto. Anote qualquer saída diferente do "Esperado".

## 1. Atualizar e instalar

```bash
cd ~/edenvirt
git pull
./install.sh
./install.sh
```

Esperado: termina com "instalação concluída" nas duas execuções (idempotente), com a linha
"comandos edenvirt e edenvirtd em ~/.local/bin". Se aparecer o aviso de PATH, abra uma nova sessão
ou use `~/.local/bin/edenvirt` nos comandos abaixo.

```bash
ls -l ~/.local/bin/edenvirt ~/.local/bin/edenvirtd
~/.local/bin/edenvirt --version
```

Esperado: dois links apontando para o `venv` do projeto e `edenvirt 0.2.0`.

## 2. Testes automatizados e qualidade

```bash
. .venv/bin/activate
pip install -r requirements-dev.txt && pip install -e .
pytest
ruff check .
shellcheck install.sh scripts/lab_cli_smoke.sh
```

Esperado: `pytest` sem falhas (um teste que sobe o daemon de verdade também roda, porque você
não é root), `ruff` com "All checks passed" e `shellcheck` sem saída. Se não tiver o
`shellcheck`: `sudo apt-get install -y shellcheck`.

## 3. Teste de fumaça da CLI com KVM real

Com o `.venv` do projeto ativo:

```bash
scripts/lab_cli_smoke.sh
```

Esperado: todas as linhas `[ok]` e, no fim, "Teste de fumaça da CLI concluído sem falhas.". O
script cria a VM `lab-cli`, passa por ligar, pausar, retomar, snapshot recusado com a VM ligada,
derrubar o daemon com a VM ligada, snapshots, console recusado com a VM parada e apagar tudo.
Se uma linha falhar, o script mostra a saída do comando e ainda limpa o que criou.

## 4. Console com ISO (precisa de sessão com tela)

Só com ambiente gráfico (desktop da VM ou X11 forwarding). Em servidor puro, pule para 4.1.

```bash
edenvirt create lab-iso --memory 2048 --cpus 2 --disk 10 --iso ~/debian-13.iso
edenvirt start lab-iso
edenvirt console lab-iso
```

Esperado: abre a janela do `remote-viewer` com o instalador. Feche a janela e rode:

```bash
edenvirt stop lab-iso --force --timeout 3
edenvirt delete lab-iso --disk --yes
```

### 4.1 Console serial

```bash
sudo apt-get install -y socat
edenvirt create lab-ser --memory 1024 --cpus 1 --disk 5
edenvirt start lab-ser
edenvirt console lab-ser --serial
```

Esperado: "Console serial. Para sair, aperte Ctrl+]." Pode ficar sem texto (a VM não tem
sistema instalado). Saia com `Ctrl+]` e limpe:

```bash
edenvirt stop lab-ser --force --timeout 3
edenvirt delete lab-ser --disk --yes
```

### 4.2 Tecla de saída alternativa (0.2.1)

```bash
edenvirt create lab-esc --memory 1024 --cpus 1 --disk 5
edenvirt start lab-esc
edenvirt console lab-esc --serial --escape 'ctrl-\'
```

Esperado: "Console serial. Para sair, aperte Ctrl+\." Saia apertando `Ctrl+\` (a tecla `\`
fica à esquerda do `Z` no ABNT2). Teste também a variável e a validação:

```bash
EDENVIRT_ESCAPE=ctrl-q edenvirt console lab-esc --serial
edenvirt console lab-esc --serial --escape 'ctrl-['
```

Esperado: o primeiro mostra "aperte Ctrl+Q" e sai com `Ctrl+Q`; o segundo recusa com
"tecla de saída inválida". Limpe:

```bash
edenvirt stop lab-esc --force --timeout 3
edenvirt delete lab-esc --disk --yes
```

## 5. Testes de falha

### 5.1 Daemon morto com `kill -9`, VM ligada

```bash
edenvirt create lab-kill --memory 1024 --cpus 1 --disk 5
edenvirt start lab-kill
pkill -KILL -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'
ls "$XDG_RUNTIME_DIR"/edenvirt/
edenvirt status lab-kill
```

Esperado: o `ls` ainda mostra `edenvirtd.sock` e `edenvirtd.lock` (sobras do daemon morto), e o
`status` responde `lab-kill: ligada` mesmo assim. O comando sobe um daemon novo, que remove o
socket velho e reconhece a VM.

```bash
edenvirt stop lab-kill --force --timeout 3
edenvirt delete lab-kill --disk --yes
```

### 5.2 Duas instâncias do daemon

```bash
edenvirt list
edenvirtd
```

Esperado: o segundo comando imprime `edenvirtd: o edenvirtd já está em execução para este usuário`
e sai com código 1.

### 5.3 Outro usuário não alcança o socket

```bash
sudo apt-get install -y socat
sudo -u nobody socat - UNIX-CONNECT:"$XDG_RUNTIME_DIR"/edenvirt/edenvirtd.sock </dev/null
```

Esperado: `Permission denied` (o diretório é `700`, o socket é `600`).

### 5.4 Mensagem malformada

```bash
printf 'isto nao e json\n' | socat - UNIX-CONNECT:"$XDG_RUNTIME_DIR"/edenvirt/edenvirtd.sock
printf '{"id":1,"method":"vm.explodir"}\n' | socat - UNIX-CONNECT:"$XDG_RUNTIME_DIR"/edenvirt/edenvirtd.sock
```

Esperado: a primeira resposta tem `"code":"bad_request"`, a segunda `"code":"unknown_method"`.
O daemon continua respondendo depois (`edenvirt list`).

### 5.5 Bridge inexistente

```bash
edenvirt create lab-br --memory 1024 --cpus 1 --disk 5 --network bridge --bridge br-nao-existe
edenvirt start lab-br
echo "código: $?"
edenvirt status lab-br
ls "$XDG_RUNTIME_DIR"/edenvirt/lab-br/
pgrep -af 'qemu-system.*lab-br' || echo "nenhum QEMU"
```

Esperado: o `start` falha com mensagem de erro e código `1`, o `status` diz `parada`, a pasta
não tem `qemu.pid` nem sockets e não há processo do QEMU.

```bash
edenvirt delete lab-br --disk --yes
```

### 5.6 Apagar com VM ligada, e disco que sobra

```bash
edenvirt create lab-del --memory 1024 --cpus 1 --disk 5
edenvirt start lab-del
edenvirt delete lab-del
```

Esperado: erro `desligue a VM 'lab-del' antes de apagá-la`.

```bash
edenvirt stop lab-del --force --timeout 3
edenvirt delete lab-del
edenvirt create lab-del
```

Esperado: o `delete` diz que o disco foi mantido e o `create` seguinte é recusado com
`já existe um disco em ...`.

Remova a pasta sobrante, que guarda o disco mantido:

```bash
rm -r ~/.local/share/edenvirt/vms/lab-del
```

### 5.7 Desligamento que o sistema ignora

```bash
edenvirt create lab-acpi --memory 1024 --cpus 1 --disk 5
edenvirt start lab-acpi
edenvirt stop lab-acpi --timeout 3
```

Esperado (VM sem sistema instalado, que ignora o ACPI): erro com o texto
`Para forçar agora: edenvirt stop lab-acpi --force`. Se a VM desligar mesmo assim, o resultado
também é aceitável: anote.

```bash
edenvirt stop lab-acpi --force --timeout 3
edenvirt delete lab-acpi --disk --yes
```

### 5.8 Daemon recusa root

```bash
sudo "$(command -v edenvirtd)"
```

Esperado: `edenvirtd: não rode como root. Use um usuário comum.` e nenhum socket novo criado em
`/run/user/0`.

## 6. Checklist de segurança antes de release

- [ ] Nenhuma credencial, chave ou IP real no código, nos exemplos ou nos logs
- [ ] Privilégios mínimos: daemon e CLI recusam root, nada pede privilégio além de `/dev/kvm`
- [ ] Entradas validadas (nome ruim, caminho com `..`, parâmetro desconhecido são recusados; passos 3 e 5.4)
- [ ] Socket do daemon com modo `600` em diretório `700` (passo 5.3)
- [ ] Apagar disco exige confirmação ou `--yes` (passos 3 e 5.6)
- [ ] Comportamento em falha testado (passo 5 inteiro)
- [ ] Testado em instalação limpa de Debian estável (passos 1 a 3)
- [ ] Permissões conferidas (com uma VM ligada e o daemon no ar):

```bash
stat -c '%a %n' ~/.config/edenvirt ~/.config/edenvirt/vms \
  ~/.local/state/edenvirt ~/.local/state/edenvirt/* \
  "$XDG_RUNTIME_DIR"/edenvirt "$XDG_RUNTIME_DIR"/edenvirt/edenvirtd.* 2>/dev/null
```

Esperado: `700` nos diretórios e `600` em `edenvirt.log`, `edenvirtd.out`, `edenvirtd.sock`
e `edenvirtd.lock`.

- [ ] O log não tem dados sensíveis:

```bash
cat ~/.local/state/edenvirt/edenvirt.log
```

Esperado: só eventos de ciclo de vida (nome da VM, ação, resultado).

## 7. Opcional: daemon sob systemd

Siga o exemplo de [uso-cli.md](uso-cli.md).
Com a VM `lab-kill` ligada, rode `systemctl --user stop edenvirtd` e confirme que a VM
**continua** ligada (`pgrep -af qemu-system`). Se o QEMU morrer junto, o `KillMode=process` não
está valendo: anote e não lance a documentação do systemd como validada.
