# Uso da interface gráfica (edenvirt-gui)

A GUI é mais um cliente do daemon `edenvirtd`, igual à CLI. Tudo o que ela faz passa pela mesma
API, com as mesmas validações, e as VMs que você cria numa aparecem na outra.

## Instalação

```bash
./install.sh --gui
```

A opção `--gui` instala, além do padrão, o PySide6 no ambiente virtual e as bibliotecas do
sistema que o Qt precisa (pede `sudo` só para isso). Cria também o comando `edenvirt-gui` em
`~/.local/bin`. Sem `--gui`, o comando existe mas avisa que falta o PySide6.

## Abrir

Numa sessão com tela (desktop, ou área de trabalho remota):

```bash
edenvirt-gui
```

A GUI recusa rodar como root e sem ambiente gráfico. Ela sobe o daemon sozinha, se preciso, e a
barra de status mostra a versão do daemon e a aceleração em uso. Se o daemon em execução for de
outra versão que a GUI (comum depois de atualizar o código), a barra avisa e mostra o comando
`pkill -f 'edenvirt.daemon|bin/edenvirtd'` para trocá-lo; as VMs ligadas não são afetadas.

## Atualizar depois de um `git pull`

O comando `edenvirt-gui` em `~/.local/bin` usa a cópia instalada por `install.sh`, não a pasta do
repositório. Depois de atualizar o código, rode de novo `./install.sh --gui` e troque o daemon
(`pkill -f 'edenvirt.daemon|bin/edenvirtd'`; ele sobe sozinho na próxima abertura). Sem isso você continua
executando a versão antiga.

Para fechar, use o X da janela ou `Ctrl+C` no terminal onde ela foi aberta. Evite `Ctrl+Z`: ele
suspende o processo e a janela fica congelada (retome com `fg` ou encerre com `kill %1`).

## A janela

- **Lista de VMs:** nome, sistema, memória, CPUs e estado. Atualiza a cada 3 segundos, então
  mudanças feitas pela CLI aparecem sozinhas.
- **Barra de ações:** só ficam ativas as ações que fazem sentido para o estado da VM
  selecionada.

| Estado | Ações liberadas |
|---|---|
| parada | Iniciar, Editar, Renomear, Apagar, snapshots |
| ligada | Desligar, Forçar desligamento, Pausar, Mostrar |
| pausada | Retomar, Forçar desligamento |

Durante uma operação em andamento, as ações daquela VM ficam desativadas até ela terminar.

- **Detalhes:** configuração da VM selecionada (disco, rede, firmware, ISO).
- **Snapshots:** criar, restaurar e apagar. Só com a VM desligada, porque o `qemu-img` recusa
  alterar um disco em uso. Restaurar pede confirmação, pois substitui o estado atual do disco.

## Nova VM

O formulário valida enquanto você digita e só libera **Criar** quando tudo está correto: nome
(1 a 32 caracteres entre a-z, 0-9, `-` e `_`), memória, CPUs, disco, ISO existente (opcional),
firmware UEFI ou BIOS, e rede NAT ou "Rede de laboratório (tap)" (escolha um dos seus taps na
lista; veja [rede-tap.md](rede-tap.md) para criá-los), mais a **Rede interna** opcional (segunda
placa, só entre VMs; **Nova...** cria a rede na hora; veja [redes-internas.md](redes-internas.md)). A validação
repete a do daemon, que confere tudo de novo ao receber o pedido.

## Editar

Com a VM parada, **Editar** abre o mesmo formulário da Nova VM, preenchido com a configuração
atual. Nome, sistema e firmware ficam travados (só mudam recriando a VM). Dá para alterar
memória, CPUs, ISO (apague o campo para ejetar), rede e disco. **Salvar** só liga quando algo
mudou e tudo está válido.

O disco só pode aumentar: o campo não aceita valor menor que o atual. Ao salvar um aumento, a GUI
pede confirmação e, depois, lembra que é preciso estender a partição dentro da VM. Se a VM tiver
snapshots, avisa que restaurar um snapshot criado antes do aumento devolve o disco ao tamanho
antigo. Para desfazer uma edição, use `edenvirt edit NOME --undo` na CLI.

## Renomear

Com a VM parada, **Renomear** pergunta o novo nome e confere na hora se é válido e se está livre.
Move a pasta de dados da VM junto (disco e firmware) e mantém a VM selecionada com o nome novo.
Disco em caminho personalizado fica onde está.

## Mostrar (console gráfico)

Abre o `remote-viewer` no socket SPICE da VM. Precisa do pacote `virt-viewer`. Fechar a janela
do `remote-viewer` não desliga a VM. Por segurança, a GUI só abre o visualizador se o caminho do
socket estiver dentro do diretório de runtime do seu usuário.

Ponteiro do mouse: enquanto a VM está no shell UEFI ou num sistema sem o driver do tablet, o
`remote-viewer` captura o ponteiro. Isso é normal. A janela mostra a dica "Press Shift+F12 to
release pointer", e `Shift+F12` solta o mouse. Com o sistema instalado e o driver do tablet ativo
(a VM já tem um `usb-tablet`), o ponteiro passa a entrar e sair da janela sem captura.

## Desligar e Forçar desligamento

**Desligar** envia o pedido ACPI e espera até 30 segundos. Se o sistema da VM ignorar, a GUI avisa
e sugere **Forçar desligamento**, que pede confirmação porque equivale a tirar da tomada.

## Apagar

Por padrão o disco é mantido. Marcar "Apagar também o disco" pede que você digite o nome da VM,
como na CLI (`--disk`).

## Limites desta versão

- O console gráfico abre numa janela do `remote-viewer`; ainda não é embutido.
- Não há console serial na GUI; use `edenvirt console NOME --serial`.
