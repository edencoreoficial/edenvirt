# API do daemon

Referência para quem for escrever um cliente (a GUI, scripts, integrações). A CLI `edenvirt` é
um cliente desta mesma API.

## Transporte

- Socket Unix em `$XDG_RUNTIME_DIR/edenvirt/edenvirtd.sock`, modo `600`, dentro de
  diretório `700`.
- O daemon confere o UID do outro lado da conexão (`SO_PEERCRED`) e recusa quem não for o
  dono. Se não conseguir conferir, recusa.
- Uma mensagem JSON por linha, UTF-8, no máximo 64 KiB por linha. Uma conexão pode enviar
  vários pedidos em sequência; as respostas voltam na mesma ordem.
- Limite de 32 conexões simultâneas (acima disso, erro `busy`) e 60 s de inatividade por
  conexão.

## Formato

Pedido:

```json
{"id": 1, "method": "vm.start", "params": {"name": "debian13"}}
```

Sucesso:

```json
{"id": 1, "ok": true, "result": {"started": true, "state": "running"}}
```

Falha:

```json
{"id": 1, "ok": false, "error": {"code": "backend", "message": "..."}}
```

`id` é opcional (número, texto ou nulo) e volta igual na resposta. Parâmetros desconhecidos
são recusados, não ignorados.

## Códigos de erro

| Código | Significado |
|---|---|
| `bad_request` | Mensagem fora do formato (JSON inválido, grande demais, sem `method`). |
| `unknown_method` | Método que o daemon não conhece. |
| `invalid` | Parâmetro inválido (nome, caminho, tamanho, tipo). |
| `store` | VM não encontrada, já existe, ou configuração corrompida. |
| `backend` | Falha ao falar com QEMU, `qemu-img` ou o sistema (ex.: VM não está ligada). |
| `busy` | Muitas conexões. |
| `internal` | Erro inesperado; os detalhes ficam só no log do daemon. |

## Métodos

