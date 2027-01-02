# Redes internas (VM com VM, sem root)

Uma **rede interna** liga VMs entre si e mais nada: não enxerga o host, a rede do laboratório
nem a internet. Serve para montar cenários de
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

### VM com NetworkManager (Debian com ambiente gráfico, AlmaLinux, Rocky, Fedora)

O NetworkManager gerencia todas as placas e pode apagar o IP posto com `ip addr add`, porque tenta
DHCP numa rede que não tem DHCP. Nos exemplos, `enp0s2` é a placa NAT e `enp0s3` a da rede interna;
confira os nomes com `ip -br link`.

**Teste rápido** (vale até reiniciar a VM): tire a placa interna do NetworkManager antes do IP.

```bash
sudo nmcli dev set enp0s3 managed no
sudo ip link set enp0s3 up
sudo ip addr add 10.10.0.1/24 dev enp0s3
```

**Configuração permanente:** um perfil para cada placa. `Wired connection 1` é o nome do perfil que o
NetworkManager cria sozinho; em português pode ser `Conexão cabeada 1`. Veja o seu com
`nmcli con show`.

```bash
# Prende o perfil existente (DHCP do NAT) à primeira placa
sudo nmcli con mod "Wired connection 1" connection.interface-name enp0s2
# Cria o perfil da rede interna, com IP fixo e sem rota padrão
sudo nmcli con add type ethernet ifname enp0s3 con-name interna \
  ipv4.method manual ipv4.addresses 10.10.0.1/24 ipv4.never-default yes ipv6.method disabled
sudo nmcli con up "Wired connection 1"
sudo nmcli con up interna
```

Se você usou o teste rápido antes, devolva a placa com `sudo nmcli dev set enp0s3 managed yes`.

**Sintoma:** depois de ligar a VM a uma rede interna, a placa NAT fica sem IP e sem internet.
**Causa raiz:** o perfil único do NetworkManager não está preso a uma placa. Ele pode subir na placa
interna, que não tem DHCP, e a placa NAT fica sem perfil.
**Ação corretiva:** aplique a configuração permanente acima.
**Prevenção:** prenda o perfil à placa NAT antes de acrescentar a segunda placa.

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
