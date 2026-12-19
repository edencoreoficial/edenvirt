# Roteiro de teste em lab, EdenVirt 1.1.0 (camada de plataforma)

Lab: Debian 13 com KVM real (a VM `vm-projetos-edencore`). A 1.1.0 é uma refatoração interna: o
comportamento no Linux não pode mudar. O teste mais importante é o da atualização com uma VM
ligada (seção 3): a 1.1.0 precisa reconhecer e desligar uma VM iniciada pela 1.0.0.

Regras do lab: um comando por vez (o terminal não aceita colar várias linhas). Não cole texto no
console serial. A GUI só abre no terminal do XFCE dentro do `mstsc`.

## 1. Gerar o pacote 1.1.0

```bash
cd ~/edenvirt
```

```bash
git pull
```

```bash
.venv/bin/pip install -e ".[gui,dev]"
```

```bash
.venv/bin/python -m pytest -q
```

Esperado: tudo verde, incluindo `test_qemu_golden`, `test_platforms_contract` e
`test_platforms_static`.

```bash
packaging/build-deb.sh
```

```bash
lintian dist/*.deb
```

Esperado: sem erro nem aviso. Guarde o nome do arquivo gerado (`edenvirt_1.1.0~dev0_all.deb`).

## 2. Preparar o ponto de partida (1.0.0 instalada)

```bash
edenvirt --version
```

Esperado: `edenvirt 1.0.0`. Se não for, instale o `.deb` da 1.0.0 (`sudo apt install ./edenvirt_1.0.0_all.deb`).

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

Anote o PID. Agora instale a 1.1.0 por cima:

```bash
sudo apt install ./dist/edenvirt_1.1.0~dev0_all.deb
```

```bash
pgrep -af 'qemu-system.*atualiza'
```

Esperado: o mesmo PID (a VM não foi derrubada pela atualização).

```bash
pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'
```

```bash
edenvirt --version
```

Esperado: `edenvirt 1.1.0.dev0`. O daemon novo sobe sozinho.

```bash
edenvirt list
```

Esperado: `atualiza` continua **ligada** (o daemon novo reconheceu a VM pelo pidfile).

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
edenvirt snapshot atualiza --help
```

```bash
edenvirt stop atualiza --force
```

```bash
edenvirt delete atualiza --disk
```

## 5. Fumaça da GUI

No terminal do XFCE (dentro do `mstsc`):

```bash
edenvirt-gui
```

Esperado: janela abre, barra de status mostra `edenvirtd 1.1.0.dev0 (aceleração kvm)`, o assistente
"Nova VM" abre e a lista atualiza. Feche a janela.

## 6. Host-only e reinício

```bash
sudo edenvirt-net hostonly list
```

Esperado: as redes que já existiam. Se não houver nenhuma, crie uma de teste:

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

## 7. Critério de aprovação

- Suíte verde no lab e `lintian` limpo.
- Seção 3: mesmo PID após a atualização, VM reconhecida como ligada pelo daemon novo e desligada
  por ele.
- Sandbox ativo (`spawn=deny` presente).
- GUI abre e mostra a versão nova.
- Host-only sobe após reinício.

Qualquer falha na seção 3 bloqueia a release.
