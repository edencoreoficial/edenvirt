# Rede de laboratório (modo tap)

Por padrão a VM usa **NAT**: acessa a internet, sem nenhuma preparação, mas outras máquinas
não a alcançam. Para laboratório de redes (roteadores virtuais, PPPoE, VPN, VLAN) você precisa
de uma rede em que as VMs conversem entre si e com o host na camada 2. É para isso que existe
o modo `tap`.

## Por que tap e não bridge com helper

O QEMU tem um programa auxiliar (`qemu-bridge-helper`) que cria a interface de rede da VM, mas
ele precisa de privilégio. O sandbox do QEMU (`-sandbox on`) impede que qualquer programa
executado depois ganhe privilégio, então o helper falha com "failed to create tun device:
Operation not permitted". Testado em Debian 13 com KVM real. Para não desligar o sandbox, o
privilégio é usado **uma vez**, fora do QEMU: o administrador cria um tap que já pertence ao seu
usuário e o QEMU apenas o abre. O sandbox continua completo, sem helper e sem root.

Para uma rede só entre o computador e as VMs, sem pensar em taps, veja
[rede-hostonly.md](rede-hostonly.md).

## Preparar (uma vez)

Instale o `edenvirt-net` (copia o script para `/usr/local/sbin`, dono root, e a unidade systemd):

```bash
./install.sh --net
```

Crie a rede de laboratório. O comando pede senha do sudo e cria uma bridge isolada (sem placa
física, então não mexe na sua conexão nem no SSH) e um tap do seu usuário ligado a ela:

```bash
sudo edenvirt-net setup
```

Opções úteis: `--ip 10.99.0.1/24` dá um endereço ao host na bridge (as VMs alcançam o host),
`--bridge NOME`, `--tap NOME`, `--user USUARIO`. O resultado fica registrado em
`/etc/edenvirt/net.conf` e volta sozinho depois de reiniciar a máquina
(`edenvirt-net.service`).

Para mais VMs ao mesmo tempo, crie um tap para cada uma (o kernel liga cada tap a um QEMU só):

```bash
sudo edenvirt-net add-tap --tap tap-vm2
```

## Usar

```bash
edenvirt net
edenvirt create roteador --network tap --tap tap-eden --iso ~/isos/chr.iso
edenvirt start roteador
```

`edenvirt net` lista os taps do seu usuário e a bridge de cada um. Na interface gráfica, o
formulário **Nova VM** oferece "Rede de laboratório (tap)" com a lista desses taps.

## Conferir e desfazer

```bash
sudo edenvirt-net list
sudo edenvirt-net remove --tap tap-vm2
sudo edenvirt-net remove --bridge br-eden
```

O `edenvirt-net` só remove o que ele mesmo criou. Para desinstalar tudo:
`sudo systemctl disable edenvirt-net.service`, `sudo rm /usr/local/sbin/edenvirt-net
/etc/systemd/system/edenvirt-net.service` e `sudo systemctl daemon-reload`.

## Ligar a bridge à placa física

O `edenvirt-net` nunca coloca a placa física numa bridge, porque isso derruba a conexão (inclusive
o SSH) se feito sem cuidado. Se precisar da VM na sua LAN, crie a bridge com a ferramenta de
rede do seu sistema (netplan, systemd-networkd, NetworkManager) e depois ligue o tap a ela:

```bash
sudo edenvirt-net add-tap --bridge NOME_DA_SUA_BRIDGE --tap tap-lan
```

## Segurança

- O QEMU roda sem root, com sandbox completo (`spawn=deny` incluído), e só abre o tap que é
  seu. Se o tap não existir ou for de outro usuário, o `edenvirt start` recusa com a ação
  corretiva.
- O `edenvirt-net` é o único componente que roda como root. Fica em `/usr/local/sbin`, longe de
  pastas que o usuário possa alterar, valida cada nome e usuário, lê o `net.conf` sem executá-lo e
  só mexe em interfaces que registrou. Não ativa roteamento nem NAT.
- Uma VM em tap enxerga a rede da bridge inteira. Em bridge isolada isso é só o laboratório; em
  bridge ligada à LAN, trate a VM como uma máquina nova da sua rede.

## Migrar de uma VM em modo bridge (versões antigas)

O modo `bridge` com helper nunca funcionou com o sandbox. Uma VM criada com ele não inicia e a
mensagem aponta esta página. Recrie a VM com `--network tap --tap NOME`.
