# Redes internas (VM com VM, sem root)

Uma **rede interna** liga VMs entre si e mais nada: não enxerga o host, a rede do laboratório
nem a internet. É o equivalente à "rede interna" do VirtualBox. Serve para montar cenários de
estudo (um servidor DHCP e dois clientes, um roteador entre duas redes, um firewall no meio) sem
precisar de root e sem tocar na sua rede real.

Para a VM falar com o host ou com a internet, continue usando NAT ou o modo tap
([rede-tap.md](rede-tap.md)). A rede interna é uma **segunda placa**: a VM pode ter NAT ou tap
na primeira e uma rede interna na segunda, ou só a rede interna (modo `none`).

## Como usar

```bash
edenvirt network create lab1
edenvirt create srv --disk 10 --internal lab1
edenvirt create cli1 --disk 10 --network none --internal lab1
edenvirt network list
```

Em uma VM existente (desligada):

```bash
edenvirt edit cli1 --internal lab1      # liga a segunda placa à rede
edenvirt edit cli1 --no-internal        # remove a placa
edenvirt edit cli1 --network none       # sem NAT/tap (precisa ter rede interna)
```

Apagar uma rede só funciona sem nenhuma VM usando-a:

```bash
edenvirt network delete lab1
```

Na GUI, **Nova VM** e **Editar** têm o campo **Rede interna**; o botão **Nova...** cria a rede
na hora (ela é registrada ao salvar).

## O que a rede não faz

- **Não há DHCP nem DNS.** Dentro das VMs, use IP fixo ou rode um servidor DHCP em uma delas
  (é um ótimo exercício). Exemplo, no Debian:
  ```bash
  sudo ip addr add 10.10.0.1/24 dev enp0s4   # no servidor (o nome da interface varia)
  sudo ip addr add 10.10.0.2/24 dev enp0s4   # em outra VM
  ping 10.10.0.1
  ```
- Não liga ao host. Para isso, use tap.

## Como funciona

Cada rede interna tem um processo pequeno, o **switch** (`python -m edenvirt.backend.switch`),
que aprende os MACs e encaminha só ao destino certo (broadcast e MAC desconhecido vão a todos).
Ele:

- **sobe com a primeira VM** da rede e **sai sozinho** poucos segundos depois que a última
  desliga;
- roda em processo separado do daemon: reiniciar o `edenvirtd` não derruba a rede nem as VMs;
- escuta num socket Unix em `$XDG_RUNTIME_DIR/edenvirt/.net/NOME/switch.sock` (modo `600`, pasta
  `700`), então só o seu usuário conecta;
- limita o tamanho dos quadros, a fila de cada VM e o número de conexões; uma VM lenta perde
  quadros, não trava as outras;
- é um processo por rede: redes diferentes não se enxergam.

O QEMU conecta nele com `-netdev stream,...,server=off,addr.type=unix`, dentro do mesmo sandbox
seccomp das demais VMs (`spawn=deny`, `elevateprivileges=deny`). Nada roda como root.

As redes ficam cadastradas em `~/.config/edenvirt/networks/NOME.toml`. Uma VM guarda só o nome
da rede e o MAC da segunda placa (tabela `[internal]` no TOML); VMs antigas continuam válidas
sem migração.

## Segurança

- Quem conecta no socket lê todo o tráfego da rede: por isso o socket é `600` no diretório de
  runtime do usuário.
- A rede interna **não filtra** nada entre as VMs: confie nas VMs que você coloca nela.
- Uma VM em rede interna não tem caminho para o host nem para a internet, a menos que você dê
  outra placa a ela (NAT ou tap) ou configure uma das VMs como roteador.
