# Roteiro de teste em lab, EdenVirt 0.10.0 (exportar e importar)

Objetivo: provar, com KVM real, que uma VM exportada vira um arquivo `.evm` e volta como VM nova
que liga, que arquivos hostis são recusados sem deixar rastro e que a GUI faz o mesmo. Os passos
1 a 4 rodam no SSH. O passo 5 usa a GUI: só funciona no terminal XFCE dentro da sessão `mstsc`
(túnel no PowerShell: `ssh -L 3390:localhost:3389 edencore@192.168.20.204`, mantido aberto, e
`mstsc` em `localhost:3390`).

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

Esperado: `edenvirt 0.10.0.dev0`, testes verdes, ruff e shellcheck sem saída.

## 2. Exportar e importar pela CLI

Cria uma VM, liga para o disco nascer, desliga e tira um snapshot:

```bash
edenvirt create exp-a --os other --memory 512 --cpus 1 --disk 1
```

```bash
edenvirt start exp-a
```

```bash
sleep 8
```

```bash
edenvirt stop exp-a --force
```

```bash
edenvirt snapshot create exp-a s1
```

Exporte. Esperado: aviso de que 1 snapshot não vai no arquivo.

```bash
edenvirt export exp-a ~/exp-a.evm
```

```bash
ls -l ~/exp-a.evm
```

```bash
tar -tvf ~/exp-a.evm
```

Esperado: arquivo com modo `-rw-------` e três itens, `manifest.toml`, `disk.qcow2` e
`OVMF_VARS.fd`.

Exportar de novo recusa (arquivo existe), e `--force` sobrescreve:

```bash
edenvirt export exp-a ~/exp-a.evm
```

```bash
edenvirt export exp-a ~/exp-a.evm --force
```

Exportar com a VM ligada recusa:

```bash
edenvirt start exp-a
```

```bash
edenvirt export exp-a ~/outra.evm
```

```bash
edenvirt stop exp-a --force
```

Importe com o mesmo nome (esperado: recusa e sugere `exp-a-2`) e depois com outro nome:

```bash
edenvirt import ~/exp-a.evm
```

```bash
edenvirt import ~/exp-a.evm --name exp-b
```

```bash
edenvirt show exp-a
```

```bash
edenvirt show exp-b
```

Esperado: `exp-b` com os mesmos recursos de `exp-a` e MAC diferente. Os snapshots não vieram:

```bash
edenvirt snapshot list exp-b
```

Ligue a VM importada e confirme que o firmware sobe (console serial, saia com Ctrl+]):

```bash
edenvirt start exp-b
```

```bash
edenvirt status exp-b
```

```bash
edenvirt stop exp-b --force
```

## 3. Arquivos hostis

Nenhum deve criar VM nem deixar pasta `.import-*`:

```bash
echo "isto nao e tar" > ~/falso.evm
```

```bash
edenvirt import ~/falso.evm --name hostil
```

```bash
gzip -k ~/exp-a.evm
```

```bash
edenvirt import ~/exp-a.evm.gz --name hostil
```

Adulterar um byte do disco dentro do tar (o SHA-256 deve recusar):

```bash
cp ~/exp-a.evm ~/adulterado.evm
```

```bash
printf 'X' | dd of=$HOME/adulterado.evm bs=1 seek=4096 conv=notrunc
```

```bash
edenvirt import ~/adulterado.evm --name hostil
```

Esperado nos três: erro claro, e a conferência final abaixo sem `hostil` e sem pasta temporária:

```bash
edenvirt list
```

```bash
ls -a ~/.local/share/edenvirt/vms
```

## 4. Disco com backing file

```bash
mkdir -p ~/evm-hostil && cd ~/evm-hostil
```

```bash
qemu-img create -f qcow2 base.qcow2 1G
```

```bash
qemu-img create -f qcow2 -b base.qcow2 -F qcow2 disk.qcow2
```

Monte um `.evm` com esse disco e um manifesto copiado do `exp-a.evm`; a importação deve recusar
com a mensagem sobre arquivo de apoio (backing). Esse caso está coberto pelo teste automatizado
`test_import_refuses_backing_file`; aqui basta confirmar que o teste passou no passo 1.

## 5. GUI

Feche qualquer janela antiga do `edenvirt-gui` e abra de novo:

```bash
edenvirt-gui
```

1. Com `exp-a` selecionada (parada): **Exportar** está ligado. Clique, escolha a pasta, digite
   `gui-a` sem extensão. Esperado: arquivo `gui-a.evm` criado, sem aviso de erro.
2. **Importar** está ligado mesmo sem VM selecionada. Escolha `gui-a.evm`. Esperado: pergunta de
   novo nome, já com `exp-a-2`. Aceite: a VM aparece na lista.
3. Cancele o seletor de arquivo em **Exportar** e em **Importar**: nada acontece.
4. Selecione uma VM ligada: **Exportar** fica desligado.
5. Abra **Nova VM**, tipo **Windows**, **Avançar** duas vezes. Esperado: memória sugerida de no
   máximo metade da memória do lab (768 MB no lab de 1973 MB), sem aviso vermelho.

## 6. Limpeza

```bash
edenvirt delete exp-a --disk --yes
```

```bash
edenvirt delete exp-b --disk --yes
```

```bash
edenvirt delete exp-a-2 --disk --yes
```

```bash
rm -rf ~/exp-a.evm ~/exp-a.evm.gz ~/falso.evm ~/adulterado.evm ~/evm-hostil ~/gui-a.evm
```

```bash
edenvirt list
```

## Checklist de segurança da 0.10.0

- [ ] Nenhum passo exigiu root
- [ ] O `.evm` foi gravado com modo 600
- [ ] Exportar recusa VM ligada e destino existente sem `--force`
- [ ] Arquivo falso, compactado e adulterado foi recusado sem criar VM nem pasta `.import-*`
- [ ] A VM importada tem MAC novo e não trouxe snapshots
- [ ] A VM importada liga normalmente
