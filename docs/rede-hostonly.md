# Rede host-only (só entre o computador e as VMs)

Uma rede host-only liga o seu computador (o host) e as VMs numa rede própria: as VMs falam entre
si e com o computador, e **não** têm internet nem enxergam o resto da sua LAN. Serve para
laboratório em que a VM não deve sair para fora, por exemplo para testar um servidor, um
roteador ou um firewall virtual a partir do próprio computador.

Para uma VM com internet use NAT (o padrão). Para VMs que conversam só entre si, sem o
computador, use a [rede interna](redes-internas.md). Para controlar o endereçamento e os taps à
mão, use o [modo tap](rede-tap.md).

## Como funciona

A rede é uma bridge `ho-NOME` do Linux, sem placa física, sem NAT e sem roteamento, com um IP do
computador nela. Cada VM ligada ocupa um tap dessa rede, e o EdenVirt escolhe um tap livre sozinho
na hora de ligar (e o libera ao desligar). Por isso a configuração da VM guarda só o **nome da
rede**, e a VM continua funcionando se outro tap for escolhido da próxima vez. Criar a rede exige
root uma vez; depois, tudo roda sem root e com o sandbox completo do QEMU.

## Criar a rede (uma vez)

Instale o `edenvirt-net`, se ainda não tiver (veja [rede-tap.md](rede-tap.md)):

```bash
./install.sh --net
```

Crie a rede. O nome tem 1 a 8 caracteres (`a-z`, `0-9`, `-`):

```bash
sudo edenvirt-net hostonly create lab
```

Opções: `--ip 10.99.0.1/24` (padrão: o primeiro `10.99.N.1/24` livre), `--taps 8` (quantas VMs
podem ficar ligadas ao mesmo tempo nessa rede; padrão 8, máximo 16) e `--user USUARIO`. Rodar de
novo com mais `--taps` aumenta a reserva. A rede volta sozinha depois de reiniciar o computador
(`edenvirt-net.service`).

Conferir:

```bash
sudo edenvirt-net hostonly list
edenvirt net --hostonly
```

## Usar

```bash
edenvirt create servidor --hostonly lab
edenvirt edit servidor --hostonly lab
edenvirt start servidor
```

`--hostonly` já implica `--network hostonly`. Na interface gráfica, **Nova VM** e **Editar**
oferecem "Só com o computador (host-only)", com a lista das suas redes. Dentro da VM, configure um
IP fixo na mesma sub-rede do computador. Não há DHCP: por exemplo, com a rede `10.99.0.1/24`, dê
`10.99.0.10/24` à VM e use `10.99.0.1` como o endereço do computador.

Combina com a rede interna: uma VM pode ter host-only como rede principal e uma segunda placa em
rede interna.

## Remover

Desligue as VMs que usam a rede e rode:

```bash
sudo edenvirt-net hostonly delete lab
```

A VM que usava a rede continua existindo; troque a rede dela em **Editar**.

## Segurança

- O computador tem um IP na bridge, então **as VMs alcançam qualquer serviço do computador que
  escute em todas as interfaces** (`0.0.0.0`), como SSH, bancos de dados e painéis. Confira o que
  está exposto com `ss -tlnp` e, se preciso, faça o serviço escutar só em endereços específicos ou
  use o firewall do computador. O EdenVirt não altera o firewall.
- A bridge não tem placa física, NAT nem `ip_forward`: as VMs não saem para a internet nem para a
  LAN por este caminho (a menos que você ative roteamento por conta própria).
- Root só no `edenvirt-net`, que valida nome, endereço e usuário e só mexe no que ele mesmo criou
  (registrado em `/etc/edenvirt/net.conf`). Os taps pertencem ao seu usuário; o daemon só usa
  taps seus que estejam na bridge da rede escolhida.
- Duas VMs na mesma rede se enxergam entre si. Não ligue na mesma rede VMs que não devem se falar:
  crie outra rede.
