# Roteiro de teste em lab, EdenVirt 1.2.0 (regressão Linux)

Lab: Debian 13 com KVM real (a VM do `edenvirt.ova`, `vm-projetos-edencore`). A 1.2.0 traz o
Windows, mas o Linux não pode mudar: os 98 comandos do QEMU continuam idênticos. O que mexeu no
código compartilhado e precisa de teste real aqui é pequeno: a recusa de rodar como `root`
(agora o termo vem da plataforma), a checagem de tela da GUI (agora feita pela plataforma) e a
atualização com uma VM ligada. O pacote testado é o `1.2.0~dev0`; a release difere dele só no
número da versão.

Regras do lab: um comando por vez (o terminal não aceita colar várias linhas). Não cole texto no
console serial. A GUI só abre no terminal do XFCE dentro do `mstsc`.

Antes de começar, no PC Windows: o hipervisor do lab só oferece KVM aninhado com o recurso
`HypervisorPlatform` desativado e o PC reiniciado. Ligue a VM depois disso.

## 1. Gerar o pacote 1.2.0~dev0

```bash
cd ~/edenvirt
```

```bash
git pull
```

```bash
git log --oneline -1
```

Esperado: o commit mais recente do `main` do GitHub (o último publicado do 1.2.0).

```bash
.venv/bin/pip install -e ".[gui,dev]"
```

```bash
.venv/bin/python -m pytest -q
```

Esperado: tudo verde, incluindo `test_qemu_golden`, `test_platforms_contract`,
`test_platforms_static` e os testes do instalador Windows (rodam no Linux, só leem arquivos).

```bash
packaging/build-deb.sh
```

```bash
lintian dist/edenvirt_1.2.0~dev0_all.deb
```

Esperado: sem erro nem aviso.

## 2. Ponto de partida (1.1.0 publicada)

A atualização que importa é da 1.1.0 (a última publicada) para a 1.2.0. Se o lab ainda tem o
programa do `install.sh` (cópia em `~/.local`), migre antes, pelo guia
[Migrar do install.sh](instalacao-deb.md#migrar-do-installsh), e gere a 1.1.0 da tag, em outra
pasta, sem mexer no repositório:

```bash
git -C ~/edenvirt worktree add ~/edenvirt-1.1.0 v1.1.0
```

```bash
cd ~/edenvirt-1.1.0
```

```bash
packaging/build-deb.sh
```

Instale e confira (copiar para `/tmp` evita o aviso do `_apt` sobre pasta da home):

```bash
cp dist/edenvirt_1.1.0_all.deb /tmp/
```

```bash
sudo apt install /tmp/edenvirt_1.1.0_all.deb
```

```bash
hash -r
```

```bash
edenvirt --version
```

Esperado: `edenvirt 1.1.0`, e `which edenvirt` em `/usr/bin/edenvirt`. O SHA-256 do pacote pode
diferir do publicado: o conteúdo do `.deb` depende das versões do `dpkg-deb` e do `xz` de quem
gera. Agora a VM de teste:

```bash
cd ~/edenvirt
```

```bash
edenvirt create atualiza --disk 4
```

```bash
edenvirt start atualiza
```

```bash
edenvirt list
```

Esperado: `atualiza` ligada.

## 3. Atualizar com a VM ligada

```bash
pgrep -af 'qemu-system.*atualiza'
```

Anote o PID. Copie o pacote novo para `/tmp` e instale por cima:

```bash
cp ~/edenvirt/dist/edenvirt_1.2.0~dev0_all.deb /tmp/
```

```bash
sudo apt install /tmp/edenvirt_1.2.0~dev0_all.deb
```

```bash
pgrep -af 'qemu-system.*atualiza'
```

Esperado: o mesmo PID.

```bash
pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'
```

```bash
edenvirt --version
```

Esperado: `edenvirt 1.2.0.dev0`. O daemon novo sobe sozinho.

```bash
edenvirt list
```

Esperado: `atualiza` continua **ligada** (o daemon novo a reconheceu pelo pidfile).

```bash
edenvirt stop atualiza --force
```

```bash
edenvirt list
```

Esperado: `atualiza` parada, e `pgrep -af 'qemu-system.*atualiza'` sem resultado.

## 4. Fumaça da CLI

```bash
edenvirt start atualiza
```

```bash
pgrep -af 'qemu-system.*atualiza' | grep -c 'spawn=deny'
```

Esperado: `1` (o sandbox continua ativo).

```bash
edenvirt stop atualiza --force
```

```bash
edenvirt delete atualiza --disk
```

## 5. Recusas que mudaram de lugar (o motivo deste roteiro)

A GUI sem ambiente gráfico, pelo SSH ou por um terminal sem `DISPLAY`:

```bash
env -u DISPLAY -u WAYLAND_DISPLAY -u QT_QPA_PLATFORM edenvirt-gui
```

Esperado: `edenvirt-gui: sem ambiente gráfico nesta sessão. Use a CLI (edenvirt) ou abra uma sessão com tela.`

```bash
echo $?
```

Esperado: `1`.

A GUI como root:

```bash
sudo edenvirt-gui
```

Esperado: `edenvirt-gui: não rode como root; use seu usuário comum.`

O daemon como root:

```bash
sudo /usr/bin/edenvirtd
```

Esperado: `edenvirtd: não rode como root. Use um usuário comum.` Se o caminho do executável for
outro, use `which edenvirtd` para achar.

## 6. GUI com tela

No terminal do XFCE (dentro do `mstsc`):

```bash
edenvirt-gui
```

Esperado: janela abre, barra de status mostra `edenvirtd 1.2.0.dev0 (aceleração kvm)`, o
assistente "Nova VM" abre e a lista atualiza. Feche a janela.

## 7. Host-only e reinício

```bash
sudo edenvirt-net hostonly list
```

Se não houver rede, crie uma de teste:

```bash
sudo edenvirt-net hostonly create lab
```

```bash
sudo reboot
```

Depois de voltar:

```bash
systemctl is-active edenvirt-net.service
```

Esperado: `active` e a rede `lab` com o bridge e os taps no `ip -br a`.

## 8. Critério de aprovação

- Suíte verde no lab e `lintian` limpo.
- Seção 3: mesmo PID após a atualização, VM reconhecida como ligada pelo daemon novo e desligada
  por ele.
- Sandbox ativo (`spawn=deny` presente).
- Seção 5: as três recusas com o texto exato e o código de saída `1` na GUI sem tela.
- GUI abre e mostra a versão nova com `aceleração kvm`.
- Host-only sobe após reinício.

Qualquer falha na seção 3 bloqueia a release. Depois da aprovação, o `.deb` da release
(`edenvirt_1.2.0_all.deb`) é gerado com a versão final e não precisa de novo teste completo: só
conferir `lintian` e o `SHA256SUMS`.
