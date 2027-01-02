# Clonar uma VM

A partir da 1.7.0. O clone é uma VM nova e independente: apagar ou alterar a original não o afeta.

```bash
edenvirt clone modelo web-02
edenvirt start web-02
```

Na interface, com a VM parada: **Mais**, **Clonar**.

A cópia do disco é feita em blocos, por isso funciona com qualquer sistema instalado na VM. É como
copiar uma chave: a cópia abre a mesma porta. A identidade gravada dentro do sistema também é
copiada, e é isso que você troca depois (veja "Preparar o sistema clonado").

## O que é copiado e o que muda

| Item | No clone |
|---|---|
| Disco | cópia completa do estado atual |
| Memória, CPUs, firmware e ISO | iguais |
| Variáveis UEFI | copiadas (ordem de boot e afins) |
| MAC | novo em todas as placas |
| UUID da máquina | novo |
| Rede NAT, host-only e interna | igual |
| Rede em ponte | igual, mas a ponte precisa ser configurada para o MAC do clone |
| Rede tap | vira NAT, porque um tap atende uma VM só |
| Snapshots | não vão |

> **Segurança:** o clone de uma VM isolada em tap nasce em NAT, com acesso à internet. Se ela
> estava isolada de propósito, troque a rede antes de ligar:
> `edenvirt edit CLONE --network tap --tap OUTRO_TAP`.

A VM original precisa estar desligada, de preferência pelo próprio sistema (`edenvirt stop`), para o
disco estar íntegro. O comando confere o espaço livre antes de copiar e, se algo falhar, não deixa
nada pela metade. O clone é completo: não há clone vinculado (que divide o disco com o original).

## Preparar o sistema clonado

Ligue o clone e troque a identidade dele **antes** de usar as duas VMs na mesma rede.

### Linux com systemd

Vale para Debian, Ubuntu, RHEL, AlmaLinux, Rocky, Fedora e Arch. O script troca as chaves de host
SSH, o `machine-id` e o nome da máquina, e apaga as concessões DHCP antigas.

> **Segurança:** com as mesmas chaves de host, quem controla um clone consegue se passar pelo outro
> numa conexão SSH. Não pule este passo.

**Dentro do clone**, baixe, leia e rode (troque `web-02` pelo nome novo):

```bash
curl -fLO https://raw.githubusercontent.com/edencoreoficial/edenvirt/main/scripts/edenvirt-preparar-clone
less edenvirt-preparar-clone
sudo bash edenvirt-preparar-clone web-02
sudo reboot
```

- Recusa rodar fora de uma máquina virtual, para ninguém trocar a identidade do computador.
- Pede confirmação (`--yes` dispensa) e guarda o que trocou em `/var/backups/`, só para o root.
- Rodar de novo no mesmo clone não altera nada. `--force` repete.
- Na próxima conexão, o seu cliente SSH vai avisar que a chave do servidor mudou. É o esperado.
- Depois de conferir o clone, apague a pasta de backup: ela contém as chaves da VM original.

O script **não** troca IP fixo, senhas, chaves de usuário nem o registro em serviços (agente de
monitoramento, VPN, assinatura do RHEL). Confira esses itens à mão.

**Desfazer** (troque PASTA pela pasta mostrada na saída):

```bash
sudo cp -af /var/backups/PASTA/etc/. /etc/
sudo reboot
```

### Windows

O caminho com suporte da Microsoft é rodar o Sysprep na VM original, **antes** do clone. Ele remove
o SID e o nome do computador, e cada clone recebe os seus no primeiro boot.

1. Crie um snapshot da VM original: `edenvirt snapshot create modelo antes-do-sysprep`.
2. Dentro dela, num Prompt de Comando como administrador:

   ```bat
   %WINDIR%\system32\sysprep\sysprep.exe /generalize /oobe /shutdown
   ```

   `/generalize` remove o que é único daquela instalação, `/oobe` faz o próximo boot abrir a
   configuração inicial e `/shutdown` desliga no fim.
3. **Não ligue a original.** Clone quantas vezes precisar: `edenvirt clone modelo win-01`.
4. Ligue cada clone e conclua a configuração inicial.

Sem o Sysprep, os clones têm o mesmo SID. No Windows 11 24H2 e 25H2 e no Windows Server 2025, as
atualizações a partir de agosto de 2025 recusam a autenticação Kerberos e NTLM entre máquinas com
SID repetido, o que derruba pasta compartilhada e RDP
([Microsoft](https://support.microsoft.com/help/5070568)).

O Sysprep falha se um aplicativo da Microsoft Store foi instalado ou atualizado só para um usuário. O
erro fica em `C:\Windows\System32\Sysprep\Panther`
([Microsoft](https://learn.microsoft.com/windows-hardware/manufacture/desktop/sysprep--generalize--a-windows-installation)).
Cada clone também precisa da própria licença.

### Outros sistemas

Em BSD, Linux sem systemd e appliances, troque à mão, conforme a documentação do fabricante:

- nome da máquina e IP fixo;
- chaves de host SSH (em geral, apagar `/etc/ssh/ssh_host_*` e rodar `ssh-keygen -A`);
- licença, número de série ou identificador do produto.

## Solução de problemas

**Sintoma:** `desligue a VM 'modelo' antes de cloná-la`.
**Causa raiz:** copiar um disco em uso geraria um clone corrompido.
**Ação corretiva:** `edenvirt stop modelo` e repita. Se o `stop` não desligar um Linux com ambiente
gráfico, veja [solucao-de-problemas.md](solucao-de-problemas.md#a-vm-não-desliga-com-o-stop).
**Prevenção:** mantenha uma VM modelo que fica sempre desligada.

**Sintoma:** `sem espaço livre para copiar o disco`.
**Causa raiz:** o clone ocupa o mesmo que os dados do original.
**Ação corretiva:** libere espaço em `~/.local/share/edenvirt` e repita. Nada ficou pela metade.
**Prevenção:** apague clones de laboratório que não usa mais (`edenvirt delete NOME --disk`).

**Sintoma:** duas VMs Linux recebem o mesmo IP na ponte ou na rede interna.
**Causa raiz:** o mesmo `machine-id` gera o mesmo identificador DHCP, ou o IP é fixo.
**Ação corretiva:** rode o `edenvirt-preparar-clone` no clone e reinicie; se for IP fixo, troque-o.
**Prevenção:** prepare o clone antes de colocá-lo na rede.

**Sintoma:** o primeiro boot de um clone Windows fica vários minutos em tela preta.
**Causa raiz:** depois do Sysprep, o Windows refaz a detecção de hardware e a configuração inicial. Em
virtualização aninhada (o EdenVirt dentro de outra VM), isso passou de 10 minutos no nosso lab.
**Ação corretiva:** espere. Forçar o desligamento nessa fase pode estragar a instalação do clone. Se
precisar recomeçar, apague o clone e clone de novo a original, que continua generalizada.
**Prevenção:** ligue um clone por vez e dê a ele pelo menos 4 GB de memória e 2 CPUs.
