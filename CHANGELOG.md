# Changelog

Formato baseado em [Keep a Changelog](https://keepachangelog.com/pt-BR/1.1.0/) e
versionamento [SemVer](https://semver.org/lang/pt-BR/).

## [Não lançado]

Versão em desenvolvimento 1.7.0. Incremento MINOR: recurso novo, sem quebrar o que já funcionava.

### Adicionado
- Clonar VM: `edenvirt clone NOME NOVO_NOME`, **Clonar** no menu **Mais** e `vm.clone` na API. O
  clone é completo e independente, com MAC e UUID novos. Guia em `docs/clonar.md`.
- `scripts/edenvirt-preparar-clone`: roda dentro de um Linux clonado e troca chaves de host SSH,
  `machine-id` e nome da máquina, com backup. As chaves novas já levam o nome novo no comentário.
- Solução de problemas: `stop` em Linux com ambiente gráfico, volta para a 1.6.2, teclado sem
  resposta no console gráfico, instalação do Windows que cai no UEFI Shell e primeiro boot demorado
  de clone Windows. `docs/redes-internas.md` explica o uso com NetworkManager.

### Alterado
- Cada VM nova, clonada ou importada tem um UUID próprio, visível para o sistema convidado. As VMs
  já existentes continuam como estão, porque mudar o UUID de um Windows instalado pode exigir nova
  ativação.
- Uma VM criada na 1.7.0 não abre em versão anterior do EdenVirt, que não conhece o campo `uuid`.
  Para voltar de versão, apague a linha `uuid` em `~/.config/edenvirt/vms/NOME.toml`.
- RHEL, AlmaLinux e Rocky passam para a 1.8.0. O macOS em Apple Silicon fica previsto para a 1.9.0.

## [1.6.2] - 2026-12-31

Modo ponte no Windows 10 e 11, agora automático e incluído no instalador.

### Adicionado
- Modo ponte no Windows, na instalação para todos os usuários. Leva o driver TAP-Windows6
  9.27.0 (GPLv2).
- Botão **Sobre**, com a descrição do projeto e o endereço no GitHub.

### Alterado
- Cabeçalho da janela só com a marca do EdenVirt.
- Ponte no Windows: **Configurar** cria a ponte sozinho também onde não há
  `netsh bridge create`, e refaz a que estiver com o MAC da placa.
- Ponte no Windows: **Remover ponte** apaga a ponte, inclusive a montada à mão, quando ela tem
  só a placa e os adaptadores `EdenVirtTap`.
- Ponte no Windows: **Desligar** não desabilita mais os adaptadores; só impede que novas VMs
  usem a ponte.

### Corrigido
- Atualizar ou desinstalar no Windows com uma VM UEFI ligada falhava no meio, com arquivo em
  uso. O instalador agora lista as VMs antes de copiar, e só força o desligamento por escolha.
- Ponte no Windows: a VM não recebia endereço por DHCP numa ponte com o MAC da placa.
- Ponte no Windows: **Remover ponte** podia deixar o computador sem rede com a ponte montada à
  mão. Se a ponte tiver outros adaptadores, nada é alterado.
- Ponte no Windows: o erro ao iniciar a VM diz se a ponte está desligada, se não foi
  configurada ou se a placa não foi encontrada.

## [1.6.1] - 2026-12-31

Correções e a janela principal redesenhada. Incremento PATCH: nada do que é estável muda.

### Segurança
- Disco ou ISO com caminho de rede (`\\servidor\pasta`) ou URL é recusado antes de qualquer
  acesso. No Windows, conferir se o arquivo existia já tentava autenticar no servidor remoto.

### Alterado
- Janela principal redesenhada: lista de VMs à esquerda com o estado de cada uma, painel da VM
  à direita, botões conforme o estado, o restante no menu **Mais**, e tema claro ou escuro
  conforme o sistema.

### Corrigido
- Ponte no Windows (ainda experimental, fora do instalador): a placa deixava de receber
  endereço por DHCP com o checksum calculado pelo hardware; o configurador desliga esse
  recurso e o devolve ao remover a ponte.
- Ponte no Windows (experimental): o configurador deixa os adaptadores `EdenVirtTap` sempre
  conectados. Num Windows 10, com a ponte montada à mão, a VM recebeu endereço; no Windows 11,
  com a ponte criada automaticamente, ela ainda não recebe.
- Ponte no Windows: só uma alteração da ponte roda por vez; quando a ponte é desfeita por
  falta de rede, o Visualizador de Eventos registra o que foi visto.

## [1.6.0] - 2026-12-26

Suporte ao Fedora. Incremento MINOR: nova família de distribuições, sem quebrar o que já
funcionava.

### Adicionado
- Fedora 44 e 45: `install.sh` usa o `dnf`, há um `.spec` em `packaging/rpm` e o GitHub
  Actions gera o `.rpm`. Testado em VM no Fedora 45 com SELinux em `Enforcing`; o Fedora 44
  passou só na verificação automática do GitHub Actions.

### Alterado
- As mensagens de pacote ausente mostram o comando `dnf` no Fedora.
- RHEL, AlmaLinux e Rocky são recusados pelo `install.sh` com aviso (previstos na 1.7.0).

## [1.5.0] - 2026-12-26

Suporte ao Arch Linux. Incremento MINOR: nova família de distribuições, sem quebrar o que já
funcionava.

### Adicionado
- Arch e derivados: `install.sh` usa o `pacman` e há um `PKGBUILD` em `packaging/arch`.
- Firmware UEFI no caminho do Arch (`/usr/share/edk2/x64/`).
- Documentação: instalação no Arch e, para quem testa a ponte dentro de uma VM de lab, o modo
  promíscuo também na placa do Linux convidado.

### Alterado
- As mensagens de pacote ausente mostram o comando da sua distribuição (`apt-get` ou `pacman`).
- O aviso do `install.sh` sobre o KVM confere o acesso ao `/dev/kvm`, não o grupo.
- CI: actions atualizadas para versões com Node.js 24.

### Windows
- O instalador volta a ser publicado e traz as correções de segurança da 1.4.1, que o
  instalador 1.3.0 não tem. **Atualização recomendada.** A instalação por cima mantém as VMs.
- A rede continua só em NAT; o modo ponte não é distribuído no Windows.

### Corrigido
- CI: o instalador do Windows não era gerado no GitHub Actions. O `build.ps1` recusava o
  runner, que roda como administrador, e o firmware UEFI não era baixado. A recusa continua
  valendo fora dos runners hospedados pelo GitHub. O pacote publicado não muda.
- CI: o `build-deb.sh` parava ao encontrar no CHANGELOG uma seção que não é versão.

### Empacotamento (depois da release)
- Arch: pacote pronto `edenvirt-1.5.0-2-any.pkg.tar.zst`, gerado pelo GitHub Actions. O
  código passa para `/usr/lib/edenvirt` e o pacote deixa de ficar preso à versão do Python.
  O programa não muda.

## [1.4.1] - 2026-12-25

Correções de segurança. Incremento PATCH: nenhum recurso novo e nenhuma mudança de
configuração. **Atualização recomendada.**

As três falhas foram encontradas e reportadas por **Marcos Silva Maia**
([RED HACKER CYBERSECURITY](https://www.linkedin.com/company/145592011/),
[github.com/sdmasmf](https://github.com/sdmasmf)), relatório RH-2026-1225-EDV.
Obrigado pela divulgação responsável.

Depois de atualizar, encerre o daemon antigo (as VMs ligadas continuam rodando):
`pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'`.

### Segurança
- **A-01 (alta):** ao iniciar o daemon ou o switch de rede interna, um pacote `edenvirt/`
  plantado na pasta atual era importado e executado. Os dois agora são iniciados com
  `python -P`.
- **A-01, variante no Windows (achada durante a correção):** `icacls`, `qemu-system-x86_64`,
  `qemu-img` e `remote-viewer` podiam ser procurados primeiro na pasta atual. O `icacls` vem
  sempre de `System32` e os demais só de pastas absolutas do PATH.
- **A-02 (média):** um `.evm` pequeno com item tar esparso enchia o disco antes de ser
  recusado. Item esparso agora é recusado e o espaço livre é conferido antes de gravar.
- **A-03 (baixa, Windows):** conexões locais sem token não tinham limite nem prazo total. A
  autenticação agora tem prazo de 5 s e no máximo 16 conexões aguardam por ela.

### Windows
- O instalador 1.3.0 é afetado pela variante do A-01 e pelo A-03. Até instalar uma versão
  corrigida, não rode o `edenvirt` de dentro de pastas com arquivos de terceiros.

## [1.4.0] - 2026-12-23

Modo ponte no Linux: a VM aparece na rede local como outro computador. Incremento MINOR:
recurso novo, sem quebrar configurações nem comandos existentes.

Esta release publica **só o pacote `.deb`**. No Windows, continue com o instalador da 1.3.0.

### Documentação (depois da release)
- Diagrama de arquitetura do README atualizado para a 1.4.0: `edenvirt-net`, modo ponte
  e macOS na 1.5.0.

### Adicionado
- Rede **Ponte** no Linux, na janela (botão **Ponte**) e na CLI (`--network bridge`).
- `edenvirt-net bridged add|remove|list`, com uma interface `macvtap` por VM, refeita no
  boot; o pacote `.deb` traz a política do polkit para a janela pedir a senha.
- Workflow de build no GitHub e política de assinatura de código (ainda sem assinatura).
- `docs/rede-ponte.md`.

### Corrigido
- Ponte no Linux depois de reiniciar: o serviço `edenvirt-net` não conseguia entregar o
  `/dev/tapN` ao usuário (`Operation not permitted`) e a VM não ligava.
- Sessão sem agente gráfico do polkit (XFCE do Debian 13): a janela dizia que a autorização
  foi cancelada; agora explica o que instalar e mostra o comando do terminal.

### Windows
- A ponte **ainda não está disponível**: nos testes em hardware o computador ficou sem
  internet ou o Windows não montou a ponte. O código está no repositório, mas o instalador
  não traz o configurador nem o driver.

### Limitações conhecidas
- Testado em Debian 13 numa VM de lab, ainda não em Linux físico. Nesse lab a VM só
  recebeu IP com a placa do Linux de teste em modo promíscuo (veja `docs/rede-ponte.md`).

### Segurança
- Em ponte a VM fica exposta na LAN; a janela avisa antes de ativar.
- Só o `edenvirt-net` roda como root, com senha de administrador a cada uso.
- O serviço de boot ganha `CAP_CHOWN`, além de `CAP_NET_ADMIN`, para entregar o
  dispositivo da ponte ao dono da VM.
- O macOS passa para a 1.5.0.

## [1.3.0] - 2026-12-23

Compatibilidade de CPU por VM. Nenhuma mudança para quem não liga a opção: os 98 comandos do
QEMU congelados na 1.1.0 continuam idênticos e os arquivos de VM antigos não mudam.

### Adicionado
- Opção **Compatibilidade de CPU (sem XSAVE)** por VM, desligada por padrão: acrescenta
  `-xsave` ao modelo de CPU do QEMU (`host,-xsave` com WHPX ou KVM, `max,-xsave` sem
  aceleração). Serve a Windows que trava no logo do firmware com o WHPX. O sistema da VM
  perde AVX e AVX2. Na CLI: `edenvirt create ... --cpu-compat` e
  `edenvirt edit NOME --cpu-compat` ou `--no-cpu-compat`. Na GUI: caixa em **Editar**,
  em **Nova VM** e nas opções avançadas do assistente. O `edenvirt show` e os detalhes da
  janela mostram quando está ligada.
- O campo `cpu_compat` só é gravado no arquivo da VM quando está ligado.
- Arquivo `.evm` versão 3: só é usado quando a VM tem a opção ligada, para uma versão mais
  antiga do EdenVirt recusar o arquivo em vez de ignorar a opção. A versão 1 e a 2 seguem
  como antes e o EdenVirt lê as três.
- O texto de **Opções avançadas** do assistente ficou mais curto, para não ser cortado.
- `docs/windows.md`: sintoma, causa e correção do travamento no logo, e o aviso de que o ISO
  do Windows em UEFI pede uma tecla nos primeiros segundos.

### Medido
- Windows 11 build 26300 direto no hardware (Ryzen 7 3800X), convidado Windows 10 Enterprise
  LTSC 2021 em UEFI e NVMe: com `-cpu host` e 2 CPUs a VM trava no spinner (o QEMU para de
  responder); com `host,-xsave` e 2 CPUs o instalador termina e chega ao primeiro acesso.
  Em outro processador o padrão pode funcionar: a opção fica desligada por padrão.

### Testado
- Windows 11 build 26300 direto no hardware, pacote 1.3.0 de desenvolvimento: opção ligada na
  VM Windows 10 com 2 CPUs (QEMU recebeu `host,-xsave`, instalação até o primeiro acesso,
  **Desligar** funcionou); VM criada antes da opção segue sem ela; criar, mostrar, editar,
  exportar e importar pela CLI; as duas flags juntas recusadas; caixa no assistente em todos
  os tipos de sistema.
- Debian 13 em VM com virtualização aninhada: atualização da 1.2.1, `lintian` limpo,
  VM iniciada com KVM e `host,-xsave`, exportar e importar mantendo a opção.
- Não testado: a caixa na GUI do Linux à mão (só teste automatizado), Windows 10 22H2 e
  processadores Intel.

## [1.2.1] - 2026-12-23

Identidade visual. Nenhuma mudança de comportamento: os 98 comandos do QEMU congelados na
1.1.0 continuam idênticos.

### Adicionado
- Logo da EdenCore e símbolo do EdenVirt no topo da janela, ao lado do nome EdenVirt. A logo
  da EdenCore troca entre a variante clara (tema escuro) e a escura (tema claro), sozinha se
  o tema mudar com a janela aberta. O símbolo do EdenVirt é verde e serve aos dois temas.
- Ícone próprio do EdenVirt na janela, na barra de tarefas e no menu: hexágono EV branco sobre
  quadrado verde, legível em tema claro e escuro.
- Windows: o ícone nos três executáveis, no instalador, no atalho do Menu Iniciar e na lista
  de programas instalados.
- Debian: ícone no tema `hicolor` (16 a 256 px) e entrada do menu apontando para ele.
- `scripts/gerar-icones.py`: gera todos os logos e ícones a partir de
  `packaging/icons/edenvirt-logo.svg` e `packaging/icons/edencore-logo.svg`.
- Diagrama de arquitetura (imagem e GIF animado) no README, em `docs/img/`.
- Logo do EdenVirt em SVG nas versões verde, branca e preta (`docs/img/logo/`), no topo do
  README (troca sozinha entre a branca e a preta conforme o tema do GitHub) e imagem de
  pré-visualização social do repositório (`docs/img/edenvirt-social.png`).

### Testado
- Windows 11 (build 26300): instalador com o ícone novo, entrada no Menu Iniciar e em Desinstalar, janela com o cabeçalho novo no tema escuro, daemon `1.2.1` com WHPX.
- Debian 13 (VM de laboratório): `.deb` instalado por cima da 1.2.0, ícone nos seis tamanhos do tema `hicolor`, entrada do menu, janela com o cabeçalho novo no tema claro, `lintian` sem mensagens.
- Ainda não testados: tema claro no Windows, telas com escala acima de 100% e o tema escuro no Debian.

### Observação
- O nome e as logos da EdenCore e do EdenVirt pertencem à EdenCore e à Sagarys, empresa responsável. A licença MIT cobre o código, não a marca.
- Titular dos direitos: o `LICENSE` e o `copyright` do pacote `.deb` informam que a EdenCore é propriedade da Sagarys (CNPJ 54.443.672/0001-09) e trazem o aviso de marcas e logos.

## [1.2.0] - 2026-12-22

Primeira versão para Windows. O Linux não muda: os 98 comandos do QEMU congelados na 1.1.0
continuam idênticos.

### Adicionado
- Plataforma Windows 10 e 11 x64 (`edenvirt/platforms/windows.py`) com aceleração WHPX, UEFI
  (firmware próprio do EdenVirt) ou BIOS, rede NAT, snapshots, exportar e importar `.evm`.
- Console serial no terminal (`edenvirt console NOME --serial`) e console gráfico na janela do
  próprio QEMU (`-display gtk`). QMP e serial usam socket AF_UNIX dentro da pasta de runtime.
- Transporte do daemon por TCP em 127.0.0.1 com token de 256 bits num arquivo só do usuário
  (`daemon/transport.py`), no lugar do socket Unix, que o Python do Windows não tem.
- Socket AF_UNIX no Windows via Winsock (`ctypes`), entregue ao Python: o módulo `socket` não
  expõe a família no Windows. O canal compartilha `SocketChannel` com o Linux
  (`platforms/channel.py`).
- Instalador por usuário (`packaging/windows`: PyInstaller e Inno Setup, `build.ps1`), sem
  precisar de administrador.
- Novos métodos de `Platform`: canais do QEMU, aceleradores, comando do daemon, `qemu-img`,
  dicas de instalação. Indicadores `spice` e `internal-net`.
- Documentação: `docs/windows.md` e `docs/roteiro-teste-windows-1.2.md`.

### Alterado
- Aceleradores aceitos vêm da plataforma (`kvm` e `tcg` no Linux; `whpx` e `tcg` no Windows).
- Mensagens de "QEMU não encontrado" e "firmware não encontrado" orientam conforme o sistema.

### Corrigido (achado no primeiro teste no Windows 11)
- `OverflowError: int too long to convert` ao identificar o usuário: as chamadas ao Windows via
  `ctypes` não declaravam tipos, então handles de 64 bits estouravam. Todas as funções usadas
  passam a ser declaradas em um só lugar (`_winapi()`), com teste que exige tipos em todas.
- Uma janela de console preta aparecia ao iniciar o daemon (o `python.exe` do ambiente virtual é
  um lançador que cria console quando o processo é `DETACHED_PROCESS`). Agora o processo
  separado usa `CREATE_NO_WINDOW`, e o daemon e o QEMU continuam vivos sem o terminal.
- A pasta `run` ficava com SYSTEM, Administradores e "Direitos do proprietário" além do usuário,
  porque `/inheritance:r` só remove ACEs herdadas e o Python grava ACEs explícitas ao criar a
  pasta. A restrição agora zera a ACL (`/reset`), corta a herança e concede só ao SID do usuário.

- O `start` falhava com `Errno 22` no QMP: o QEMU cria o named pipe com uma única instância
  (`MAXCONNECT 1`), então depois da primeira conexão o pipe ficava ocupado para sempre, e o
  daemon abre e fecha sessões QMP o tempo todo. Medido no Windows 11: o greeting chega na
  primeira conexão e a segunda dá timeout. QMP e serial passam a usar socket AF_UNIX
  (`-chardev socket,server=on,wait=off`), que aceita reconexão; medido com duas conexões
  seguidas no mesmo socket. Os testes cobrem a reconexão repetida e a falha com handle fechado.

- O console serial no terminal saía sem dizer o motivo. Agora termina com uma linha
  `[console serial encerrado: ...]` (tecla de saída, conexão fechada pelo QEMU ou erro).

- A recusa a rodar com privilégio dizia "root" também no Windows. Agora cada plataforma diz o
  seu termo (`root` ou `administrador`) no daemon e na GUI.

- A GUI se recusava a abrir no Windows ("sem ambiente gráfico"), porque olhava `DISPLAY` e
  `WAYLAND_DISPLAY`, que só existem no Linux. A checagem passou para a plataforma
  (`has_graphical_session`).

- Variável `EDENVIRT_CPU` (só Windows) para trocar o modelo de CPU do QEMU em diagnóstico, porque
  `-cpu host` com WHPX causou pânico do kernel do guest num Ryzen com o Windows aninhado.

- A mensagem do botão Mostrar no Windows citava um botão "Parar" que não existe; agora diz Desligar.

### Validação
- Linux (lab Debian 13, KVM real): a suíte, o `lintian` e o pacote `1.2.0~dev0` passaram. A
  atualização da 1.1.0 com uma VM ligada manteve o mesmo QEMU (mesmo PID) e o daemon novo
  reconheceu e desligou a VM. As recusas de rodar como `root` (CLI da GUI e daemon) e de abrir a
  GUI sem tela saíram com o texto esperado, e a rede host-only voltou sozinha depois de reiniciar.
- Windows: validado numa VM Windows 11 aninhada e em Windows 11 físico (abaixo), os dois na build
  26300 (pré-visualização). **Não testados:** Windows 10, processadores Intel, build estável do
  Windows 11, nome de usuário com acento e pasta de runtime acima de 100 bytes. O instalador não
  é assinado, então o SmartScreen avisa na primeira execução.

### Validado em PC físico
- Windows 11 build 26300 direto no hardware (Ryzen 7 3800X, WHPX): VMs BIOS e UEFI iniciam com o
  `-cpu host` padrão e chegam ao `login:` (Alpine 3.25), sem `EDENVIRT_CPU`. O pânico visto antes
  era do Windows aninhado.
- O par de firmware UEFI do instalador passa a ser o do pacote Debian `ovmf 2025.02-8+deb13u1`
  (`OVMF_CODE_4M.fd` novo; `OVMF_VARS_4M.fd` igual ao anterior). O `SHA256SUMS` foi atualizado.

### Corrigido (achado no PC físico)
- No Windows com o tema escuro, o assistente "Nova VM" mostrava os textos invisíveis (branco sobre
  branco): o estilo padrão do `QWizard` no Windows pinta a página de branco fixo. O assistente
  passa a usar o estilo clássico, que segue a paleta da aplicação e já era o do Linux.

- Cliques repetidos em Nova VM ou Editar abriam vários formulários empilhados: os dois botões
  leem taps e redes do daemon antes de abrir e nada impedia um segundo clique nesse intervalo, e
  cada clique terminava em um `exec()` próprio. Agora só um formulário fica a caminho ou aberto
  por vez, e a reserva é solta ao fechar ou se a leitura da VM falhar.

### Corrigido (achado na validação do instalador)
- O desinstalador deixava a pasta do programa no `PATH` do usuário, apontando para um caminho
  que não existe mais. Agora a entrada que o instalador adicionou é removida ao desinstalar, o
  que também descarta segmentos vazios.
- O instalador gravava `;;` no `PATH` quando o valor antigo já terminava em `;`. O valor novo é
  montado sem o `;` sobrando.
- `ChangesEnvironment=yes`: o Windows é avisado da mudança no `PATH`, para os programas abertos
  depois enxergarem o `edenvirt` sem precisar reiniciar a sessão.
- Ao terminar a desinstalação, uma mensagem informa que as VMs e os discos foram mantidos e onde
  estão.

- Atualizar por cima com o daemon rodando falhava com "O instalador foi incapaz de fechar
  automaticamente todos os aplicativos": o `edenvirtd` não tem janela e o Gerenciador de
  Reinicialização do Windows não o fecha. O instalador (ao sair da tela "Pronto para instalar") e
  o desinstalador agora encerram a GUI e o daemon do próprio usuário. As VMs seguem ligadas.

- Nas atualizações por cima a caixa do PATH vinha desmarcada (efeito do `checkedonce` do Inno
  Setup). Agora vem sempre marcada, e a entrada existente não é duplicada.
- `packaging/windows/firmware/SHA256SUMS` passa a ser versionado, com a soma do par OVMF
  validado. Quem monta o instalador precisa do mesmo par, e o `build.ps1` recusa empacotar se a
  soma não bater.

### Limitações no Windows
- Sem redes internas, tap e host-only; só NAT. Sem sandbox seccomp. Sem SPICE.
- A janela gráfica é a do QEMU, aberta quando a VM inicia, e não fecha (`window-close=off`);
  para desligar a VM use parar. Não há botão "Console" gráfico na GUI.
- O console serial dentro da janela da GUI ainda não existe no Windows (o `QLocalSocket` do Qt
  só fala named pipe); use `edenvirt console NOME --serial` no terminal.
- Caminho de runtime com mais de 100 bytes é recusado com mensagem clara; usuários com acento no
  nome da pasta ainda precisam de teste.

### Segurança
- Sem seccomp no Windows: o EdenVirt recusa rodar como administrador, o QEMU roda com o token
  comum do usuário, a pasta de runtime (onde ficam os sockets do QMP e do serial) e o arquivo
  de endpoint têm ACL só do usuário (criada antes de o token ser gravado).
- Dono do daemon verificado antes de enviar pedidos; token comparado em tempo constante;
  conexão sem token válido é fechada.

## [1.1.0] - 2026-12-19

Camada de plataforma: refatoração interna, **sem mudança de comportamento no Linux**. Testada em lab
com Debian 13 e KVM real, inclusive a atualização por cima da 1.0.0 com uma VM ligada.
Prepara o caminho para as versões de Windows 10 e 11 (1.2.0) e macOS (1.3.0).

### Adicionado
- Pacote `edenvirt/platforms/` com a interface `Platform` e a implementação de Linux. Tudo o que
  depende do sistema (pastas, trava de instância única, identificação do cliente do daemon,
  detecção de processo da VM, início de processo separado, aceleração, caminho do QEMU,
  firmware UEFI, recursos do computador, permissões 600/700) passa por ela.
- Indicadores de recurso por plataforma (`sandbox`, `tap`, `hostonly`).
- Testes: comandos do QEMU congelados em 98 casos (`tests/test_qemu_golden.py`) para provar que
  a linha de comando não mudou; contrato da plataforma (`tests/test_platforms_contract.py`);
  trava arquitetural que proíbe `fcntl`, `SO_PEERCRED`, `/proc`, `/dev/kvm`, `os.getuid`,
  `os.chmod` e `start_new_session` fora de `platforms/` (`tests/test_platforms_static.py`).

### Alterado
- Em sistema sem implementação (Windows e macOS ainda), o programa recusa com mensagem clara em
  vez de falhar adiante.
- Nenhuma mudança no protocolo do daemon, nos formatos de arquivo, na linha de comando do QEMU
  nem no layout do `.deb`. Uma VM ligada pela 1.0.0 continua reconhecida após a atualização.

### Segurança
- A identificação do cliente do daemon continua recusando na dúvida: se a plataforma não
  consegue identificar quem conectou, a conexão é negada (coberto pelo teste de contrato).

## [1.0.0] - 2026-12-18

Primeira versão estável, para Linux desktop (Debian e derivados): pacote `.deb` e documentação de
1.0. Testada em lab com Debian 13 e KVM real, instalando, atualizando e removendo o pacote.

### Adicionado
- Pacote `.deb` (`packaging/build-deb.sh`, arquitetura `all`, Python do sistema, sem ambiente
  virtual): instala `edenvirt`, `edenvirtd`, `edenvirt-gui` em `/usr/bin`, o `edenvirt-net` em
  `/usr/sbin`, a unidade `edenvirt-net.service`, páginas de manual, entrada no menu de
  aplicativos e a documentação em `/usr/share/doc/edenvirt`. As dependências vêm pelo apt
  (QEMU, OVMF, `qemu-utils`, `socat`, `iproute2`); a interface gráfica vem como recomendada
  (`python3-pyside6.*`, `python3-pyte`, `virt-viewer`). Saída reproduzível e com SHA-256.
- `docs/instalacao-deb.md` e `docs/politica-de-versoes.md`.

### Alterado
- Tecla de saída padrão do console serial passa de `Ctrl+]` para `Ctrl+Q`: `Ctrl+]` e `Ctrl+\`
  não chegam no teclado ABNT2. `--escape` e `EDENVIRT_ESCAPE` seguem valendo.
- O `edenvirt-net` ativa a unidade systemd também quando ela vem do pacote (`/usr/lib`).

### Segurança
- O pacote não cria rede, não mexe em firewall nem ativa serviço: o `postinst` só recompila
  bytecode e recarrega o systemd. O `edenvirt-net` continua sendo rodado por você com `sudo`.
  Remover o pacote (`apt remove`) não deixa arquivo do programa; `/etc/edenvirt/net.conf` e as
  suas VMs não são apagados.
- Na remoção, o `prerm` desativa a `edenvirt-net.service` (só em `remove`, nunca em atualização),
  para não sobrar um link quebrado em `/etc/systemd/system/multi-user.target.wants`. Foi o que o
  teste em lab mostrou: o primeiro uso do `edenvirt-net` cria esse link fora do pacote.

## [0.11.0] - 2026-12-18

Rede host-only: uma rede só entre o computador e as VMs, com o tap escolhido sozinho.

### Adicionado
- `sudo edenvirt-net hostonly create NOME [--ip CIDR] [--taps N] [--user USUARIO]`,
  `hostonly delete NOME` e `hostonly list`: bridge isolada `ho-NOME` (sem placa física, NAT nem
  roteamento) com o IP do computador e uma reserva de taps do usuário, registrada no `net.conf` e
  recriada no boot.
- Modo de rede `hostonly`: `--hostonly REDE` na CLI (`create` e `edit`), "Só com o computador
  (host-only)" na GUI (assistente "Nova VM" e Editar) e `hostonly` na API. A VM guarda só o nome
  da rede; o tap livre é escolhido ao ligar e liberado ao desligar.
- `edenvirt net --hostonly` e o método `net.hostonly` listam as redes e quantos taps estão livres.
- Exportar e importar: o `.evm` leva o nome da rede host-only (formato versão 2, só quando a VM a
  usa); sem a rede no destino, a VM volta para NAT com o aviso do comando para criá-la.
- `docs/rede-hostonly.md` e `docs/roteiro-teste-lab-0.11.md`.
- Criar ou editar uma VM host-only só exige que a rede exista e tenha taps; a falta de tap livre
  só é recusada ao ligar (achado do lab: antes, `create` recusava com todos os taps em uso).
- O modo tap (lista de taps da CLI e da GUI) não oferece mais os taps da reserva host-only.
- Editar na GUI: uma rede host-only apagada continua na lista, marcada como "não existe mais neste computador".

### Segurança
- Root só no `edenvirt-net`, com nome, CIDR e usuário validados, sem tocar em firewall,
  `ip_forward` nem na placa física. O QEMU segue sem root e com o sandbox completo.
- O daemon só usa taps do próprio usuário que estejam na bridge da rede escolhida, e nunca um tap
  já aberto por outra VM.
- Documentado: as VMs alcançam qualquer serviço do computador que escute em todas as interfaces.

## [0.10.0] - 2026-12-17

Exportar e importar VMs (arquivo `.evm`) e sugestão de recursos limitada pelo computador.
Testado em VM de lab Debian 13 com KVM real, seguindo `docs/roteiro-teste-lab-0.10.md`:
exportar com snapshot, recusas, importar com nome em uso e com outro nome, VM importada ligando,
arquivos hostis recusados sem rastro e botões da GUI.

### Adicionado
- `edenvirt export NOME ARQUIVO.evm [--force]` e `edenvirt import ARQUIVO.evm [--name NOME]`. O
  `.evm` leva a configuração, o disco compactado e as variáveis UEFI; snapshots, ISO, MAC e tap
  ficam de fora e o comando avisa. A importação gera MAC novo e escolhe outro nome se o do arquivo
  já existir (sugere `nome-2`).
- GUI: botões **Exportar** (VM parada) e **Importar** (sempre ativo), com escolha de arquivo e
  pergunta de novo nome quando há conflito.
- API do daemon: `vm.export`, `vm.import_info` e `vm.import`.
- `docs/exportar-importar.md` com o formato, o que vai no arquivo e as verificações de segurança.
- Nova função `suggested_resources` na lógica da GUI.

### Alterado
- A mensagem de destino existente na exportação cita `--force` na CLI.
- O assistente "Nova VM" limita a memória sugerida a 50% da memória do computador e as CPUs ao
  total do computador, em vez de sugerir valores que o lab não comporta.

### Segurança
- Importação trata o arquivo como não confiável: tar sem compressão, só três nomes fixos, só
  arquivos comuns, limites de tamanho, SHA-256 conferido, extração em pasta temporária com modo
  700 e desfazimento completo em caso de falha.
- Disco importado só entra se for qcow2 simples: recusa backing file, arquivo de dados externo e
  criptografia, para que um `.evm` não faça a VM ler arquivos do computador.
- Exportação recusa VM ligada, destino já existente (sem `--force`) e link simbólico, grava com
  modo 600 e não deixa arquivo parcial.

## [0.9.0] - 2026-12-17

Assistente "Nova VM". Testado em VM de lab Debian 13 com KVM real, seguindo
`docs/roteiro-teste-lab-0.9.md`: caminho feliz com a VM ligando ao criar, nome inválido, avisos
de memória sem bloquear, rede interna nova criada junto com a VM e cancelamento sem criar nada.

### Adicionado
- GUI: **Nova VM** vira um assistente de cinco passos (tipo de sistema, nome e ISO, recursos,
  rede, resumo). Sugestões de memória, CPUs e disco por tipo: Linux servidor, Linux com área de
  trabalho, Windows e Outro. Tudo editável; opção de ligar a VM logo depois de criar.
- GUI: o assistente mostra memória e CPUs do computador e avisa (sem bloquear) quando a VM pede
  mais de 75% da memória ou mais CPUs do que existem.
- Rede no assistente: NAT por padrão; tap, rede interna e BIOS em "Opções avançadas".
- Documentação: seção "Nova VM" reescrita em `docs/uso-gui.md`; roteiro
  `docs/roteiro-teste-lab-0.9.md`.

### Alterado
- **Editar** continua sendo o formulário único; o formulário de criação só é usado por ele.

### Corrigido
- Teste do console serial deixava a conexão aberta ao fechar o socket do servidor falso;
  passou a usar `shutdown`.

### Segurança
- As sugestões são só preenchimento: cada passo valida com as regras do formulário e o daemon
  valida de novo ao criar. Nada novo roda como root.

## [0.8.0] - 2026-12-17

Console serial na GUI. Testada em VM de lab Debian 13 com KVM real, seguindo `docs/roteiro-teste-lab-0.8.md`: UEFI Shell legível, teclado, copiar e colar, aviso de console em uso e VM desligada com a janela aberta.

### Adicionado
- GUI: botão **Console serial** (com a VM ligada) abre uma janela com emulador de terminal
  (80x25, histórico de 2000 linhas), teclado direto, copiar e colar, sem terminal externo e sem
  `Ctrl+]`. Fechar a janela só desconecta; a VM segue ligada.
- Dependência da GUI: `pyte` (também no extra `dev`, usado pelos testes) (extra `gui`; `./install.sh --gui` instala).
- Documentação: seção "Console serial" em `docs/uso-gui.md` e dois itens em
  `docs/solucao-de-problemas.md`; roteiro `docs/roteiro-teste-lab-0.8.md`.

### Segurança
- A GUI só conecta ao socket serial se ele estiver dentro do diretório de runtime do usuário
  (mesma regra do SPICE).
- A saída da VM é tratada como não confiável: só vira texto numa grade fixa, com histórico
  limitado; sequências desconhecidas são ignoradas.
- Texto colado perde caracteres de controle. Nada novo roda como root.

## [0.7.0] - 2026-12-17

Redes internas nomeadas (VM com VM, sem root). Testada em VM de lab Debian 13 com KVM real, CLI e
GUI (sessão XFCE por `xrdp`), seguindo `docs/roteiro-teste-lab-0.7.md`: ping entre duas VMs pela
rede interna (uma delas sem NAT), isolamento entre redes, daemon reiniciado com as VMs ligadas e
switch encerrando sozinho.

### Adicionado
- **Redes internas nomeadas**: `edenvirt network create|list|delete`. As VMs de uma rede conversam
  entre si e não enxergam o host nem a internet.
- Segunda placa de rede por VM: `--internal REDE` em `create` e `edit`, `--no-internal` em
  `edit`. Modo de rede `none` para VM só com rede interna.
- Switch de camada 2 em espaço de usuário (`edenvirt.backend.switch`), um processo por rede,
  separado do daemon: sobe com a 1ª VM e sai sozinho quando a última desliga.
- API: `network.list`, `network.create`, `network.delete`; `internal` em `vm.create` e `vm.update`.
- GUI: campo **Rede interna** em Nova VM e Editar, com botão **Nova...**.
- Documentação: `docs/redes-internas.md` e `docs/roteiro-teste-lab-0.7.md`.
- `docs/roteiro-teste-lab-0.7.md` ensina o teste de ping pelo UEFI Shell (`ifconfig` e `ping`).

### Segurança
- Nada roda como root e nenhum tap é criado. O socket do switch é `600` em pasta `700` do
  runtime do usuário; só o próprio usuário conecta.
- O QEMU conecta ao switch dentro do mesmo sandbox seccomp (`spawn=deny`).
- O switch limita o tamanho do quadro, a fila por cliente e o número de conexões; um cliente que
  viola o protocolo é desconectado sem derrubar a rede. Nenhum conteúdo de quadro vai para log.
- Nomes de rede validados como nomes de VM (sem travessia); apagar rede em uso é recusado.
- VMs antigas continuam válidas: a segunda placa é uma tabela `[internal]` opcional no TOML.

### Corrigido
- `docs/uso-gui.md` ainda dizia que não havia edição de VM.

## [0.6.1] - 2026-12-17

Renomear VM. Testada em VM de lab Debian 13 com KVM real, CLI e GUI (sessão XFCE por `xrdp`),
seguindo `docs/roteiro-teste-lab-0.6.1.md`.

### Adicionado
- `edenvirt rename NOME NOVO_NOME` renomeia uma VM **desligada**: move a pasta de dados
  (`vms/NOME` para `vms/NOVO_NOME`, com o disco e o firmware UEFI), grava a configuração com o
  caminho do disco corrigido e remove a antiga. MAC, snapshots e demais campos não mudam.
- Método `vm.rename` na API do daemon.
- GUI: botão **Renomear**, ativo só com a VM parada; a seleção acompanha a VM com o nome novo.

### Corrigido
- `edenvirt delete NOME --disk` de uma VM que nunca foi ligada dizia "O disco foi mantido (use --disk para apagá-lo)"; agora diz que não havia disco para apagar.

### Segurança
- O nome novo passa pela mesma validação da criação (sem travessia de diretório) e precisa estar
  livre: sem configuração e sem pasta de dados com esse nome.
- A configuração nova é gravada antes de mover a pasta; se mover a pasta ou remover a antiga
  falhar, a pasta volta e a configuração nova é removida (nada fica pela metade).
- Recusa pasta de dados que seja link simbólico. Disco fora da pasta padrão (caminho
  personalizado) não é movido: a VM é renomeada e o caminho continua o mesmo.
- Nenhuma mudança de privilégio: nada roda como root.

### Validado no lab
- Renomear recusado com a VM ligada; a VM renomeada mantém pasta de dados, disco, `OVMF_VARS.fd`, snapshot, MAC, rede tap e ISO, liga normalmente e o `qemu-img check` fica limpo.
- Recusas: nome já usado, igual ao atual, inválido (`Maiuscula` e `../fora`), VM inexistente e pasta de dados já existente.
- `--undo` depois do renomear recusado, como documentado.
- GUI: botão **Renomear** só com a VM parada, avisos de nome igual, já usado e inválido, seleção mantida na VM com o nome novo.
- A versão testada no lab foi a `0.6.1.dev0`; a publicada difere só no número e na mensagem do `delete --disk` (coberta por teste).

### Observações
- O backup da última edição (`--undo`) pertence ao nome antigo e não acompanha a VM renomeada.

## [0.6.0] - 2026-12-17

Edição de VM existente. Testada em VM de lab Debian 13 com KVM real e `qemu-img` 8.2.2, CLI e GUI
(sessão XFCE por `xrdp`), seguindo `docs/roteiro-teste-lab-0.6.md`.

### Adicionado
- `edenvirt edit NOME` altera uma VM **desligada**: `--memory MB`, `--cpus N`, `--iso ARQ` ou
  `--no-iso` (monta, troca ou ejeta), `--network nat|tap`, `--tap NOME` (sozinho já muda para o
  modo tap) e `--disk-size GB` (só aumenta). `--yes` dispensa a pergunta do aumento de disco,
  `--undo` volta à configuração anterior e `--json` serve para scripts.
- Método `vm.update` na API do daemon (recusa VM ligada ou pausada; repetir o mesmo valor
  responde "nada alterado").
- GUI: botão **Editar**, ativo só com a VM parada. Reaproveita o formulário da Nova VM com nome,
  sistema e firmware travados, disco que só aumenta e **Salvar** ligado só quando algo mudou.
  Aumentar o disco pede confirmação.
- `qemu-img resize` via `disk.grow_disk`: compara com o tamanho real da imagem antes de agir.
- `docs/roteiro-teste-lab-0.6.md`.

### Corrigido
- Restaurar um snapshot passa a atualizar o tamanho do disco na configuração; antes o `show` e a GUI continuavam mostrando o tamanho de antes da restauração (achado no lab).
- Os botões da confirmação na GUI aparecem como "Sim" e "Não" (antes em inglês), com "Não" como padrão.
- `--network tap` sem `--tap` mostra "informe o tap com --tap NOME" em vez de um erro interno.

### Segurança
- Tudo é validado antes de gravar qualquer coisa; se um campo for inválido, nada muda (nem o
  disco). O aumento de disco só roda depois das demais validações.
- Cada edição guarda `<vm>.toml.bak`; `--undo` restaura por ele. O aumento do disco não é
  desfeito, porque o disco só pode aumentar, e o desfazer avisa isso.
- A ISO precisa ser um arquivo existente de caminho validado; o tap é conferido na hora (existe,
  é tap, pertence ao usuário). O modo bridge continua recusado.
- Nenhuma mudança de privilégio: nada roda como root e o `edenvirt-net` não foi tocado.

### Validado no lab
- Edição recusada com a VM ligada; memória, CPUs, ISO (montar, trocar inexistente, relativa, ejetar), rede (nat e tap, `--tap` sozinho, recusas de combinação, tap inexistente e bridge) e `--json`.
- Disco com `qemu-img` real: recusa de redução, mesmo tamanho sem efeito, recusa sem terminal e sem `--yes`, aumento com confirmação, `qemu-img check` limpo, com e sem snapshot; restaurar o snapshot devolve o tamanho antigo e agora a configuração acompanha.
- `--undo` e sua recusa combinada com outras opções; o aumento do disco permanece.
- GUI: Editar só com a VM parada, campos travados, disco que só aumenta, confirmação e avisos, erro do tap inexistente e ejeção de ISO.
- A versão testada no lab foi a `0.6.0.dev0` com as correções do `dev2`; a publicada difere só no número da versão e nos botões Sim e Não da confirmação (cobertos por teste).

### Observações
- Com snapshots, o aumento funciona (verificado com `qemu-img` 8.2.2 e `qemu-img check` limpo),
  mas restaurar um snapshot criado antes do aumento devolve o disco ao tamanho antigo. A CLI e a
  GUI avisam. O sistema dentro da VM ainda precisa estender a partição.
- Mudar o sistema ou o firmware, e renomear a VM, ficam fora: os dois primeiros só recriando a
  VM, a renomeação vem na 0.6.1.

## [0.5.0] - 2026-12-16

Testada em VM de lab Debian 13 com KVM real, sessão XFCE por `xrdp` (detalhes em "Validado no lab").
Quebra de compatibilidade: quem usa a 0.4.0 ou anterior precisa seguir `docs/migracao-edenvirt.md`.

### Alterado
- O projeto passou a se chamar **EdenVirt**. Quebra de compatibilidade: comandos `edenvirt`,
  `edenvirtd`, `edenvirt-gui` e `edenvirt-net`; pacote Python `edenvirt`; pastas
  `~/.config/edenvirt`, `~/.local/share/edenvirt`, `~/.local/state/edenvirt` e
  `/etc/edenvirt/net.conf`; unidade `edenvirt-net.service`; variáveis `EDENVIRT_ACCEL`,
  `EDENVIRT_ESCAPE` e `EDENVIRT_NO_AUTOSTART`; título da janela "EdenVirt"; repositório
  `edencoreoficial/edenvirt`.
- As entradas das versões anteriores abaixo mantêm os nomes da época (`edenvm`, `edenvm-manager`).

### Adicionado
- `docs/migracao-edenvirt.md`: passo a passo para quem usa a 0.4.0 ou anterior. Não há migração
  automática; o caminho absoluto do disco gravado no TOML de cada VM é corrigido no passo 3.
- `docs/roteiro-teste-lab-0.5.md`.
- O `install.sh` avisa (sem mexer em nada) quando encontra dados ou comandos do nome antigo e
  aponta para `docs/migracao-edenvirt.md`.

### Validado no lab
- Migração real de uma instalação da 0.4.0 (Debian 13, KVM real): VM `lab-mig` criada com o nome
  antigo, pastas movidas, caminho do disco corrigido no TOML, `edenvirt list` mostra a VM parada,
  `start` e `stop` funcionam com o disco em `~/.local/share/edenvirt`.
- Achados da migração, já corrigidos no guia: um daemon antigo esquecido continua rodando em paralelo
  (agora há verificação com `pgrep` e remoção do socket antigo no passo 1), e apagar o script
  `edenvm-net` antes de remover a bridge e o tap deixa as duas interfaces sem registro (o guia
  agora manda remover antes e explica como recuperar com `ip link del`).
- `./install.sh --gui --net` do zero, 305 testes, `ruff` e `shellcheck` limpos, nenhum comando ou
  pasta com o nome antigo recriados.
- Ciclo da CLI em NAT, ciclo em tap (`setup` idempotente duas vezes, `net.conf` do root modo 644,
  VM ligando e parando, remoção deixando só o comentário), daemon sob a unidade systemd de usuário
  `edenvirtd.service`.
- Reinício da máquina: `edenvirt-net.service` com `active (exited)` e `status=0/SUCCESS`, bridge,
  IP e tap recriados, daemon de usuário ativo.
- GUI: janela "EdenVirt", barra de status `edenvirtd 0.5.0.dev0 (aceleração kvm)`, Nova VM com
  "Rede de laboratório (tap)" mostrando `tap-eden`, Detalhes com `Rede: tap (tap-eden)` e apagar com
  disco.
- A versão testada no lab foi a `0.5.0.dev0`. A publicada difere dela só no número da
  versão e nos textos do guia de migração e do CHANGELOG.

### Segurança
- A troca de nome não altera nenhuma regra de segurança. A migração manual recria o
  `/etc/edenvirt/net.conf` pelo próprio `edenvirt-net` (root, modo 644), em vez de copiar o antigo.

## [0.4.0] - 2026-12-15

Testada em VM de lab Debian 13 com KVM real, sessão XFCE por `xrdp` (detalhes em "Validado no lab").
Limite desta versão: o comportamento do ponteiro do mouse no console foi verificado só com o shell
UEFI (ver "Validado no lab").

### Adicionado
- Modo de rede `tap`: `edenvm create NOME --network tap --tap TAP`. O QEMU abre um tap que já é do
  usuário, sem helper e sem root, com o sandbox completo (`spawn=deny` incluído).
- `edenvm net` (e o método `net.list` do daemon): lista os taps do usuário e a bridge de cada um.
- `edenvm-net` (`scripts/edenvm-net`): único componente que roda como root. `sudo edenvm-net setup`
  cria uma bridge de laboratório isolada e um tap do usuário, de forma idempotente, e a rede volta
  sozinha depois do boot (`edenvm-net.service`). Também `add-tap`, `list`, `remove` e `apply`.
- `./install.sh --net`: instala o `edenvm-net` em `/usr/local/sbin` (root:root) e a unidade systemd.
- Na GUI, "Rede de laboratório (tap)" com a lista dos taps do usuário.
- Se o tap já estiver em uso por outra VM, o erro do QEMU ganha uma dica (um tap por VM).
- Antes de iniciar, o `edenvm start` confere que o tap existe, é um tap e é do usuário, com a ação
  corretiva na mensagem.
- Documentação: `docs/rede-tap.md` e `docs/roteiro-teste-lab-0.4.md`.

### Corrigido
- O modo `bridge` nunca funcionou com o sandbox do QEMU: o `no_new_privs` do `-sandbox on` impede o
  `qemu-bridge-helper` de ganhar privilégio ("failed to create tun device: Operation not
  permitted"), mesmo com setuid ou `cap_net_admin`. Achado no lab (Debian 13, KVM real). Criar VM
  em modo bridge agora é recusado com a orientação de usar `tap`; VMs antigas em bridge continuam
  carregando, mas o `start` explica a migração.
- O sandbox agora é completo em todos os modos de rede (antes o modo bridge omitia `spawn=deny`).
- O comando sugerido na barra de status da GUI para trocar o daemon agora também encontra o daemon
  iniciado pelo systemd (`pkill -f 'edenvm_manager.daemon|bin/edenvmd'`).

### Segurança
- O `edenvm-net` valida nomes de interface, de usuário e CIDR com padrões estritos, lê o
  `net.conf` sem `source` nem `eval` e o recusa se não for do root ou se outros puderem gravar,
  faz backup antes de gravar, só mexe em interfaces que ele mesmo registrou, recusa dono root ou
  UID de sistema e nunca coloca a placa física numa bridge. A opção `--conf` só vale com
  `--dry-run`.

### Validado no lab
- Modo `tap` e `edenvm-net` (Debian 13, KVM real): `sudo edenvm-net setup` idempotente (duas
  execuções iguais), `net.conf` do root com permissão 644, VM em tap com sandbox completo e netdev
  `tap,...,script=no,downscript=no`, tap e bridge recriados no boot pela `edenvm-net.service`
  (`active (exited)`), VM ligando no tap recriado, remoção com `remove --tap` e `remove --bridge`
  deixando o `net.conf` só com o comentário.
- Recusas confirmadas: segunda VM no mesmo tap (com dica), tap inexistente, interface que não é
  tap, tap de outro usuário, `--network bridge`, nome inválido, VM antiga em bridge; no
  `edenvm-net`: nome com `;`, `--user root`, usuário inexistente, `127.0.0.1/8`, `--bridge` e
  `remove` em interface que não é dele, `--conf` sem `--dry-run`. Nenhuma interface foi alterada.
- GUI: campo Tap com o `tap-eden`, **Criar** desabilitado com mensagem quando não há tap, criar,
  iniciar, Detalhes com `Rede: tap (tap-eden)`, Desligar com aviso único, Forçar com confirmação,
  Apagar com disco só depois de digitar o nome.
- Console: o `remote-viewer` abre, fechá-lo não desliga a VM, e o ponteiro fica capturado com o
  shell UEFI (que não usa o `usb-tablet`); `Shift+F12` solta. Com um sistema instalado e o driver
  do tablet ativo, o ponteiro deve ser livre, mas isso não foi verificado.
- Unidade systemd de usuário do daemon com `KillMode=process` (Debian 13, KVM real): `stop`,
  `start`, `restart` e `kill -9` no daemon mantiveram a VM ligada com o mesmo processo QEMU, e o
  `Restart=on-failure` subiu um daemon novo. Ver `docs/roteiro-teste-lab-0.3.1.md`.

### Documentação
- `docs/uso-cli.md`: unidade systemd validada, efeito do `KillMode=process` no `status` e aviso
  sobre a CLI subir um daemon fora do systemd com o serviço parado.

## [0.3.0] - 2026-12-15

Testada em VM de lab Debian 13 com KVM real, sessão XFCE por `xrdp` (detalhes em "Validado no lab").
Limites desta versão: console gráfico só pelo `remote-viewer`, sem console serial, sem edição de
VM existente. O exemplo de unidade systemd do daemon continua sem validação no lab.

### Adicionado
- Interface gráfica `edenvm-gui` (PySide6), cliente do mesmo daemon da CLI: lista de VMs
  atualizada sozinha, formulário único "Nova VM" com validação ao digitar, iniciar, desligar,
  forçar desligamento (com confirmação), pausar, retomar, apagar (disco só com confirmação digitando
  o nome), detalhes e snapshots (criar, restaurar, apagar, com a VM parada) e o botão "Mostrar", que
  abre o `remote-viewer`.
- `./install.sh --gui`: instala o PySide6 no ambiente virtual e as bibliotecas do sistema do Qt, e
  cria o comando `edenvm-gui`. Sem a opção, nada muda para quem usa só a CLI.
- Extra `gui` no `pyproject.toml` (`PySide6-Essentials`) e comando `edenvm-gui`, que avisa com
  clareza se o PySide6 não estiver instalado.
- Documentação: `docs/uso-gui.md` e `docs/roteiro-teste-lab-0.3.md`.
- A barra de status avisa quando o daemon em execução é de outra versão que a GUI (acontece
  depois de atualizar o código sem reiniciar o daemon) e mostra o comando para trocá-lo.
- `Ctrl+C` e `SIGTERM` no terminal fecham a janela de forma limpa (antes o `Ctrl+C` não fazia
  nada e o `Ctrl+Z` deixava a janela congelada).
- O aviso do portal GNOME do Qt, inofensivo em XFCE e outros desktops, deixou de poluir o terminal.
- O aviso de desligamento ignorado não repete mais a recomendação de forçar.

### Segurança
- A GUI roda sem root e se recusa a rodar como root ou sem ambiente gráfico.
- O `remote-viewer` só é aberto se o caminho do socket SPICE informado pelo daemon for absoluto,
  tiver só caracteres seguros e ficar dentro do diretório de runtime do usuário (links simbólicos
  são resolvidos antes de conferir).
- Erros inesperados nas chamadas ao daemon viram uma mensagem genérica na tela; o detalhe fica só
  no log da aplicação.

### Validado no lab
Debian 13 com KVM real, sessão XFCE por `xrdp`: instalação com `--gui` duas vezes, 249 testes,
`ruff` e `shellcheck` (254 testes após os ajustes da revisão); criar VM, detalhes, iniciar, pausar e retomar; console gráfico
(`edenvm console` e botão "Mostrar", com teclado e a VM seguindo ligada ao fechar o
`remote-viewer`); desligar com o shell do UEFI ignorando o ACPI (aviso e janela responsiva);
forçar desligamento (com a pergunta de confirmação); snapshots (criar, restaurar, apagar, e bloqueio com a VM ligada); daemon
morto com a VM em execução (o QEMU segue vivo e a janela segue funcionando); apagar sem e com
disco (o botão só habilita depois de digitar o nome); `Ctrl+C` fechando a janela sem erro, barra
de status sem aviso de versão e terminal sem a linha `qt.qpa.theme.gnome`.

## [0.2.1] - 2026-12-15

Testado em lab (Debian 13, KVM real): `--escape 'ctrl-\'` e `EDENVM_ESCAPE=ctrl-q` saem do console; `ctrl-[` é recusado.

### Adicionado
- `edenvm console --serial --escape TECLA` e variável `EDENVM_ESCAPE`: escolhem a tecla de saída
  do console serial (`ctrl-]` continua o padrão). Resolve terminais e teclados em que o `Ctrl+]`
  não chega à VM, como ABNT2 no Windows Terminal.
- Entrada em `docs/solucao-de-problemas.md` e passo 4.2 no roteiro de lab da 0.2.0.

## [0.2.0] - 2026-12-15

Testada em VM de lab Debian 13 com KVM real: instalação idempotente, 164 testes, ruff,
shellcheck, teste de fumaça da CLI, testes de falha (daemon morto com a VM ligada, segunda
instância, outro usuário no socket, mensagens malformadas, bridge inexistente, apagar VM ligada,
desligamento ignorado, daemon como root), permissões e console serial. Não validados no lab:
console gráfico no `remote-viewer` e o exemplo de unidade systemd.

### Adicionado
- Daemon `edenvmd`: API em socket Unix modo 600 (JSON por linha), com conferência do UID do
  cliente, limite de tamanho de mensagem e de conexões, instância única por usuário e
  encerramento limpo em SIGTERM e SIGINT. Parar o daemon não para as VMs.
- Serviço de VMs com trava por VM: criar, listar, mostrar, apagar (disco só com pedido
  explícito), iniciar, desligar, pausar, retomar, console e snapshots.
- Cliente do daemon, com início automático em segundo plano (desative com
  `EDENVM_NO_AUTOSTART=1`) e recusa de socket que não pertence ao usuário.
- CLI `edenvm`: `list`, `show`, `create`, `delete`, `start`, `stop`, `pause`, `resume`,
  `status`, `snapshot` e `console` (SPICE no `remote-viewer` ou serial com `socat`), com
  `--json` onde faz sentido.
- `install.sh` cria os links `edenvm` e `edenvmd` em `~/.local/bin` sem sobrescrever
  arquivos do usuário.
- Documentação: `docs/uso-cli.md`, `docs/api-daemon.md`, entradas novas em
  `docs/solucao-de-problemas.md` e roteiro `docs/roteiro-teste-lab-0.2.md`.
- `scripts/lab_cli_smoke.sh`: teste de fumaça da CLI com KVM real.
- Variável `EDENVM_ACCEL` para escolher a aceleração do daemon (`kvm` ou `tcg`).

## [0.1.0] - 2026-12-15

Testada em VM de lab Debian 13 com KVM real (instalação, 95 testes, ruff, shellcheck, smoke
completo, falhas e checklist de segurança).

### Adicionado
- Núcleo: modelos validados (`VMConfig`, `DiskConfig`, `NetworkConfig`), validação de
  nomes, caminhos, MAC, interfaces e limites de recursos.
- Persistência em TOML com gravação atômica, permissão 600, backup automático e rollback.
- Log em arquivo com permissão 600, sem dados sensíveis.
- Backend: montagem da linha de comando do QEMU (UEFI, virtio, NVMe e e1000e para
  Windows, NAT e bridge, SPICE e serial em socket Unix, sandbox seccomp).
- Cliente QMP com timeout e tratamento de eventos.
- Disco qcow2 e snapshots offline via `qemu-img`.
- Ciclo de vida idempotente: iniciar, consultar, pausar, retomar e desligar. O QEMU sobe
  em sessão própria, com log em arquivo e limpeza de pidfile e sockets após falha.
- `install.sh` idempotente para Debian e Ubuntu.
- Roteiro de teste em VM de lab e guia de solução de problemas.
- README: roadmap com áreas onde ajudar e seção "Como contribuir".
