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

- **Lista de VMs** (à esquerda): nome, sistema, memória, CPUs e estado. Atualiza a cada 3
  segundos, então mudanças feitas pela CLI aparecem sozinhas.
- **Nova VM** e **Importar** ficam na faixa do topo.
- **Painel da VM** (à direita): mostra os botões que fazem sentido para o estado da VM. Ponte,
  Renomear, Clonar, Exportar, Forçar desligamento e Apagar ficam no menu **Mais**.

| Estado | Ações liberadas |
|---|---|
| parada | Iniciar, Editar, Renomear, Clonar, Exportar, Apagar, snapshots |
| ligada | Desligar, Forçar desligamento, Pausar, Mostrar |
| pausada | Retomar, Forçar desligamento |

Durante uma operação em andamento, as ações daquela VM ficam desativadas até ela terminar.

- **Detalhes:** configuração da VM selecionada (disco, rede, firmware, ISO).
- **Snapshots:** criar, restaurar e apagar. Só com a VM desligada, porque o `qemu-img` recusa
  alterar um disco em uso. Restaurar pede confirmação, pois substitui o estado atual do disco.

## Nova VM

**Nova VM** abre um assistente em cinco passos. **Avançar** só liga quando o passo está válido, e
dá para voltar a qualquer momento sem perder o que você digitou.

1. **Tipo de sistema:** Linux servidor (Debian/Ubuntu), Linux com área de trabalho, Windows ou
   Outro. Isso só define sugestões para o passo 3. O Windows ainda não tem TPM virtual, então o
   Windows 11 não instala; Windows 10 e similares funcionam.
2. **Nome e instalador:** nome de 1 a 32 caracteres entre a-z, 0-9, `-` e `_`, e ISO opcional
   (dá para escolher depois em **Editar**).
3. **Recursos:** memória, CPUs e disco já preenchidos pelo tipo (servidor 2 GB, 2 CPUs, 20 GB;
   área de trabalho 4 GB, 2 CPUs, 40 GB; Windows 4 GB, 2 CPUs, 64 GB; outro 1 GB, 1 CPU, 10 GB).
   Tudo é editável. O assistente mostra quanto o seu computador tem e avisa, sem bloquear, se a
   memória passa de 75% dele ou se há mais CPUs do que ele tem.
4. **Rede:** NAT por padrão, que dá internet à VM sem root. **Opções avançadas** libera a rede
   de laboratório (tap; veja [rede-tap.md](rede-tap.md)), a rede só com o computador (host-only;
   veja [rede-hostonly.md](rede-hostonly.md)), a **Rede interna** opcional (segunda
   placa, só entre VMs; **Nova...** cria a rede na hora; veja
   [redes-internas.md](redes-internas.md)) e o firmware BIOS. Fechar as opções volta ao padrão.
5. **Resumo:** mostra tudo antes de **Criar**, com a opção de ligar a VM logo depois. O disco só
   é criado na primeira vez que a VM liga.

A validação é a mesma do daemon, que confere tudo de novo ao receber o pedido.

## Exportar e importar

**Exportar** (VM parada) grava um arquivo `.evm` com a configuração, o disco compactado e as
variáveis UEFI; os snapshots não vão, e a GUI avisa quantos ficaram de fora. **Importar** (sempre
ativo) cria uma VM nova a partir de um `.evm`; se o nome já existir, pergunta outro, com
sugestão. A janela continua responsiva e a VM fica ocupada até o fim da cópia. Detalhes e o que
não vai no arquivo em [exportar-importar.md](exportar-importar.md).

## Editar

Com a VM parada, **Editar** abre um formulário único (não o assistente), preenchido com a configuração
atual. Nome, sistema e firmware ficam travados (só mudam recriando a VM). Dá para alterar
memória, CPUs, ISO (apague o campo para ejetar), rede e disco. A caixa **Compatibilidade de CPU
(sem XSAVE)** serve a Windows que trava no logo ao iniciar com o WHPX (veja `docs/windows.md`);
o sistema da VM perde AVX e AVX2, então deixe desligada se a VM funciona. **Salvar** só liga
quando algo mudou e tudo está válido.

