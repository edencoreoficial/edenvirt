# Modo ponte: a VM na sua rede

Em ponte a VM aparece na rede local como outro computador: recebe IP do seu roteador e os
demais equipamentos conseguem acessá-la. Pense num switch virtual ligado na mesma tomada de
rede do seu computador.

> **Atenção (segurança):** a VM fica exposta na LAN. Atualize o sistema dela, use senhas
> fortes e não use ponte em rede que você não conhece (hotel, café, evento).

Só funciona em **rede cabeada**. Em Wi-Fi o ponto de acesso descarta os quadros com o MAC da
VM; use NAT.

## Linux

1. Crie ou edite a VM (desligada) e escolha a rede **Ponte**.
2. Na janela "Ponte", escolha a placa e clique em **Ativar ponte**.
3. Digite a senha de administrador e ligue a VM.

A ponte é refeita sozinha quando o computador reinicia. Para retirar, selecione a VM, botão
**Ponte**, **Remover ponte**.

Pelo terminal:

```bash
edenvirt edit NOME --network bridge
```

```bash
sudo edenvirt-net bridged add --iface PLACA --mac MAC_DA_VM
```

```bash
sudo edenvirt-net bridged list
```

```bash
sudo edenvirt-net bridged remove --mac MAC_DA_VM
```

O MAC aparece em `edenvirt show NOME`.

Por baixo, cada VM ganha uma interface `macvtap` sobre a placa. Consequência: **o computador
hospedeiro não conversa com a VM por essa rede** (os outros equipamentos conversam). Se você
precisa disso, adicione uma segunda rede ou use o modo tap com uma bridge sua
([rede-tap.md](rede-tap.md)).

## Windows 10 e 11

A ponte **ainda não está disponível** no Windows: fica fora do instalador. Use NAT.

Na versão experimental, duas causas de falha foram identificadas. Numa placa Realtek PCIe
GbE, a ponte não recebia endereço por DHCP enquanto o **checksum era calculado pela placa**.
O configurador agora desliga esse recurso na placa escolhida e devolve o valor anterior ao
remover a ponte.

No Windows 10, a VM não recebia endereço enquanto o adaptador `EdenVirtTap` entrava na ponte
aparecendo como desconectado. O configurador agora o deixa sempre conectado (propriedade
`Media Status`). Com esse ajuste, uma VM Alpine recebeu endereço e acessou a internet num Windows 10 LTSC, com a
ponte montada à mão. No Windows 10 a ponte não é criada automaticamente: em "Conexões de
Rede", selecione a placa e os adaptadores `EdenVirtTap` e escolha **Conexões de Ponte**.
No Windows 11, a ponte criada com a placa antes do `EdenVirtTap` saía com o endereço MAC da
placa, o `EdenVirtTap` ficava fora do modo promíscuo e a VM não recebia endereço. O configurador
agora põe o `EdenVirtTap` primeiro; assim, uma VM Alpine recebeu endereço e acessou a internet
em duas montagens seguidas. Com essa ordem a ponte usa o MAC do `EdenVirtTap`, e **o roteador
pode dar outro IP ao computador** enquanto a ponte existir.

Na ponte montada à mão, o mesmo vale: a VM só recebe endereço quando a **Ponte de Rede** usa o
MAC do `EdenVirtTap`. Se a VM não receber IP, clique em **Configurar**, exclua a Ponte de Rede e
monte de novo. Assim, uma VM Alpine recebeu endereço e acessou a internet num Windows 10. O MAC
de cada adaptador aparece com `Get-NetAdapter`, no PowerShell.

Os botões **Desligar**, **Ligar** e **Remover ponte** foram testados num Windows 10. Para remover,
exclua antes a Ponte de Rede em "Conexões de Rede"; na remoção, a internet do computador pode cair
por alguns segundos.

Ainda não testado: duas ou mais VMs em ponte.

## Solução de problemas

| Sintoma | Causa Raiz | Ação Corretiva | Prevenção |
|---------|------------|----------------|-----------|
| "a ponte desta VM não está configurada" (Linux) | a interface `macvtap` não existe, a placa mudou de nome ou o serviço de boot falhou | conferir `systemctl status edenvirt-net.service`; depois botão **Ponte**, **Ativar ponte** | não trocar a placa sem refazer a ponte |
| "não há agente de autenticação nesta sessão" (XFCE) | nenhum programa da sessão sabe pedir a senha | instalar um agente do polkit (no Debian, `sudo apt install mate-polkit`; no lab Arch, `polkit-gnome`), sair e entrar de novo na sessão | conferir com `pgrep -af polkit`: além do `polkitd` deve haver um agente |
| VM sem IP | cabo desconectado, Wi-Fi, ou a porta do switch só aceita um MAC | conferir o cabo; liberar mais de um MAC na porta (port security) | usar porta sem limite de MAC |
| VM sem IP dentro do VirtualBox (lab) | a placa do Linux de teste descarta MAC desconhecido | `VBoxManage modifyvm "NOME" --nic-promisc1 allow-all`, com a VM desligada | configurar o modo promíscuo ao criar o lab |
| VM sem IP no VirtualBox mesmo com `allow-all` | a placa virtual do convidado descarta o quadro endereçado ao MAC da VM (visto no lab; não confirmado em hardware real) | só em lab: `sudo ip link set PLACA promisc on`; desfazer com `promisc off` | não deixar ligado fora do lab, porque a placa passa a receber quadros de outros destinos |

Removeu uma VM em ponte no Linux pelo terminal? O `edenvirt delete` mostra o comando para
retirar a interface que sobrou.