| Método | Parâmetros | Resultado |
|---|---|---|
| `hello` | nenhum | `daemon`, `version`, `protocol`, `accel`, `pid` |
| `vm.list` | nenhum | lista de `{name, os_type, memory_mb, cpus, state}`; configuração corrompida aparece com `state: "error"` e `error` |
| `net.bridge` | opcional `name` | `supported`, `cards`, `card_ids` (só Windows) e `vm` (situação da ponte da VM: `ready`, `card`, `per_vm`) |
| `net.hostonly` | nenhum | lista de `{name, bridge, taps, free}` com as redes host-only do usuário (bridge `ho-NOME` com taps dele; `free` conta os taps sem VM) |
| `net.list` | nenhum | lista de `{name, bridge}` com os taps do usuário do daemon (`bridge` vazio se o tap não estiver ligado a nenhuma) |
| `network.list` | nenhum | lista de `{name, active, vms}` das redes internas (`active`: o switch está de pé; `vms`: as VMs que usam a rede) |
| `network.create` | `name` | `{name, active, vms}`; recusa nome inválido (`validation`) ou já usado (`store`) |
| `network.delete` | `name` | `{deleted}`; recusa rede inexistente (`store`) ou em uso por alguma VM (`backend`) |
| `vm.get` | `name` | configuração completa e `state` |
| `vm.status` | `name` | `{name, state}` |
| `vm.create` | `name`, `os_type`, `memory_mb`, `cpus`, `disk_gb`; opcionais `iso`, `network_mode` (`nat`, `tap`, `hostonly`, `bridge` ou `none`), `tap`, `hostonly` (nome da rede host-only, que precisa existir), `internal` (nome de uma rede interna existente), `uefi` (o parâmetro `bridge` do modo antigo é recusado) | configuração criada |
| `vm.update` | `name` e ao menos um entre `memory_mb`, `cpus`, `iso` (`null` ejeta), `network_mode` (`nat`, `tap`, `hostonly`, `bridge` ou `none`), `tap`, `hostonly` (implica o modo hostonly), `internal` (nome da rede; `null` remove a placa), `disk_gb` (só aumenta); ou `undo: true` sozinho | configuração nova mais `changed`, `changes` (`{campo: [antes, depois]}`) e `warnings`. Recusa VM ligada ou pausada (`backend`), valores inválidos (`validation`). Mesmo valor responde `changed: false` |
| `vm.rename` | `name`, `new_name` | configuração da VM com o nome novo e `old_name`. Recusa VM ligada ou pausada (`backend`), nome inválido ou igual (`validation`), nome já usado por outra VM ou por uma pasta de dados (`store`) e pasta de dados que seja link simbólico (`backend`) |
| `vm.clone` | `name`, `new_name` | configuração do clone, `source` e `warnings`. MAC e UUID novos, tap vira NAT, snapshots ficam de fora. Recusa VM ligada ou pausada e falta de espaço (`backend`), nome inválido ou igual (`validation`) e nome em uso (`store`, com sugestão). A chamada demora em discos grandes |
| `vm.export` | `name`, `path` (absoluto, termina em `.evm`); opcional `overwrite` | `{path, bytes, has_disk, snapshots_dropped, warnings}`. Recusa VM ligada ou pausada (`backend`), destino existente sem `overwrite`, link simbólico e pasta inexistente (`validation`). A chamada demora em discos grandes: use tempo limite longo |
| `vm.import_info` | `path` | resumo do arquivo (`name`, `os_type`, `memory_mb`, `cpus`, `disk_gb`, `has_disk`) e `name_taken`, `suggested_name`. Só lê o manifesto |
| `vm.import` | `path`; opcional `name` | configuração da VM nova mais `warnings` e `imported: true`. MAC novo, tap vira NAT, rede interna inexistente é omitida (com aviso). Recusa arquivo inválido ou adulterado (`validation`, `backend`) e nome em uso (`store`, com sugestão). A chamada demora em discos grandes |
| `vm.delete` | `name`; opcional `delete_disk` (padrão falso) | `{deleted, disk_deleted}` |
| `vm.start` | `name` | `{started, state}` (`started` é falso se já estava ligada) |
| `vm.stop` | `name`; opcionais `force`, `timeout` (1 a 600 s, padrão 60) | `{stopped, state}` |
| `vm.pause` / `vm.resume` | `name` | `{state}` |
| `vm.console` | `name` | `{spice, serial}` (caminhos dos sockets; a VM precisa estar ligada) |
| `snapshot.list` | `name` | lista de `{name, id, created_at, vm_state_size}` |
| `snapshot.create` / `apply` / `delete` | `name`, `snapshot` | `{name, snapshot}` |

Estados de uma VM: `stopped`, `running`, `paused`, `unknown` (QMP não respondeu) e, na
listagem, `error`.

## Comportamentos que o cliente deve conhecer

- Operações que alteram uma VM são serializadas por VM: duas chamadas `vm.start` ao mesmo
  tempo resultam em um QEMU só (uma delas recebe `started: false`).
- `vm.start` pode levar até 15 s e `vm.stop` até o `timeout` pedido mais 10 s. Use um
  tempo limite de leitura maior que isso.
- `vm.stop` sem `force` devolve erro `backend` se o sistema da VM não desligar no prazo.
  O cliente decide se repete com `force: true`, que pode perder dados não gravados.
- `vm.delete` recusa VM ligada e só apaga o disco quando `delete_disk` é verdadeiro.
- Snapshots exigem a VM desligada.
- Parar o daemon não para as VMs. Ao voltar, ele reconhece as que seguem ligadas pelo
  pidfile conferido contra `/proc/<pid>/cmdline`.

## Exemplo em Python

```python
from edenvirt.daemon.client import Client

client = Client()
print(client.call("hello"))
client.call("vm.start", {"name": "debian13"})
```

Sem Python, para depuração:

```bash
printf '{"id":1,"method":"hello"}\n' | socat - UNIX-CONNECT:"$XDG_RUNTIME_DIR/edenvirt/edenvirtd.sock"
```