O disco só pode aumentar: o campo não aceita valor menor que o atual. Ao salvar um aumento, a GUI
pede confirmação e, depois, lembra que é preciso estender a partição dentro da VM. Se a VM tiver
snapshots, avisa que restaurar um snapshot criado antes do aumento devolve o disco ao tamanho
antigo. Para desfazer uma edição, use `edenvirt edit NOME --undo` na CLI.

## Renomear

Com a VM parada, **Renomear** pergunta o novo nome e confere na hora se é válido e se está livre.
Move a pasta de dados da VM junto (disco e firmware) e mantém a VM selecionada com o nome novo.
Disco em caminho personalizado fica onde está.

## Clonar

Com a VM parada, **Clonar** pergunta o nome (já com uma sugestão) e copia a VM inteira. No fim, um
aviso lembra o que trocar dentro do sistema clonado. Detalhes em [clonar.md](clonar.md).

## Mostrar (console gráfico)

Abre o `remote-viewer` no socket SPICE da VM. Precisa do pacote `virt-viewer`. Fechar a janela
do `remote-viewer` não desliga a VM. Por segurança, a GUI só abre o visualizador se o caminho do
socket estiver dentro do diretório de runtime do seu usuário.

Ponteiro do mouse: enquanto a VM está no shell UEFI ou num sistema sem o driver do tablet, o
`remote-viewer` captura o ponteiro. Isso é normal. A janela mostra a dica "Press Shift+F12 to
release pointer", e `Shift+F12` solta o mouse. Com o sistema instalado e o driver do tablet ativo
(a VM já tem um `usb-tablet`), o ponteiro passa a entrar e sair da janela sem captura.

## Console serial

Com a VM ligada, **Console serial** abre uma janela da própria GUI ligada à porta serial da VM:
você digita direto nela, sem terminal e sem `Ctrl+]`. Serve para VM sem tela gráfica (servidor
Linux com `console=ttyS0`), para o shell do firmware UEFI e para ver o boot.

- **Teclado:** letras, setas, `Tab`, `Esc`, `Home`/`End`, `PageUp`/`PageDown`, `Delete`, `F1` a
  `F4` e `Ctrl`+letra (por exemplo `Ctrl+C`) vão para a VM. O shell do firmware UEFI não
  entende a tecla `Delete` pela serial (ele mostra `[3~`); use `Backspace` nele. Num Linux
  convidado com `console=ttyS0`, `Delete` funciona normalmente.
- **Copiar e colar:** botão direito (**Copiar** e **Colar**) ou `Ctrl+Shift+C` e
  `Ctrl+Shift+V`. O texto colado vira digitação (quebra de linha vira `Enter`), então não
  embaralha como ao colar num terminal.
- **Histórico:** a janela guarda as últimas 2000 linhas e dá para rolar com a barra ou o mouse.
- **Fechar a janela** só desconecta; a VM continua ligada. Se a VM desligar, a janela avisa
  "Desconectado".
- **Um cliente por vez:** o QEMU aceita uma conexão serial por vez. Se
  `edenvirt console NOME --serial` estiver aberto em outro terminal, a janela mostra "Sem resposta
  do console"; feche o outro e abra de novo.
- Uma VM sem sistema instalado mostra o menu do firmware UEFI. Um Linux só escreve na serial se
  estiver configurado para isso (`console=ttyS0,115200` no kernel).

A janela emula um terminal de 80 colunas por 25 linhas, sem cores. Por segurança, a GUI só
conecta se o socket estiver dentro do diretório de runtime do seu usuário.

## Desligar e Forçar desligamento

**Desligar** envia o pedido ACPI e espera até 30 segundos. Se o sistema da VM ignorar, a GUI avisa
e sugere **Forçar desligamento**, que pede confirmação porque equivale a tirar da tomada.

## Apagar

Por padrão o disco é mantido. Marcar "Apagar também o disco" pede que você digite o nome da VM,
como na CLI (`--disk`).

## Limites desta versão

- O console gráfico abre numa janela do `remote-viewer`; ainda não é embutido.
- Não há console serial na GUI; use `edenvirt console NOME --serial`.
