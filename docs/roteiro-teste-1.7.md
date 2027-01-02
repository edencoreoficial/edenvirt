# Roteiro de teste 1.7: clone de VM

**Executado em 2027-01-01** num Debian 13 com KVM (virtualização aninhada): 14 de 14 aprovados, com
convidados Debian 13, AlmaLinux 9 em `Enforcing` e Windows Server 2025. O item 9 passou
com IP manual e com DHCP (`dnsmasq` em uma VM da rede interna e NetworkManager na outra).

Os itens 1, 5 e 6 foram repetidos e aprovados no mesmo dia, depois dos ajustes no comando `clone` e no
`edenvirt-preparar-clone`.

Pacotes da 1.7.0 testados em 2027-01-02, com a mesma VM Debian 13 levada em `.evm`:

- **`.deb` em Debian 13 recém-instalado:** instalação, importação, `clone` e `start` do clone com KVM.
  A tela do clone não foi conferida.
- **Instalador no Windows, com WHPX:** importação, `clone`, recusa com a VM ligada e login no clone.

Rode numa VM Debian estável limpa, com virtualização aninhada. Use uma VM Linux já instalada chamada `modelo`, com SSH.

```bash
git clone -b feat/clone-vm https://github.com/edencoreoficial/edenvirt.git   # depois do merge, sem o -b
cd edenvirt
./install.sh --gui
pkill -TERM -u "$USER" -f 'edenvirt.daemon|bin/edenvirtd'; edenvirt --version
```

| # | Comando ou ação | Esperado |
|---|---|---|
| 1 | `edenvirt start modelo; edenvirt clone modelo c1` | recusa: "desligue a VM", sem mostrar "Clonando..." antes |
| 2 | `edenvirt stop modelo; edenvirt clone modelo c1` | clone criado, com o aviso das chaves SSH |
| 3 | `edenvirt show modelo; edenvirt show c1` | MAC diferente; `c1` tem UUID |
| 4 | `edenvirt clone modelo c1` | recusa: já existe, com sugestão de nome |
| 5 | `edenvirt start c1` e, dentro dele, o script de [clonar.md](clonar.md) com o nome `c1` (antes do merge, troque `main` por `feat/clone-vm` no endereço) | termina com "pronto" |
| 6 | Reiniciar `c1` e comparar com `modelo`: `cat /etc/machine-id; hostname; sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` | tudo diferente; a chave de `c1` termina com `root@c1` |
| 7 | Rodar o script de novo em `c1` | "já foi preparado; nada a fazer" |
| 8 | Rodar o script no computador (hardware físico) | recusa: não é uma máquina virtual |
| 9 | `modelo` e `c1` ligadas ao mesmo tempo na mesma rede interna | IPs diferentes, ping entre elas |
| 10 | `edenvirt delete modelo --disk` e ligar `c1` | `c1` funciona sem o original |
| 11 | Clonar com o disco quase cheio | recusa antes de copiar; `ls -a ~/.local/share/edenvirt/vms` sem sobra `.clone-*` |
| 12 | Interface: **Mais**, **Clonar** | sugere `NOME-clone`, copia sem travar a janela |
| 13 | Windows com Sysprep: clonar duas vezes e ligar | cada um pede a configuração inicial e fica com SID próprio (`whoami /user`) |
| 14 | VM criada na 1.6.2: ligar depois de atualizar | liga normalmente e continua sem UUID em `show` |

Repita os itens 5 a 7 em AlmaLinux ou Rocky, para conferir o script com SELinux em `Enforcing`.
