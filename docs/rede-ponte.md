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

Precisa do EdenVirt instalado **para todos os usuários** (o instalador pergunta). Na instalação
só para o seu usuário, o botão **Ponte** não aparece.

1. Desligue a VM, escolha a rede **Ponte** e abra **Mais > Ponte**.
2. Escolha a placa cabeada, clique em **Configurar** e confirme o pedido de administrador.
3. Ligue a VM.

**Configurar** instala o adaptador virtual `EdenVirtTap` (driver TAP-Windows6 da OpenVPN) e
monta a Ponte de Rede do Windows. **Desligar** só impede que novas VMs usem a ponte. **Remover
ponte** apaga a ponte e o adaptador quando a ponte tem só a placa e os `EdenVirtTap`; se tiver
outros adaptadores, exclua-a antes em "Conexões de Rede".

Ao montar e ao remover, a internet pode cair por até um minuto, e **o roteador pode dar outro IP
ao computador** enquanto a ponte existir. A ponte é criada pela mesma interface que "Conexões de
Rede" usa, que a Microsoft não documenta: se ela falhar, a mensagem pede a montagem à mão
(selecione a placa e os adaptadores `EdenVirtTap` e escolha **Conexões de Ponte**).

Ajustes que o configurador faz para a VM receber endereço: põe o `EdenVirtTap` na ponte antes da
placa, deixa o adaptador sempre conectado e desliga o cálculo de checksum na placa escolhida (o
valor anterior volta ao remover).

Testado num Windows 11 e num Windows 10: **Configurar**, VM Alpine recebendo endereço e
**Remover ponte**, com o computador de volta à rede. Não testado: duas ou mais VMs em ponte.

## Solução de problemas

| Sintoma | Causa Raiz | Ação Corretiva | Prevenção |
|---------|------------|----------------|-----------|
| "a ponte desta VM não está configurada" (Linux) | a interface `macvtap` não existe, a placa mudou de nome ou o serviço de boot falhou | conferir `systemctl status edenvirt-net.service`; depois botão **Ponte**, **Ativar ponte** | não trocar a placa sem refazer a ponte |
| "não há agente de autenticação nesta sessão" (XFCE) | nenhum programa da sessão sabe pedir a senha | instalar um agente do polkit (no Debian, `sudo apt install mate-polkit`; no lab Arch, `polkit-gnome`), sair e entrar de novo na sessão | conferir com `pgrep -af polkit`: além do `polkitd` deve haver um agente |
| VM sem IP | cabo desconectado, Wi-Fi, ou a porta do switch só aceita um MAC | conferir o cabo; liberar mais de um MAC na porta (port security) | usar porta sem limite de MAC |
| VM sem IP com o Linux rodando numa VM de lab | a placa do Linux de teste descarta MAC desconhecido | liberar o modo promíscuo na placa virtual, nas configurações do hipervisor do lab, com a VM desligada | configurar o modo promíscuo ao criar o lab |
| VM sem IP no lab mesmo com o modo promíscuo liberado no hipervisor | a placa virtual do convidado descarta o quadro endereçado ao MAC da VM (visto no lab; não confirmado em hardware real) | só em lab: `sudo ip link set PLACA promisc on`; desfazer com `promisc off` | não deixar ligado fora do lab, porque a placa passa a receber quadros de outros destinos |

Removeu uma VM em ponte no Linux pelo terminal? O `edenvirt delete` mostra o comando para
retirar a interface que sobrou.
