# Exportar e importar VMs (arquivo .evm)

O arquivo `.evm` leva uma VM de um computador para outro, ou guarda uma cópia de segurança dela.
Funciona na CLI (`edenvirt export` e `edenvirt import`) e na GUI (botões **Exportar** e
**Importar**). Não usa root.

## O que vai no arquivo

- A configuração: nome, sistema, memória, CPUs, tamanho do disco, firmware, modo de rede e o nome
  da rede interna, se houver.
- O disco, no estado atual, compactado.
- As variáveis do firmware UEFI da VM (para a VM importada manter o que o firmware guardou).

## O que não vai

- **Snapshots.** Só o estado atual do disco é exportado. O comando avisa quantos ficaram de fora.
- **Estado de uma VM ligada.** A VM precisa estar desligada.
- **ISO** (o instalador): escolha de novo, em **Editar**.
- **MAC e tap.** A importação gera MAC novo, para duas cópias não brigarem na mesma rede. Um tap
  é do computador de origem, então a VM importada volta para NAT. Uma VM em rede host-only leva
  o nome da rede: se ela existir no computador de destino, a VM a usa; se não, volta para NAT com
  o aviso do comando para criá-la (`sudo edenvirt-net hostonly create NOME`).

## Exportar

```bash
edenvirt export debian13 ~/debian13.evm
```

Com a VM desligada. O nome do arquivo termina em `.evm`. Se o arquivo já existir, o comando
recusa; `--force` sobrescreve. O arquivo nasce com modo 600 e, se a exportação falhar, não sobra
arquivo pela metade. Discos grandes levam alguns minutos, e é preciso ter espaço livre para o
arquivo na pasta de destino.

Uma VM que nunca foi ligada ainda não tem disco: o arquivo leva só a configuração, e o disco
nasce no primeiro uso.

## Importar

```bash
edenvirt import ~/debian13.evm
```

Cria uma VM nova. Se o nome do arquivo já existir aqui, o comando recusa e sugere outro:

```bash
edenvirt import ~/debian13.evm --name debian13-2
```

Na GUI, **Importar** pergunta outro nome quando o do arquivo já está em uso, já com uma sugestão
preenchida.

Depois de importar, ligue como qualquer VM: `edenvirt start NOME`. Se o arquivo citava uma rede
interna que não existe neste computador, a VM vem sem ela e o comando avisa como criar a rede e
religar a placa (`edenvirt network create REDE`, depois **Editar**).

## Segurança

Trate um `.evm` de terceiros como qualquer programa baixado: só importe de quem você confia, porque
o disco pode conter o que a pessoa quiser. A importação reduz o risco do próprio arquivo, mas não
inspeciona o conteúdo do sistema dentro do disco.

- O arquivo é lido sem descompressão e sem extrair pastas: só três nomes fixos, só arquivo comum
  (sem link, dispositivo ou caminho com `..`), cada um com limite de tamanho.
- O manifesto tem campos estritos e o SHA-256 do disco e das variáveis é conferido.
- O disco é inspecionado antes de entrar na pasta da VM: só qcow2, sem arquivo de apoio (backing),
  sem arquivo de dados externo e sem criptografia. Um disco que apontasse para outros arquivos do
  seu computador é recusado.
- Tudo é extraído numa pasta temporária; se algo falhar, nada fica na pasta das VMs.

## Formato (versão 1, 2 e 3)

Um tar sem compressão com três itens, nesta ordem: `manifest.toml`, `disk.qcow2` (opcional) e
`OVMF_VARS.fd` (opcional). O manifesto traz `format = "edenvirt-vm"` e `version = 1`; a versão 2 só é usada quando a VM está em rede host-only (campo `network.hostonly`) e a versão 3 só quando a VM tem a compatibilidade de CPU ligada (campo `cpu_compat`); o EdenVirt lê as três. Uma versão
maior que a suportada é recusada com a orientação de atualizar o EdenVirt.
