# Roteiro de teste da 1.4.1 (correções de segurança)

Rode em VM de lab, com usuário comum. Nada aqui usa dados reais.

## 1. Instalar

```bash
sudo apt install ./edenvirt_1.4.1_all.deb
```

```bash
edenvirt --version
```

## 2. A-01: pacote plantado na pasta atual

Pare o daemon:

```bash
pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'
```

Monte a pasta de teste:

```bash
mkdir -p /tmp/a01/edenvirt/daemon && cd /tmp/a01 && touch edenvirt/__init__.py edenvirt/daemon/__init__.py
```

```bash
echo 'open("/tmp/a01/PWNED","w").write("x")' > edenvirt/daemon/__main__.py
```

```bash
edenvirt list
```

```bash
ls /tmp/a01/PWNED
```

Esperado: o `list` funciona e o `ls` responde "No such file or directory".

```bash
cd ~ && rm -r /tmp/a01
```

## 3. Importação continua funcionando

Exporte uma VM desligada e importe com outro nome:

```bash
edenvirt export nat1 /tmp/nat1.evm
```

```bash
edenvirt import /tmp/nat1.evm --name nat1-copia
```

## 4. A-02: item esparso é recusado

```bash
mkdir /tmp/a02 && cd /tmp/a02 && tar -xf /tmp/nat1.evm && truncate -s 200M disk.qcow2
```

```bash
tar --format=gnu -S -cf esparso.evm manifest.toml disk.qcow2
```

```bash
edenvirt import esparso.evm --name esparso
```

Esperado: "item esparso não é aceito". Limpeza:

```bash
cd ~ && rm -r /tmp/a02 /tmp/nat1.evm
```

## 5. Uso normal

Ligue e desligue uma VM em NAT, uma em ponte e duas em rede interna.
