# Modo ponte: a VM na sua rede

Em ponte a VM aparece na rede local como outro computador: recebe IP do seu roteador e os
demais equipamentos conseguem acessá-la. Pense num switch virtual ligado na mesma tomada de
rede do seu computador.

> **Atenção (segurança):** a VM fica exposta na LAN. Atualize o sistema dela, use senhas
> fortes e não use ponte em rede que você não conhece (hotel, café, evento).

Só funciona em **rede cabeada**. Em Wi-Fi o ponto de acesso descarta os quadros com o MAC da
VM; use NAT.

## Linux (pacote .deb)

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

O EdenVirt precisa estar instalado **para todos os usuários** (opção no início do
instalador). Na instalação "só para mim" o botão Ponte fica desabilitado.

1. Crie ou edite a VM e escolha a rede **Ponte**.
2. Na janela "Ponte do EdenVirt", escolha a placa cabeada e quantas VMs em ponte você quer
   ligar ao mesmo tempo (1 a 4).
3. Clique em **Configurar** e aceite o pedido de administrador. A internet do computador cai
   enquanto a ponte é montada. O EdenVirt espera até um minuto o endereço IPv4 e o gateway
   voltarem; se não voltarem, ele remove a ponte e os adaptadores e avisa.

O que é criado: um adaptador virtual `EdenVirtTap` por VM simultânea (driver TAP-Windows6,
GPLv2) e a "Ponte de Rede" do Windows unindo a placa a eles. A ponte vale para o computador
todo, não para uma VM só.

| Botão | O que faz |
|-------|-----------|
| Configurar | cria os adaptadores e monta a ponte |
| Desligar | desativa os adaptadores; nenhum programa consegue usá-los |
| Ligar | reativa os adaptadores |
| Remover ponte | apaga os adaptadores e a ponte que o EdenVirt criou |

**Segurança no Windows:** enquanto a ponte está ligada e sem uso, outro programa do mesmo
computador pode abrir o adaptador `EdenVirtTap` e enviar quadros na sua rede. Use
**Desligar** quando não estiver usando.

No **Windows 10** (e no Windows 11 sem a atualização KB5030310) o sistema não monta a ponte
por comando. O EdenVirt cria os adaptadores e abre "Conexões de Rede": selecione a placa e os
adaptadores `EdenVirtTap` (Ctrl + clique), botão direito, **Conexões de Ponte**.

## Solução de problemas

| Sintoma | Causa Raiz | Ação Corretiva | Prevenção |
|---------|------------|----------------|-----------|
| "a ponte desta VM não está configurada" (Linux) | a interface `macvtap` não existe ou a placa mudou de nome | botão **Ponte**, **Ativar ponte** | não trocar a placa sem refazer a ponte |
| VM sem IP | cabo desconectado, Wi-Fi, ou a porta do switch só aceita um MAC | conferir o cabo; liberar mais de um MAC na porta (port security) | usar porta sem limite de MAC |
| Aviso de que a ponte foi desfeita | a ponte de rede do Windows ficou sem IPv4 ou gateway | conferir a internet e o Visualizador de Eventos; com IP fixo, anote a configuração antes | o configurador desfaz a ponte sozinho quando a rede não volta |
| VM sem IP dentro do VirtualBox (lab) | a placa do Linux de teste descarta MAC desconhecido | `VBoxManage modifyvm "NOME" --nic-promisc1 allow-all`, com a VM desligada | configurar o modo promíscuo ao criar o lab |
| "a ponte está desligada" (Windows) | adaptadores desativados | botão **Ponte**, **Ligar** | |
| "Could not open" no log (Windows) | outro programa está usando o adaptador, ou ele foi desativado | fechar o programa; **Desligar** e **Ligar** | |
| "o Windows não montou a ponte sozinho" | Windows sem `netsh bridge` | montar em "Conexões de Rede", como descrito acima | |

Removeu uma VM em ponte no Linux pelo terminal? O `edenvirt delete` mostra o comando para
retirar a interface que sobrou.
